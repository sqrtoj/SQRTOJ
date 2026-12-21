import os
from calendar import Calendar, SUNDAY
from collections import Counter, defaultdict, namedtuple
from datetime import date, datetime, time, timedelta
from functools import partial
from operator import attrgetter, itemgetter
from urllib.parse import urlencode

from django import forms
from django.conf import settings
from django.contrib.auth.context_processors import PermWrapper
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured, ObjectDoesNotExist, PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import BooleanField, Case, Count, F, Max, Min, Q, Sum, When
from django.db.models.query import Prefetch
from django.http import Http404, HttpResponse, HttpResponseForbidden, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.defaultfilters import date as date_filter, floatformat
from django.template.loader import get_template
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.decorators import method_decorator
from django.utils.functional import cached_property
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe
from django.utils.timezone import make_aware
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.generic import FormView, ListView, TemplateView, View
from django.views.generic.detail import DetailView, SingleObjectMixin
from django.views.generic.edit import CreateView
from icalendar import Calendar as ICalendar, Event
from reversion import revisions

from judge.comments import CommentedDetailView
from judge.contest_format import ICPCContestFormat
from judge.contest_format import IOIContestFormat
from judge.forms import ContestAnnouncementForm, ContestCloneForm, ContestDownloadDataForm, ContestForm, \
    ProposeContestProblemFormSet
from judge.models import CombinedContestRanking, Contest, ContestAnnouncement, ContestMoss, ContestParticipation, \
    ContestProblem, ContestSubmission, ContestTag, Language, Organization, Problem, ProblemClarification, \
    ProblemTranslation, Submission
from judge.tasks import on_new_contest, prepare_contest_data, rescore_contest, run_moss
from judge.utils.celery import redirect_to_task_status
from judge.utils.cms import parse_csv_ranking
from judge.utils.file_cache import export_filename
from judge.utils.opengraph import generate_opengraph
from judge.utils.organization import organization_access
from judge.utils.problems import ERROR_RESULTS, contest_attempted_ids, contest_completed_ids, result_data_from_counts, \
    submission_outcome, user_attempted_ids, user_completed_ids
from judge.utils.ranker import ranker
from judge.utils.resolver import InvalidStandings, build_resolver_payload, build_resolver_standings, supports_resolver
from judge.utils.views import DiggPaginatorMixin, DraftUpdateView, QueryStringSortMixin, SingleObjectFormView, \
    TitleMixin, export_response, generic_message
from judge.views.exports import PrepareDataMixin

__all__ = ['CombinedContestRankingView', 'ContestList', 'ContestDetail', 'ContestRanking', 'ContestJoin',
           'ContestLeave', 'ContestCalendar', 'ContestClone', 'ContestStats', 'ContestMossView', 'ContestMossDelete',
           'ContestParticipationDisqualify', 'get_contest_ranking_list',
           'base_contest_ranking_list']


def _find_contest(request, key, private_check=True):
    try:
        contest = Contest.objects.get(key=key)
        if private_check and not contest.is_accessible_by(request.user):
            raise ObjectDoesNotExist()
    except ObjectDoesNotExist:
        return generic_message(request, _('No such contest'),
                               _('Could not find a contest with the key "%s".') % key, status=404), False
    return contest, True


class ContestListMixin(object):
    @cached_property
    def hide_private_contests(self):
        key = 'hide_private_contests'
        if key in self.request.GET:
            self.request.session[key] = self.request.GET[key].lower() == 'true'
        return self.request.session.get(key, False)

    def get_queryset(self):
        queryset = Contest.get_visible_contests(self.request.user)
        if self.hide_private_contests:
            queryset = queryset.filter(is_private=False, is_organization_private=False)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['hide_private_contests'] = self.hide_private_contests
        return context


class ContestList(QueryStringSortMixin, DiggPaginatorMixin, TitleMixin, ContestListMixin, ListView):
    model = Contest
    paginate_by = 20
    template_name = 'contest/list.html'
    title = gettext_lazy('Contests')
    context_object_name = 'past_contests'
    all_sorts = frozenset(('name', 'user_count', 'start_time'))
    default_desc = frozenset(('name', 'user_count'))
    default_sort = '-start_time'

    def get(self, request, *args, **kwargs):
        # A page in the legacy path would override every subsequent ?page= link.
        if 'page' in kwargs:
            query = request.GET.copy()
            query['page'] = kwargs['page']
            return HttpResponseRedirect('%s?%s#past-contests' % (reverse('contest_list'), query.urlencode()))
        return super().get(request, *args, **kwargs)

    @cached_property
    def _now(self):
        return timezone.now()

    def _get_queryset(self):
        return super().get_queryset().prefetch_related('tags', 'organizations', 'authors', 'curators', 'testers')

    @cached_property
    def _visible_contests(self):
        return self._get_queryset()

    def _get_filtered_queryset(self):
        query_set = self._visible_contests
        self.tag_filter = ' '.join(self.request.GET.getlist('tag')).strip()
        if self.tag_filter:
            query_set = query_set.filter(tags__name=self.tag_filter)
        self.search_query = ' '.join(self.request.GET.getlist('search')).strip()
        if self.search_query:
            query_set = query_set.filter(Q(key__icontains=self.search_query) | Q(name__icontains=self.search_query))
        return query_set

    def get_queryset(self):
        return self._get_filtered_queryset().order_by(self.order, 'key').filter(end_time__lt=self._now)

    def get_paginator(self, queryset, per_page, orphans=0, allow_empty_first_page=True, **kwargs):
        return super().get_paginator(queryset, per_page, orphans, allow_empty_first_page,
                                     count=self.get_queryset().values('id').count(), **kwargs)

    def get_context_data(self, **kwargs):
        context = super(ContestList, self).get_context_data(**kwargs)
        present, active, future = [], [], []
        finished = set()
        filtered_query_set = self._get_filtered_queryset()
        for contest in filtered_query_set.exclude(end_time__lt=self._now):
            if contest.start_time > self._now:
                future.append(contest)
            else:
                present.append(contest)

        if self.request.user.is_authenticated:
            for participation in ContestParticipation.objects.filter(virtual=0, user=self.request.profile,
                                                                     contest_id__in=present) \
                    .select_related('contest') \
                    .prefetch_related('contest__authors', 'contest__curators', 'contest__testers',
                                      'contest__tags', 'contest__organizations') \
                    .annotate(key=F('contest__key')):
                if participation.pre_registered:
                    continue
                if participation.ended:
                    finished.add(participation.contest.key)
                else:
                    active.append(participation)
                    present.remove(participation.contest)

        active.sort(key=attrgetter('end_time', 'key'))
        present.sort(key=attrgetter('end_time', 'key'))
        future.sort(key=attrgetter('start_time'))
        context['active_participations'] = active
        context['current_contests'] = present
        context['future_contests'] = future
        context['finished_contests'] = finished
        context['now'] = timezone.localtime(self._now)
        context['order'] = self.order
        context['search_query'] = self.search_query
        context['tag_filter'] = self.tag_filter
        tags = ContestTag.objects.filter(contests__in=self._visible_contests).only('name').distinct().order_by('name')
        context['tag_filter_options'] = tags
        context['missing_tag_filter'] = bool(self.tag_filter) and not any(tag.name == self.tag_filter for tag in tags)
        context.update(self.get_sort_context())
        context.update(self.get_sort_paginate_context())
        context['page_suffix'] = '#past-contests'
        context['first_page_href'] += context['page_suffix']
        return context


class PrivateContestError(Exception):
    def __init__(self, name, is_private, is_organization_private, orgs):
        self.name = name
        self.is_private = is_private
        self.is_organization_private = is_organization_private
        self.orgs = orgs


class ContestMixin(object):
    context_object_name = 'contest'
    model = Contest
    slug_field = 'key'
    slug_url_kwarg = 'contest'

    def get_queryset(self):
        return Contest.objects.prefetch_related(
            'organizations',
            'authors__user', 'authors__display_badge',
            'curators__user', 'curators__display_badge',
            'testers__user', 'testers__display_badge',
        )

    @cached_property
    def is_in_contest(self):
        return self.object.is_in_contest(self.request.user)

    @cached_property
    def is_editor(self):
        if not self.request.user.is_authenticated:
            return False
        return self.request.profile.id in self.object.editor_ids

    @cached_property
    def is_tester(self):
        if not self.request.user.is_authenticated:
            return False
        return self.request.profile.id in self.object.tester_ids

    @cached_property
    def can_edit(self):
        return self.object.is_editable_by(self.request.user)

    @cached_property
    def linked_problem_ids(self):
        """Problems that can actually open outside the contest booklet."""
        if self.is_in_contest and self.object.can_join:
            return set(self.object.contest_problems.values_list('problem_id', flat=True))
        if not (self.object.ended or self.is_editor or self.is_tester or self.request.user.is_superuser):
            return set()

        user = self.request.user
        problems = Problem.get_visible_problems(user)
        if user.is_authenticated:
            # Direct access also covers the original suggester and suggestion reviewers.
            suggestions = Q(suggester=user.profile)
            if user.has_perm('judge.suggest_new_problem'):
                suggestions |= Q(suggester__isnull=False, is_public=False)
            problems |= Problem.objects.filter(suggestions)
        return set(problems.filter(contests__contest=self.object).values_list('pk', flat=True))

    @cached_property
    def can_view_all_problems(self):
        if self.is_editor or self.is_tester or self.request.user.is_superuser:
            return True
        if self.is_in_contest:
            return True
        if not self.object.ended:
            return False
        return not self.object.contest_problems.exclude(problem_id__in=self.linked_problem_ids).exists()

    def get_context_data(self, **kwargs):
        context = super(ContestMixin, self).get_context_data(**kwargs)
        if self.request.user.is_authenticated:
            try:
                context['live_participation'] = (
                    self.request.profile.contest_history.get(
                        contest=self.object,
                        virtual=ContestParticipation.LIVE,
                    )
                )
            except ContestParticipation.DoesNotExist:
                context['live_participation'] = None
                context['has_joined'] = False
            else:
                context['has_joined'] = True
        else:
            context['live_participation'] = None
            context['has_joined'] = False

        context['now'] = self.object._now
        context['is_in_contest'] = self.is_in_contest
        context['is_editor'] = self.is_editor
        context['is_tester'] = self.is_tester
        context['can_edit'] = self.can_edit

        if not self.object.og_image or not self.object.summary:
            metadata = generate_opengraph('generated-meta-contest:%d' % self.object.id,
                                          self.object.description, 'contest')
        context['meta_description'] = self.object.summary or metadata[0]
        context['og_image'] = self.object.og_image or metadata[1]
        context['has_moss_api_key'] = settings.MOSS_API_KEY is not None

        context['contest_has_hidden_subtasks'] = self.object.format.has_hidden_subtasks
        context[
            'show_final_ranking'
        ] = self.object.format.has_hidden_subtasks and self.object.is_editable_by(
            self.request.user,
        )

        context['logo_override_image'] = self.object.logo_override_image
        if not context['logo_override_image']:
            orgs = list(self.object.organizations.all()[:2])
            if len(orgs) == 1:
                context['logo_override_image'] = orgs[0].logo_override_image
        context['is_IOI_Format'] = (self.object.format.name == IOIContestFormat.name)
        context['is_ICPC_format'] = (self.object.format.name == ICPCContestFormat.name)
        context['can_access_resolver'] = self.can_access_resolver()
        context['resolver_enabled'] = self.resolver_enabled()
        return context

    def problem_progress(self, context):
        participation = self.request.participation if self.is_in_contest else context['live_participation']
        in_round = bool(participation and not participation.pre_registered)
        visible = self.linked_problem_ids
        if not self.request.user.is_authenticated or not visible:
            completed = attempted = set()
        elif in_round:
            completed = contest_completed_ids(participation)
            attempted = contest_attempted_ids(participation)
        else:
            completed = user_completed_ids(self.request.profile)
            attempted = user_attempted_ids(self.request.profile)
        return {
            'linked_problem_ids': visible,
            'completed_problem_ids': visible.intersection(completed),
            'attempted_problem_ids': visible.intersection(attempted),
            'progress_total': len(visible) if self.request.user.is_authenticated else 0,
            'progress_in_contest': in_round,
        }

    def resolver_enabled(self):
        return self.object.ended and not self.object.csv_ranking and supports_resolver(self.object)

    def has_valid_ranking_access_code(self):
        ranking_access_code = self.object.ranking_access_code
        return bool(
            ranking_access_code and
            constant_time_compare(self.request.GET.get('code', ''), ranking_access_code),
        )

    def can_access_resolver(self):
        if self.object.csv_ranking or not supports_resolver(self.object):
            return False
        if self.can_edit:
            return True
        return self.object.ended and (self.request.user.is_staff or self.request.user.is_superuser)

    def get_object(self, queryset=None):
        contest = super(ContestMixin, self).get_object(queryset)

        profile = self.request.profile
        if (profile is not None and
                ContestParticipation.objects.filter(id=profile.current_contest_id, contest_id=contest.id).exists()):
            return contest

        try:
            contest.access_check(self.request.user)
        except Contest.PrivateContest:
            raise PrivateContestError(contest.name, contest.is_private, contest.is_organization_private,
                                      contest.organizations.all())
        except Contest.Inaccessible:
            raise Http404()
        else:
            return contest

    def dispatch(self, request, *args, **kwargs):
        try:
            return super(ContestMixin, self).dispatch(request, *args, **kwargs)
        except Http404:
            key = kwargs.get(self.slug_url_kwarg, None)
            if key:
                return generic_message(request, _('No such contest'),
                                       _('Could not find a contest with the key "%s".') % key, status=404)
            else:
                return generic_message(request, _('No such contest'),
                                       _('Could not find such contest.'), status=404)
        except PrivateContestError as e:
            return render(request, 'contest/private.html', {
                'error': e, 'title': _('Access to contest "%s" denied') % e.name,
            }, status=403)
        except PermissionDenied as e:
            return generic_message(request, _('Permission denied'), e, status=403)


class ContestDetail(ContestMixin, TitleMixin, CommentedDetailView):
    template_name = 'contest/contest.html'

    def is_comment_locked(self):
        if self.object.use_clarifications:
            now = timezone.now()
            if self.is_in_contest or (self.object.start_time <= now and now <= self.object.end_time):
                return True

        return super(ContestDetail, self).is_comment_locked()

    def get_comment_page(self):
        return 'c:%s' % self.object.key

    def get_title(self):
        return self.object.name

    def get_context_data(self, **kwargs):
        context = super(ContestDetail, self).get_context_data(**kwargs)
        context['can_view_all_problems'] = self.can_view_all_problems
        private = self.object.is_private or self.object.is_organization_private
        context['can_export_event'] = (
            not self.object.ended and not (private and self.request.session.get('hide_private_contests')) and
            Contest.get_visible_contests(self.request.user).filter(pk=self.object.pk).exists()
        )
        context['contest_problems'] = Problem.objects.filter(contests__contest=self.object) \
            .order_by('contests__order').defer('description') \
            .annotate(has_public_editorial=Case(
                When(solution__is_public=True, solution__publish_on__lte=timezone.now(), then=True),
                default=False,
                output_field=BooleanField(),
            ), contest_points=F('contests__points')) \
            .add_i18n_name(self.request.LANGUAGE_CODE)

        show_editorials = self.object.ended and not self.request.in_contest
        for p in context['contest_problems']:
            p.points = p.contest_points
            p.has_public_editorial = show_editorials and p.is_public and p.has_public_editorial and \
                p.pk in self.linked_problem_ids

        context['metadata'] = {
            'has_public_editorials': any(p.has_public_editorial for p in context['contest_problems']),
        }
        context['metadata'].update(
            **self.object.contest_problems
            .annotate(
                partials_enabled=F('partial').bitand(F('problem__partial')),
                pretests_enabled=F('is_pretested').bitand(F('contest__run_pretests_only')),
            )
            .aggregate(
                has_partials=Sum('partials_enabled'),
                has_pretests=Sum('pretests_enabled'),
                has_submission_cap=Sum('max_submissions'),
                problem_count=Count('id'),
            ),
        )

        clarifications = ProblemClarification.for_language(self.request.LANGUAGE_CODE).filter(
            problem__contests__contest=self.object,
        )
        if not self.can_view_all_problems:
            clarifications = clarifications.filter(problem_id__in=self.linked_problem_ids)
        clarifications = list(clarifications.select_related('problem').order_by('-date', '-pk'))
        context['has_clarifications'] = bool(clarifications)
        context['clarifications'] = clarifications
        announcements = list(ContestAnnouncement.objects.filter(contest=self.object).order_by('-date', '-pk'))
        context['has_announcements'] = bool(announcements)
        context['announcements'] = announcements
        context['can_announce'] = self.object.is_editable_by(self.request.user)

        context.update(self.problem_progress(context))

        context['can_download_data'] = bool(settings.DMOJ_CONTEST_DATA_DOWNLOAD)

        return context


class ContestAllProblems(ContestMixin, TitleMixin, DetailView):
    template_name = 'contest/contest-all-problems.html'

    def get_title(self):
        return self.object.name

    def get_context_data(self, **kwargs):
        context = super(ContestAllProblems, self).get_context_data(**kwargs)

        if not self.can_view_all_problems:
            raise Http404()

        contest_problems_qs = (
            ContestProblem.objects.filter(contest=self.object)
            .select_related('problem', 'problem__license')
            .order_by('order', 'id')
        )
        translations = {
            trans.problem_id: trans
            for trans in ProblemTranslation.objects.filter(
                problem__contests__contest=self.object,
                language=self.request.LANGUAGE_CODE,
            )
        }
        contest_problems = []
        for contest_problem in contest_problems_qs:
            problem = contest_problem.problem
            trans = translations.get(problem.id)
            problem.i18n_name = trans.name if trans is not None else problem.name
            problem.i18n_description = trans.description if trans is not None else problem.description
            if trans is not None:
                problem.sample_input = trans.sample_input or problem.sample_input
                problem.sample_output = trans.sample_output or problem.sample_output
            problem.points = contest_problem.points
            contest_problems.append(problem)
        context['contest_problems'] = contest_problems

        context.update(self.problem_progress(context))

        return context


class ContestClone(ContestMixin, PermissionRequiredMixin, TitleMixin, SingleObjectFormView):
    title = gettext_lazy('Clone Contest')
    template_name = 'contest/clone.html'
    form_class = ContestCloneForm
    permission_required = 'judge.clone_contest'
    permission_denied_message = _('You are not allowed to clone contests.')

    def get_object(self, queryset=None):
        contest = super().get_object(queryset)
        if not contest.is_editable_by(self.request.user):
            raise PermissionDenied(_('You are not allowed to edit this contest.'))
        return contest

    def form_valid(self, form):
        contest = self.object

        # Using list() to force QuerySets evaluation, as `contest.pk = None` affects these queries
        tags = list(contest.tags.all())
        organizations = list(contest.organizations.all())
        private_contestants = list(contest.private_contestants.all())
        view_contest_scoreboard = list(contest.view_contest_scoreboard.all())
        contest_problems = list(contest.contest_problems.all())
        old_key = contest.key

        contest.pk = None
        contest.is_visible = False
        contest.user_count = 0
        contest.virtual_count = 0
        contest.locked_after = None
        contest.csv_ranking = ''
        contest.data_last_downloaded = None
        contest.key = form.cleaned_data['key']
        with revisions.create_revision(atomic=True):
            contest.save()
            contest.tags.set(tags)
            contest.organizations.set(organizations)
            contest.private_contestants.set(private_contestants)
            contest.view_contest_scoreboard.set(view_contest_scoreboard)
            contest.authors.add(self.request.profile)

            for problem in contest_problems:
                problem.contest = contest
                problem.pk = None
            ContestProblem.objects.bulk_create(contest_problems)

            revisions.set_user(self.request.user)
            revisions.set_comment(_('Cloned contest from %s') % old_key)

        return HttpResponseRedirect(reverse('contest_edit', args=(contest.key,)))


class ContestAnnounce(ContestMixin, TitleMixin, SingleObjectFormView):
    title = gettext_lazy('Create contest announcement')
    template_name = 'contest/create-announcement.html'
    form_class = ContestAnnouncementForm

    def get_object(self, queryset=None):
        contest = super().get_object(queryset)
        if not contest.is_editable_by(self.request.user):
            raise PermissionDenied(_('You are not allowed to edit this contest.'))
        return contest

    def form_valid(self, form):
        contest = self.object

        announcement = form.save(commit=False)
        announcement.contest = contest
        announcement.save()

        return HttpResponseRedirect(reverse('contest_view', args=(contest.key,)))


class ContestAccessDenied(Exception):
    pass


class ContestAccessCodeForm(forms.Form):
    access_code = forms.CharField(label=gettext_lazy('Access code'), max_length=255,
                                  widget=forms.TextInput(attrs={'autocomplete': 'off', 'spellcheck': 'false'}))


class ContestAccessCodeView(LoginRequiredMixin, ContestMixin, SingleObjectMixin, View):
    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        if not self.object.access_code:
            return HttpResponseRedirect(reverse('contest_view', args=(self.object.key,)))
        return self.ask_for_access_code(ContestAccessCodeForm())

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        try:
            return self.participate(request)
        except ContestAccessDenied:
            if 'access_code' not in request.POST:
                return HttpResponseRedirect(request.path)
            form = ContestAccessCodeForm(request.POST)
            if form.is_valid():
                code = form.cleaned_data['access_code']
                if constant_time_compare(code, self.object.access_code):
                    return self.participate(request, code)
                form.add_error('access_code', _('Invalid access code.'))
            return self.ask_for_access_code(form)

    def ask_for_access_code(self, form):
        return render(self.request, 'contest/access_code.html', {
            'form': form, 'contest': self.object, 'submit_label': self.submit_label,
            'title': _('Enter access code for "%s"') % self.object.name,
        })


class ContestRegister(ContestAccessCodeView):
    submit_label = gettext_lazy('Register')

    def participate(self, request, access_code=None):
        contest = self.object
        profile = request.profile

        if self.is_editor or self.is_tester:
            return generic_message(request, _('Cannot register'),
                                   _('You cannot register for this contest.'))

        if not request.user.is_superuser and contest.banned_users.filter(id=profile.id).exists():
            return generic_message(request, _('Banned from joining'),
                                   _('You have been declared persona non grata for this contest. '
                                     'You are permanently barred from joining this contest.'))

        if not contest.require_registration:
            return generic_message(request, _('Cannot register'),
                                   _('Registration is not required for this contest.'))

        if not contest.can_register:
            return generic_message(request, _('Cannot register'),
                                   _('You cannot register for this contest now.'))

        requires_access_code = bool(
            not self.can_edit and
            contest.access_code and
            not constant_time_compare(access_code or '', contest.access_code),
        )
        if contest.ended:
            return generic_message(request, _('Contest has ended'),
                                   _('"%s" has ended.') % contest.name)
        else:
            if ContestParticipation.objects.filter(contest=contest, user=profile, virtual=0).exists():
                return generic_message(request, _('Already registered'),
                                       _('You have already registered for this contest.'))

            if requires_access_code:
                raise ContestAccessDenied()

            try:
                ContestParticipation.objects.create(
                    contest=contest, user=profile, virtual=0,
                    real_start=datetime(1970, 1, 1, tzinfo=timezone.utc),
                )
            except IntegrityError:
                return generic_message(request, _('Already registered'),
                                       _('You have already registered for this contest.'))

        contest._updating_stats_only = True
        contest.update_user_count()
        return HttpResponseRedirect(reverse('contest_view', args=(contest.key,)))


class ContestJoin(ContestAccessCodeView):
    submit_label = gettext_lazy('Join contest')

    def participate(self, request, access_code=None):
        contest = self.object

        if not contest.can_join and not (self.is_editor or self.is_tester):
            return generic_message(request, _('Contest not ongoing'),
                                   _('"%s" is not currently ongoing.') % contest.name)

        profile = request.profile

        if not request.user.is_superuser and contest.banned_users.filter(id=profile.id).exists():
            return generic_message(request, _('Banned from joining'),
                                   _('You have been declared persona non grata for this contest. '
                                     'You are permanently barred from joining this contest.'))

        # Conditions for joining a contest:
        #   - If contest has ended, allow virtual joining iff:
        #       - contest.disallow_virtual is False
        #       - requires_access_code is False
        #   - If contest is ongoing, allow joining iff:
        #       - Not editor or tester
        #       - Registered if registration windows has ended
        #       - requires_access_code is False
        #   - Editors/Testers can only spectate live contests and only when requires_access_code is False.

        requires_access_code = bool(
            not self.can_edit and
            contest.access_code and
            not constant_time_compare(access_code or '', contest.access_code),
        )
        if contest.ended:
            if contest.disallow_virtual:
                return generic_message(request, _('Virtual joining not allowed'),
                                       _('Virtual joining is not allowed for this contest.'))

            if requires_access_code:
                raise ContestAccessDenied()

            while True:
                virtual_id = max((ContestParticipation.objects.filter(contest=contest, user=profile)
                                  .aggregate(virtual_id=Max('virtual'))['virtual_id'] or 0) + 1, 1)
                try:
                    participation = ContestParticipation.objects.create(
                        contest=contest, user=profile, virtual=virtual_id,
                        real_start=timezone.now(),
                    )
                # There is obviously a race condition here, so we keep trying until we win the race.
                except IntegrityError:
                    pass
                else:
                    break
        else:
            SPECTATE = ContestParticipation.SPECTATE
            LIVE = ContestParticipation.LIVE
            can_only_spectate = self.is_editor or self.is_tester
            virtual_type = SPECTATE if can_only_spectate else LIVE
            try:
                participation = ContestParticipation.objects.get(
                    contest=contest, user=profile, virtual=virtual_type,
                )
            except ContestParticipation.DoesNotExist:
                if contest.require_registration and not contest.can_register and not can_only_spectate:
                    return generic_message(request, _('Not registered'),
                                           _('You are not registered for this contest.'))

                if requires_access_code:
                    raise ContestAccessDenied()

                try:
                    participation = ContestParticipation.objects.create(
                        contest=contest, user=profile, virtual=virtual_type,
                        real_start=timezone.now(),
                    )
                except IntegrityError:
                    participation = ContestParticipation.objects.get(
                        contest=contest, user=profile, virtual=virtual_type,
                    )
                    if participation.pre_registered:
                        participation.real_start = timezone.now()
                        participation.save(update_fields=['real_start'])
            else:
                if participation.pre_registered:
                    # Pre-registered. First time joining.
                    participation.real_start = timezone.now()
                    participation.save(update_fields=['real_start'])

                if participation.ended:
                    participation = ContestParticipation.objects.get_or_create(
                        contest=contest, user=profile, virtual=SPECTATE,
                        defaults={'real_start': timezone.now()},
                    )[0]

        profile.current_contest = participation
        profile.save()
        contest._updating_stats_only = True
        contest.update_user_count()
        return HttpResponseRedirect(reverse('contest_view', args=(contest.key,)))


class ContestLeave(LoginRequiredMixin, ContestMixin, SingleObjectMixin, View):
    def dispatch(self, request, *args, **kwargs):
        if request.method != 'POST':
            return HttpResponseForbidden()

        return super(ContestLeave, self).dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        contest = self.get_object()

        profile = request.profile
        if profile.current_contest is None or profile.current_contest.contest_id != contest.id:
            return generic_message(request, _('No such contest'),
                                   _('You are not in contest "%s".') % contest.key, 404)

        profile.remove_contest()
        return HttpResponseRedirect(reverse('contest_view', args=(contest.key,)))


ContestDay = namedtuple('ContestDay', 'date label is_pad is_today events')
CalendarEvent = namedtuple('CalendarEvent', 'contest kind instant')


class ContestCalendar(TitleMixin, ContestListMixin, TemplateView):
    firstweekday = SUNDAY
    template_name = 'contest/calendar.html'

    def get(self, request, *args, **kwargs):
        try:
            self.year = int(kwargs['year'])
            self.month = int(kwargs['month'])
        except (KeyError, ValueError):
            raise ImproperlyConfigured('ContestCalendar requires integer year and month')
        self.today = timezone.localdate()
        return self.render()

    def render(self):
        context = self.get_context_data()
        return self.render_to_response(context)

    def get_table(self):
        calendar = Calendar(self.firstweekday).monthdatescalendar(self.year, self.month)
        start = make_aware(datetime.combine(calendar[0][0], time.min))
        end = make_aware(datetime.combine(calendar[-1][-1] + timedelta(days=1), time.min))
        month_start = make_aware(datetime(self.year, self.month, 1))
        events = defaultdict(list)
        contests = self.get_queryset().filter(start_time__lt=end, end_time__gte=start)
        for contest in contests.only('key', 'name', 'start_time', 'end_time'):
            first = timezone.localdate(contest.start_time)
            last = timezone.localdate(contest.end_time)
            if first == last:
                events[first].append(CalendarEvent(contest, 'single', contest.start_time))
                continue
            events[first].append(CalendarEvent(contest, 'start', contest.start_time))
            events[last].append(CalendarEvent(contest, 'end', contest.end_time))
            if first < month_start.date() < last:
                events[month_start.date()].append(CalendarEvent(contest, 'ongoing', month_start))

        return [[ContestDay(
            date=day, label=date_filter(day, _('l, d/m')), is_pad=day.month != self.month,
            is_today=day == self.today, events=sorted(events[day], key=attrgetter('instant', 'contest.key')),
        ) for day in week] for week in calendar]

    def get_context_data(self, **kwargs):
        context = super(ContestCalendar, self).get_context_data(**kwargs)

        try:
            month = date(self.year, self.month, 1)
        except ValueError:
            raise Http404()
        else:
            context['title'] = _('Contests in %(month)s') % {'month': date_filter(month, _('F Y'))}

        dates = self.get_queryset().aggregate(min=Min('start_time'), max=Max('end_time'))
        min_month = (self.today.year, self.today.month)
        if dates['min'] is not None:
            min_date = timezone.localtime(dates['min'])
            min_month = min((min_date.year, min_date.month), (self.today.year, self.today.month))
        max_month = (self.today.year, self.today.month)
        if dates['max'] is not None:
            max_date = timezone.localtime(dates['max'])
            max_month = max((max_date.year, max_date.month), (self.today.year, self.today.month))

        month = (self.year, self.month)
        if month < min_month or month > max_month:
            # 404 is valid because it merely declares the lack of existence, without any reason
            raise Http404()

        context['now'] = self.today
        context['calendar'] = self.get_table()
        context['curr_month'] = date(self.year, self.month, 1)

        if month > min_month:
            context['prev_month'] = date(self.year - (self.month == 1), 12 if self.month == 1 else self.month - 1, 1)
        else:
            context['prev_month'] = None

        if month < max_month:
            context['next_month'] = date(self.year + (self.month == 12), 1 if self.month == 12 else self.month + 1, 1)
        else:
            context['next_month'] = None
        return context


class ContestICal(ContestListMixin, View):
    def get(self, request):
        keys = request.GET.getlist('contest')
        if keys:
            if len(keys) != 1 or not keys[0]:
                raise Http404()
            # Organization pages intentionally ignore the global hide-private preference.
            if request.GET.get('organization'):
                contests = Contest.get_visible_contests(request.user).filter(
                    is_organization_private=True, organizations__slug=request.GET['organization'],
                )
            else:
                contests = self.get_queryset()
            contests = [get_object_or_404(contests, key=keys[0])]
        else:
            contests = self.get_queryset()

        response = HttpResponse(self.generate_ical(contests), content_type='text/calendar')
        if keys:
            response['Content-Disposition'] = f'attachment; filename="{contests[0].key}.ics"'
        return response

    def generate_ical(self, contests):
        cal = ICalendar()
        cal.add('prodid', '-//DMOJ//NONSGML Contests Calendar//')
        cal.add('version', '2.0')

        now = timezone.now().astimezone(timezone.utc)
        domain = self.request.get_host()
        for contest in contests:
            event = Event()
            event.add('uid', f'contest-{contest.key}@{domain}')
            event.add('summary', contest.name)
            event.add('location', self.request.build_absolute_uri(contest.get_absolute_url()))
            event.add('dtstart', contest.start_time.astimezone(timezone.utc))
            event.add('dtend', contest.end_time.astimezone(timezone.utc))
            event.add('dtstamp', now)
            cal.add_component(event)
        return cal.to_ical()


class ContestStats(QueryStringSortMixin, TitleMixin, ContestMixin, DetailView):
    template_name = 'contest/stats.html'
    all_sorts = ('problem', 'total', 'rate', 'pending')
    default_sort = 'problem'
    default_desc = ('total', 'rate', 'pending')
    status_filters = {'AC': ('AC_ONLY',), 'ERR': ERROR_RESULTS, 'OTHER': ('UNCLASSIFIED',)}

    def get_title(self):
        return _('%s Statistics') % self.object.name

    def get_content_title(self):
        return self.object.name

    def count_submissions(self):
        # One snapshot for both tables, even when a run finishes during the request.
        groups = Submission.objects.filter(contest_object=self.object, date__gte=self.object.start_time) \
            .values('problem_id', 'language_id', outcome=submission_outcome()).annotate(total=Count('pk')).order_by()
        total = Counter()
        by_problem = defaultdict(Counter)
        by_language = defaultdict(Counter)
        for group in groups.iterator():
            outcome, count = group['outcome'], group['total']
            total[outcome] += count
            by_problem[group['problem_id']][outcome] += count
            by_language[group['language_id']][outcome] += count
        return total, by_problem, by_language

    @cached_property
    def feed_url(self):
        params = {'since': 'start'}
        if self.order != self.default_sort:
            params['stats_order'] = self.order
        return reverse('contest_all_submissions', args=[self.object.key]) + '?' + urlencode(params)

    def stats_row(self, name, counts, **filters):
        data = result_data_from_counts(counts, split_short_circuits=True)
        href = self.feed_url + ('&' + urlencode(filters) if filters else '')
        categories = {entry['code']: entry for entry in data['categories']}
        for code, category in categories.items():
            if category['count']:
                statuses = self.status_filters.get(code, (code,))
                category['href'] = href + '&' + urlencode({'status': statuses}, doseq=True)
        return {
            'name': name, 'href': href, 'total': data['total'], 'categories': categories,
            'accepted': counts['AC'], 'pending': counts['PENDING'],
            'rate': 100 * counts['AC'] / data['total'] if data['total'] else None,
        }

    def problem_rows(self, counts):
        problems = Problem.objects.filter(contests__contest=self.object).order_by('contests__order') \
            .add_i18n_name(self.request.LANGUAGE_CODE).values_list('id', 'code', 'i18n_name')
        rows = []
        for index, (pk, code, name) in enumerate(problems):
            row = self.stats_row(name, counts[pk], problem=code)
            row['label'] = self.object.get_label_for_problem(index)
            if pk in self.linked_problem_ids:
                row['statement'] = reverse('problem_detail', args=[code])
            rows.append(row)

        field = self.order.lstrip('-')
        descending = self.order.startswith('-')
        if field == 'problem':
            return rows[::-1] if descending else rows
        if field == 'rate':
            # A missing rate is different from a measured zero in either direction.
            attempted = [row for row in rows if row['total']]
            empty = [row for row in rows if not row['total']]
            return sorted(attempted, key=itemgetter(field), reverse=descending) + empty
        return sorted(rows, key=itemgetter(field), reverse=descending)

    def language_rows(self, counts):
        languages = Language.objects.filter(pk__in=counts).order_by('name', 'pk').values_list('id', 'key', 'name')
        rows = [self.stats_row(name, counts[pk], language=key) for pk, key, name in languages]
        return sorted(rows, key=itemgetter('total'), reverse=True)

    def get_context_data(self, **kwargs):
        if not self.object.can_see_full_submission_list(self.request.user):
            raise Http404()

        context = super().get_context_data(**kwargs)
        total, by_problem, by_language = self.count_submissions()
        if not total:
            return context

        summary = self.stats_row(_('Since contest start'), total)
        context['summary'] = summary
        categories = summary['categories']
        columns = ('AC', 'PENDING', 'PA', 'WA', 'CE', 'TLE', 'ERR', 'SC', 'OTHER')
        context['columns'] = [categories[code] for code in columns
                              if categories[code]['count'] or code not in ('SC', 'OTHER')]
        context['error_results'] = ERROR_RESULTS
        context['pending_statuses'] = Submission.IN_PROGRESS_GRADING_STATUS
        context['problem_stats'] = self.problem_rows(by_problem)
        context['language_stats'] = self.language_rows(by_language)
        context.update(self.get_sort_context())
        return context


ContestRankingProfile = namedtuple(
    'ContestRankingProfile',
    'id user css_class username points cumtime tiebreaker organization participation '
    'participation_rating problem_cells result_cell virtual display_name',
)

BestSolutionData = namedtuple('BestSolutionData', 'code points time state is_pretested')


def make_contest_ranking_profile(contest, participation, contest_problems, first_solves,
                                 frozen=False, result_hidden=False, can_see_submissions=False):
    def display_user_problem(contest_problem):
        if result_hidden:
            if hasattr(contest.format, 'display_hidden_problem_cell'):
                return contest.format.display_hidden_problem_cell(participation, contest_problem)
            return mark_safe('<td class="hidden-score">?</td>')
        format_data = (participation.format_data or {}).get(str(contest_problem.id))
        pending = getattr(participation, 'pending_counts', {}).get(contest_problem.id)
        if can_see_submissions and pending and not frozen:
            points = (format_data or {}).get('points', 0)
            if points != contest_problem.points:
                return contest.format.display_pending_problem(participation, contest_problem, pending, points)

        # When the contest format is changed, `format_data` might be invalid.
        # This will cause `display_user_problem` to error, so we display '???' instead.
        try:
            html = contest.format.display_user_problem(participation, contest_problem, first_solves, frozen)
        except (KeyError, TypeError, ValueError):
            return mark_safe('<td>???</td>')

        best_results = getattr(participation, 'best_results', {})
        res_info = best_results.get(contest_problem.id)
        res = res_info.get('result', '') if res_info else ''

        is_pending = False
        if frozen and format_data:
            frozen_points = format_data.get('frozen_points', format_data.get('points', 0))
            already_ac = frozen_points == contest_problem.points
            if not already_ac and (format_data.get('pending', 0) > 0 or format_data.get('is_frozen')):
                is_pending = True

        if is_pending:
            res_result = 'pending'
        else:
            points = 0
            if format_data:
                prefix = 'frozen_' if (frozen and 'frozen_points' in format_data) else ''
                points = format_data.get(prefix + 'points', 0)
            elif res_info:
                points = res_info.get('points', 0)

            has_submission = (
                res_info is not None or
                (format_data is not None and (
                    format_data.get('tries', 0) > 0 or
                    format_data.get('points', 0) > 0 or
                    format_data.get('pending', 0) > 0
                ))
            )

            if not has_submission:
                res = ''
            elif points == contest_problem.points:
                res = 'AC'
            elif points > 0:
                res = 'PA'
            else:
                if can_see_submissions:
                    res = res or 'WA'
                else:
                    res = ''

            res_result = res

        if res_result and html.startswith('<td'):
            html = mark_safe(html.replace('<td', f'<td data-submission-result="{res_result}"', 1))
        return html

    user = participation.user
    return ContestRankingProfile(
        id=user.id,
        user=user.user,
        css_class=user.css_class,
        username=user.username,
        points=participation.score if not frozen else participation.frozen_score,
        cumtime=participation.cumtime if not frozen else participation.frozen_cumtime,
        tiebreaker=participation.tiebreaker if not frozen else participation.frozen_tiebreaker,
        organization=user.organization,
        participation_rating=participation.rating.rating if hasattr(participation, 'rating') else None,
        problem_cells=[display_user_problem(contest_problem) for contest_problem in contest_problems],
        result_cell=(
            (contest.format.display_hidden_result_cell(participation)
             if hasattr(contest.format, 'display_hidden_result_cell')
             else mark_safe('<td class="user-points">?</td>'))
            if result_hidden
            else contest.format.display_participation_result(participation, frozen)
        ),
        participation=participation,
        virtual=participation.virtual,
        display_name=user.display_name,
    )


def base_contest_ranking_list(
    contest, problems, queryset, frozen=False, result_hidden=False, can_see_submissions=False, viewer_id=None,
):
    participations = list(
        queryset.select_related('user__user', 'user__display_badge', 'rating')
        .prefetch_related(
            Prefetch(
                'user__organizations',
                queryset=Organization.objects.filter(is_unlisted=False).defer('about'),
            ),
        )
        .defer(
            'user__about',
        ),
    )

    # A frozen board uses only its snapshot. For private submission lists
    # limit the query to the viewer's own participations, including virtual ones.
    visible = participations if can_see_submissions else [p for p in participations if p.user_id == viewer_id]
    if visible and not frozen and not result_hidden:
        best_results = defaultdict(dict)
        pending_counts = defaultdict(Counter)
        submissions = ContestSubmission.objects.filter(participation__in=visible).order_by(
            'submission__date', 'id',
        ).values(
            'participation_id', 'problem_id', 'points', 'submission__result', 'submission__status',
        )
        for sub in submissions.iterator():
            part_id = sub['participation_id']
            prob_id = sub['problem_id']
            if sub['submission__status'] in Submission.IN_PROGRESS_GRADING_STATUS:
                pending_counts[part_id][prob_id] += 1
                continue
            points = sub['points'] if sub['points'] is not None else 0
            result = sub['submission__result'] or sub['submission__status'] or ''

            existing = best_results[part_id].get(prob_id)
            if not existing or points >= existing['points']:
                best_results[part_id][prob_id] = {
                    'points': points,
                    'result': result,
                }

        for participation in visible:
            participation.best_results = best_results.get(participation.id, {})
            participation.pending_counts = pending_counts.get(participation.id, {})

    first_solves, total_ac = contest.format.get_first_solves_and_total_ac(problems, participations, frozen)
    users = [
        make_contest_ranking_profile(
            contest, participation, problems, first_solves, frozen, result_hidden,
            can_see_submissions=can_see_submissions or participation.user_id == viewer_id,
        )
        for participation in participations
    ]
    return users, total_ac


def base_contest_ranking_queryset(contest):
    return contest.users.filter(virtual__gt=ContestParticipation.SPECTATE) \
        .annotate(submission_count=Count('submission')) \
        .order_by('is_disqualified', '-score', 'cumtime', 'tiebreaker', '-submission_count', 'pk')


def base_contest_frozen_ranking_queryset(contest):
    return contest.users.filter(virtual__gt=ContestParticipation.SPECTATE) \
        .annotate(submission_count=Count('submission')) \
        .order_by('is_disqualified', '-frozen_score', 'frozen_cumtime', 'frozen_tiebreaker', '-submission_count', 'pk')


def contest_ranking_list(contest, problems, frozen=False, can_see_submissions=False):
    return base_contest_ranking_list(contest, problems, base_contest_ranking_queryset(contest),
                                     frozen=frozen, can_see_submissions=can_see_submissions)


def get_contest_ranking_list(request, contest, participation=None, ranking_list=contest_ranking_list, ranker=ranker):
    problems = list(contest.contest_problems.select_related('problem').defer('problem__description').order_by('order'))
    users, total_ac = ranking_list(
        contest, problems,
        can_see_submissions=contest.can_see_full_submission_list(request.user),
    )
    users = ranker(users, key=attrgetter('points', 'cumtime', 'tiebreaker'))

    return users, problems, total_ac


class ContestRankingBase(ContestMixin, TitleMixin, DetailView):
    template_name = 'contest/ranking.html'
    ranking_table_template = get_template('contest/ranking-table.html')
    tab = None

    def get_title(self):
        raise NotImplementedError()

    def get_content_title(self):
        return self.object.name

    def get_ranking_list(self):
        raise NotImplementedError()

    @property
    def is_frozen(self):
        return False

    def check_can_see_own_scoreboard(self):
        if not self.object.can_see_own_scoreboard(self.request.user):
            raise Http404()

    def get_rendered_ranking_table(self):
        users, problems, total_ac = self.get_ranking_list()
        users = list(users)
        if not users:
            return get_template('contest/empty-ranking.html').render(request=self.request, context={
                'contest': self.object, 'is_frozen': self.is_frozen,
            })

        return self.ranking_table_template.render(request=self.request, context={
            'table_id': 'ranking-table',
            'users': users,
            'problems': problems,
            'total_ac': total_ac,
            'contest': self.object,
            'has_rating': self.object.ratings.exists(),
            'is_frozen': self.is_frozen,
            'perms': PermWrapper(self.request.user),
            'can_edit': self.can_edit,

            'is_ICPC_format': (self.object.format.name == ICPCContestFormat.name),
        })

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        self.check_can_see_own_scoreboard()

        context['rendered_ranking_table'] = self.get_rendered_ranking_table()
        context['tab'] = self.tab
        return context

    def get(self, request, *args, **kwargs):
        if 'raw' in request.GET:
            self.object = self.get_object()

            self.check_can_see_own_scoreboard()

            return HttpResponse(self.get_rendered_ranking_table(), content_type='text/plain')

        return super().get(request, *args, **kwargs)


class ContestRanking(ContestRankingBase):
    tab = 'ranking'

    def get_title(self):
        return _('%s Rankings') % self.object.name

    @cached_property
    def show_virtual(self):
        if 'show_virtual' in self.request.GET:
            value = self.request.GET.get('show_virtual').lower() == 'true'
            self.request.session['show_virtual'] = value
            return value
        return self.request.session.get('show_virtual', False)

    @cached_property
    def is_frozen(self):
        return self.object.is_frozen and not self.object.can_see_full_submission_list(self.request.user)

    @property
    def cache_key(self):
        return f'contest_ranking_cache_{self.object.key}_{self.show_virtual}_{self.is_frozen}_' \
               f'{self.request.LANGUAGE_CODE}'

    @property
    def bypass_cache_ranking(self):
        return self.object.scoreboard_cache_timeout == 0 or \
            self.object.can_see_full_submission_list(self.request.user) or \
            (self.request.user.is_authenticated and not self.object.can_see_full_scoreboard(self.request.user))

    def get_ranking_queryset(self):
        if self.is_frozen:
            queryset = base_contest_frozen_ranking_queryset(self.object)
        else:
            queryset = base_contest_ranking_queryset(self.object)
        if not self.show_virtual:
            queryset = queryset.filter(virtual=ContestParticipation.LIVE)
        return queryset

    def get_full_ranking_list(self):
        queryset = self.get_ranking_queryset()
        # Never put viewer-specific queue information in the shared HTML cache.
        viewer_id = None
        if self.request.user.is_authenticated and self.bypass_cache_ranking:
            viewer_id = self.request.profile.pk
        return get_contest_ranking_list(
            self.request, self.object,
            ranking_list=partial(base_contest_ranking_list, queryset=queryset, frozen=self.is_frozen,
                                 viewer_id=viewer_id),
        )

    def get_ranking_list(self):
        if not self.object.can_see_full_scoreboard(self.request.user):
            queryset = self.object.users.filter(
                user=self.request.profile,
                virtual__gte=ContestParticipation.LIVE,
            ).order_by('virtual')
            return get_contest_ranking_list(
                self.request, self.object,
                ranking_list=partial(base_contest_ranking_list, queryset=queryset, viewer_id=self.request.profile.pk),
                ranker=lambda users, key: ((_('???'), user) for user in users),
            )

        return self.get_full_ranking_list()

    def get_rendered_ranking_table(self):
        if self.bypass_cache_ranking:
            return super().get_rendered_ranking_table()

        rendered_ranking_table = cache.get(self.cache_key, None)
        if rendered_ranking_table is None:
            rendered_ranking_table = super().get_rendered_ranking_table()
            cache.set(self.cache_key, rendered_ranking_table, self.object.scoreboard_cache_timeout)

        return rendered_ranking_table

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['has_rating'] = self.object.ratings.exists()
        context['show_virtual'] = self.show_virtual
        context['is_frozen'] = self.is_frozen
        context['cache_timeout'] = 0 if self.bypass_cache_ranking else self.object.scoreboard_cache_timeout
        return context


class ContestFinalRanking(LoginRequiredMixin, ContestRanking):
    page_type = 'final_ranking'

    @cached_property
    def is_frozen(self):
        return False

    def get_ranking_list(self):
        if not self.object.is_editable_by(self.request.user):
            raise Http404()
        if not self.object.format.has_hidden_subtasks:
            raise Http404()
        queryset = base_contest_ranking_queryset(self.object)
        if not self.show_virtual:
            queryset = queryset.filter(virtual=ContestParticipation.LIVE)
        return get_contest_ranking_list(
            self.request, self.object,
            ranking_list=partial(base_contest_ranking_list, queryset=queryset, frozen=False),
        )


class ContestPublicRanking(ContestRanking):
    def check_can_see_own_scoreboard(self):
        # ignore this check, we want to show the scoreboard to everyone
        pass

    def get_ranking_list(self):
        # ignore the `can_see_full_scoreboard` check
        return self.get_full_ranking_list()

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        ranking_access_code = self.object.ranking_access_code
        if not ranking_access_code or not constant_time_compare(request.GET.get('code', ''), ranking_access_code):
            return generic_message(
                request, _('Ranking access code required'),
                _('You need to provide a valid ranking access code to access this page.'),
                status=403,
            )

        return super().get(request, *args, **kwargs)


class ContestOfficialRanking(ContestRankingBase):
    template_name = 'contest/official-ranking.html'
    ranking_table_template = get_template('contest/official-ranking-table.html')
    tab = 'official_ranking'

    def get_title(self):
        return _('%s Official Rankings') % self.object.name

    def get_ranking_list(self):
        def display_points(points):
            return format_html(
                '<td class="user-points">{points}</td>',
                points=floatformat(points),
            )

        users, problems = parse_csv_ranking(self.object.csv_ranking)

        for user in users:
            user['result_cell'] = display_points(user['total_score'])
            user['problem_cells'] = [display_points(points) for points in user['scores']]

        users = list(ranker(users, key=itemgetter('total_score')))

        return users, problems, {}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['has_rating'] = False
        return context

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        if not self.object.csv_ranking:
            raise Http404()

        # If the csv_ranking is an url, redirect to it
        # (the check is not perfect, but it's good enough)
        if self.object.csv_ranking.startswith('http'):
            return redirect(self.object.csv_ranking)

        return super().get(request, *args, **kwargs)


class CombinedContestRankingView(TitleMixin, DetailView):
    model = CombinedContestRanking
    context_object_name = 'ranking'
    slug_url_kwarg = 'ranking'
    slug_field = 'key'
    template_name = 'contest/combined-ranking.html'

    def get_title(self):
        return _('%s Rankings') % self.object.name

    def get_content_title(self):
        return self.object.name

    def get_object(self, queryset=None):
        ranking = super().get_object(queryset)
        if not ranking.is_visible and not self.request.user.has_perm('judge.change_combinedcontestranking'):
            raise Http404()
        return ranking

    @staticmethod
    def _contest_uses_cumtime(contest):
        if contest.format_name in ('default', 'icpc', 'vnoj', 'voi', 'atcoder'):
            return True
        config = getattr(contest.format, 'config', None) or {}
        return bool(config.get('cumtime') or config.get('last_score_altering'))

    def get_ranking_data(self):
        user = self.request.user
        all_contests = list(
            self.object.contests.prefetch_related(
                'organizations', 'authors', 'curators', 'testers',
                'private_contestants', 'view_contest_scoreboard',
            ).order_by('start_time', 'key'),
        )
        contests = [
            contest for contest in all_contests
            if contest.is_accessible_by(user) and contest.can_see_full_scoreboard(user)
        ]
        show_penalty = bool(contests) and all(contest.format.name == ICPCContestFormat.name for contest in contests)
        use_cumtime = any(self._contest_uses_cumtime(contest) for contest in contests)
        precision = max((contest.points_precision for contest in contests), default=3)
        contest_is_frozen = {
            contest.id: contest.is_frozen and not contest.can_see_full_submission_list(user)
            for contest in contests
        }
        contest_ids = [contest.id for contest in contests]
        contest_problems = list(
            ContestProblem.objects
            .filter(contest_id__in=contest_ids)
            .select_related('contest', 'problem')
            .order_by('contest__start_time', 'contest__key', 'order'),
        )
        problems_by_contest = defaultdict(list)
        for problem in contest_problems:
            problems_by_contest[problem.contest_id].append(problem)

        profiles = {}
        scores = defaultdict(float)
        problem_scores = defaultdict(dict)
        cumtimes = defaultdict(int)
        tiebreakers = defaultdict(float)

        participations = (
            ContestParticipation.objects
            .filter(contest_id__in=contest_ids, virtual=ContestParticipation.LIVE, is_disqualified=False)
            .select_related('user__user', 'user__display_badge')
            .prefetch_related(Prefetch(
                'user__organizations',
                queryset=Organization.objects.filter(is_unlisted=False).defer('about'),
            ))
        )

        for participation in participations:
            profile = participation.user
            profiles[profile.id] = profile
            is_frozen = contest_is_frozen[participation.contest_id]
            scores[profile.id] += participation.frozen_score if is_frozen else participation.score
            for contest_problem in problems_by_contest[participation.contest_id]:
                format_data = (participation.format_data or {}).get(str(contest_problem.id))
                if format_data is not None:
                    if is_frozen:
                        pts = format_data.get('frozen_points', format_data.get('points', 0))
                    else:
                        pts = format_data.get('points', 0)
                    problem_scores[profile.id][contest_problem.id] = round(pts, precision)
            cumtimes[profile.id] += participation.frozen_cumtime if is_frozen else participation.cumtime
            tiebreakers[profile.id] += participation.frozen_tiebreaker if is_frozen else participation.tiebreaker

        rows = []
        for profile_id, profile in profiles.items():
            profile.problem_scores = problem_scores[profile_id]
            profile.total_score = round(scores[profile_id], precision)
            profile.total_cumtime = cumtimes[profile_id]
            profile.total_tiebreaker = round(tiebreakers[profile_id], 6)
            rows.append(profile)

        if use_cumtime:
            rank_key = attrgetter('total_score', 'total_cumtime', 'total_tiebreaker')
            rows.sort(key=lambda profile: (
                -profile.total_score, profile.total_cumtime, profile.total_tiebreaker, profile.user.username,
            ))
        else:
            rank_key = attrgetter('total_score', 'total_tiebreaker')
            rows.sort(key=lambda profile: (-profile.total_score, profile.total_tiebreaker, profile.user.username))
        rows = list(ranker(rows, key=rank_key))
        return contests, contest_problems, rows, show_penalty

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        contests, problems, users, show_penalty = self.get_ranking_data()
        context['contests'] = contests
        context['problems'] = problems
        # Preserve the visible task order, even if multiple contests reuse a problem code.
        context['problem_groups'] = Counter(problem.contest for problem in problems).items()
        context['users'] = users
        context['show_penalty'] = show_penalty
        return context


class ContestResolverMixin(ContestMixin):
    tab = 'resolver'

    def get_title(self):
        return _('%s Resolver') % self.object.name

    def get_content_title(self):
        return self.object.name

    def resolver_error(self, title, message, status):
        return generic_message(self.request, title, message, status=status)

    def validate_resolver_access(self):
        if not (self.can_edit or self.request.user.is_staff or self.request.user.is_superuser):
            return self.resolver_error(
                _('Permission denied'), _('You do not have permission to access the resolver for this contest.'), 403,
            )
        if not self.object.ended and not self.can_edit:
            return self.resolver_error(
                _('Resolver unavailable'), _('The resolver is only available after the contest ends.'), 403,
            )
        if self.object.csv_ranking:
            return self.resolver_error(
                _('Resolver unavailable'),
                _('This contest uses an official CSV ranking, so a reliable resolver replay is unavailable.'), 409,
            )
        if not supports_resolver(self.object):
            return self.resolver_error(
                _('Resolver unavailable'),
                _('Resolver replay is currently only supported for ICPC and VNOJ contests.'), 404,
            )


@method_decorator(never_cache, name='dispatch')
class ContestResolverView(ContestResolverMixin, TitleMixin, DetailView):
    template_name = 'contest/resolver.html'

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        denial = self.validate_resolver_access()
        if denial is not None:
            return denial
        context = self.get_context_data(object=self.object)
        return self.render_to_response(context)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['resolver_data_url'] = reverse('contest_resolver_data', args=[self.object.key])
        return context


@method_decorator(never_cache, name='dispatch')
class ContestResolverDataView(ContestResolverMixin, SingleObjectMixin, View):
    def dispatch(self, request, *args, **kwargs):
        try:
            return super(ContestMixin, self).dispatch(request, *args, **kwargs)
        except Http404:
            return JsonResponse({'error': _('No such contest.')}, status=404)
        except PrivateContestError:
            return JsonResponse({'error': _('Access to this contest is denied.')}, status=403)
        except PermissionDenied as e:
            return JsonResponse({'error': str(e) or _('Permission denied.')}, status=403)

    def resolver_error(self, title, message, status):
        return JsonResponse({'error': message}, status=status)

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        denial = self.validate_resolver_access()
        if denial is not None:
            return denial
        if request.GET.get('view') != 'standings':
            return JsonResponse(build_resolver_payload(self.object))

        ranking = (base_contest_frozen_ranking_queryset if self.object.frozen_last_minutes > 0
                   else base_contest_ranking_queryset)
        try:
            data = build_resolver_standings(self.object, ranking(self.object), reveal=request.GET.get('reveal') == '1')
        except InvalidStandings:
            return JsonResponse({'error': _('The saved standings are incomplete.')}, status=409)
        return JsonResponse(data)


class ContestParticipationDisqualify(ContestMixin, SingleObjectMixin, View):
    def get_object(self, queryset=None):
        contest = super().get_object(queryset)
        if not contest.is_editable_by(self.request.user):
            raise Http404()
        return contest

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()

        try:
            participation = self.object.users.get(pk=request.POST.get('participation'))
        except ObjectDoesNotExist:
            pass
        else:
            participation.set_disqualified(not participation.is_disqualified)
        return HttpResponseRedirect(reverse('contest_ranking', args=(self.object.key,)))


class ContestMossMixin(ContestMixin, PermissionRequiredMixin):
    permission_required = 'judge.moss_contest'
    permission_denied_message = _('You are not allowed to run MOSS.')

    def get_object(self, queryset=None):
        contest = super().get_object(queryset)
        if settings.MOSS_API_KEY is None or not contest.is_editable_by(self.request.user):
            raise Http404()
        return contest


class ContestMossView(ContestMossMixin, TitleMixin, DetailView):
    template_name = 'contest/moss.html'

    def get_title(self):
        return _('%s MOSS Results') % self.object.name

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        problems = list(map(attrgetter('problem'), self.object.contest_problems.order_by('order')
                                                              .select_related('problem')))
        languages = list(map(itemgetter(0), ContestMoss.LANG_MAPPING))

        results = {(r.problem_id, r.language): r for r in ContestMoss.objects.filter(contest=self.object)}
        context['languages'] = languages
        context['has_results'] = bool(results)
        context['moss_results'] = [
            (problem, [results.get((problem.id, language)) for language in languages]) for problem in problems
        ]

        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        status = run_moss.delay(self.object.key)
        return redirect_to_task_status(
            status, message=_('Running MOSS for %s...') % (self.object.name,),
            redirect=reverse('contest_moss', args=(self.object.key,)),
        )


class ContestMossDelete(ContestMossMixin, SingleObjectMixin, View):
    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        ContestMoss.objects.filter(contest=self.object).delete()
        return HttpResponseRedirect(reverse('contest_moss', args=(self.object.key,)))


class ContestTagDetailAjax(DetailView):
    model = ContestTag
    slug_field = slug_url_kwarg = 'name'
    context_object_name = 'tag'
    template_name = 'contest/tag-ajax.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        organization = getattr(self.request, 'organization', None)
        slug = self.request.GET.get('organization')
        if slug and not organization:
            organization = Organization.objects.filter(slug=slug).first()
        if organization and organization_access(self.request.user, organization)['contests']:
            context['list_url'] = reverse('contest_list_organization', args=[organization.slug])
        else:
            context['list_url'] = reverse('contest_list')
        return context


class ContestTagDetail(TitleMixin, ContestTagDetailAjax):
    template_name = 'contest/tag.html'

    def get_title(self):
        return _('Contest tag: %s') % self.object.name


class CreateContest(PermissionRequiredMixin, TitleMixin, CreateView):
    template_name = 'contest/create.html'
    model = Contest
    form_class = ContestForm
    permission_required = 'judge.add_contest'
    permission_denied_message = _('You are not allowed to create contests.')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_title(self):
        return _('Create new contest')

    def get_content_title(self):
        return _('Create new contest')

    def get_contest_problem_formset(self):
        if self.request.POST:
            return ProposeContestProblemFormSet(self.request.POST, form_kwargs={'user': self.request.user})
        return ProposeContestProblemFormSet(form_kwargs={'user': self.request.user})

    def get_context_data(self, **kwargs):
        data = super().get_context_data(**kwargs)
        if 'contest_problem_formset' not in kwargs:
            data['contest_problem_formset'] = self.get_contest_problem_formset()
        return data

    def save_contest_form(self, form):
        self.object = form.save()
        self.object.authors.add(self.request.profile)
        self.object.save()

    def post(self, request, *args, **kwargs):
        self.object = None
        form = self.get_form()
        form_set = self.get_contest_problem_formset()
        if form.is_valid() and form_set.is_valid():
            with revisions.create_revision(atomic=True):
                self.save_contest_form(form)
                for problem in form_set.save(commit=False):
                    problem.contest = self.object
                    problem.save()

                revisions.set_comment(_('Created on site'))
                revisions.set_user(self.request.user)
            on_new_contest.delay(self.object.key)
            return HttpResponseRedirect(self.get_success_url())
        else:
            return self.render_to_response(
                self.get_context_data(form=form, contest_problem_formset=form_set),
            )

    def dispatch(self, request, *args, **kwargs):
        try:
            return super().dispatch(request, *args, **kwargs)
        except PermissionDenied as e:
            return generic_message(request, _('Permission denied'), e, status=403)


class EditContest(ContestMixin, LoginRequiredMixin, TitleMixin, DraftUpdateView):
    template_name = 'contest/edit.html'
    model = Contest
    form_class = ContestForm

    def get_object(self, queryset=None):
        contest = super(EditContest, self).get_object(queryset)
        if not contest.is_editable_by(self.request.user):
            raise PermissionDenied(_('You are not allowed to edit this contest.'))
        return contest

    def get_form_kwargs(self):
        kwargs = super(EditContest, self).get_form_kwargs()
        # Due to some limitation with query set in select2
        # We only support this if the contest is private for only
        # 1 organization
        if self.object.is_organization_private and self.object.organizations.count() == 1:
            kwargs['org_pk'] = self.object.organizations.values_list('pk', flat=True)[0]

        kwargs['user'] = self.request.user
        return kwargs

    def get_title(self):
        return _('Editing contest {0}').format(self.object.name)

    def get_content_title(self):
        return mark_safe(escape(_('Editing contest %s')) % (
            format_html('<a href="{1}">{0}</a>', self.object.name,
                        reverse('contest_view', args=[self.object.key]))))

    def get_contest_problem_formset(self):
        instance = getattr(self, 'object', None) or self.get_object()
        if self.request.POST:
            return ProposeContestProblemFormSet(self.request.POST, instance=instance,
                                                form_kwargs={'user': self.request.user})
        return ProposeContestProblemFormSet(instance=instance, form_kwargs={'user': self.request.user})

    def get_context_data(self, **kwargs):
        data = super().get_context_data(**kwargs)
        if 'contest_problem_formset' not in kwargs:
            data['contest_problem_formset'] = self.get_contest_problem_formset()
        return data

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form = self.get_form()
        form_set = self.get_contest_problem_formset()

        if form.is_valid() and form_set.is_valid():
            needs_rescore = not Contest.SCORING_FIELDS.isdisjoint(form.changed_data) or form_set.has_changed()
            with revisions.create_revision(atomic=True):
                self.object = form.save()
                problems = form_set.save(commit=False)

                for problem in form_set.deleted_objects:
                    problem.delete()

                for problem in problems:
                    problem.contest = self.object
                    problem.save()

                revisions.set_comment(_('Edited from site'))
                revisions.set_user(self.request.user)

                if needs_rescore:
                    contest_key = self.object.key
                    transaction.on_commit(lambda: rescore_contest.delay(contest_key))

            return HttpResponseRedirect(self.get_success_url())
        else:
            return self.render_to_response(
                self.get_context_data(object=self.object, form=form, contest_problem_formset=form_set),
            )


class ContestDataMixin(ContestMixin, LoginRequiredMixin):
    @cached_property
    def data_path(self):
        return os.path.join(settings.DMOJ_CONTEST_DATA_CACHE, export_filename('contest', self.object.id))

    def get_object(self, queryset=None):
        if not settings.DMOJ_CONTEST_DATA_DOWNLOAD:
            raise Http404()
        contest = super().get_object(queryset)
        if not contest.is_editable_by(self.request.user):
            raise PermissionDenied(_('You are not allowed to edit this contest.'))
        if not contest.ended:
            raise PermissionDenied(_('Please wait until the contest has ended to download data.'))
        return contest


class ContestPrepareData(ContestDataMixin, TitleMixin, SingleObjectMixin, PrepareDataMixin, FormView):
    title = gettext_lazy('Download contest data')
    form_class = ContestDownloadDataForm
    export_kind = 'contest'
    export_task = prepare_contest_data

    @property
    def export_owner(self):
        return self.object

    @property
    def rate_limit(self):
        return settings.DMOJ_CONTEST_DATA_DOWNLOAD_RATELIMIT

    def progress_message(self):
        return _('Preparing data for %s...') % self.object.name

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        return super().post(request, *args, **kwargs)


class ContestDownloadData(ContestDataMixin, SingleObjectMixin, View):
    def get(self, request, *args, **kwargs):
        self.object = self.get_object()

        if not os.path.exists(self.data_path):
            raise Http404()

        internal = getattr(settings, 'DMOJ_CONTEST_DATA_INTERNAL', None)
        url_path = internal and internal.rstrip('/') + '/' + os.path.basename(self.data_path)
        return export_response(request, url_path, self.data_path, f'{self.object.key}-data.zip')
