import json
import os
from calendar import Calendar, SUNDAY, monthrange
from collections import defaultdict, namedtuple
from datetime import date, datetime, time, timedelta
from functools import partial
from operator import attrgetter, itemgetter

from django import forms
from django.conf import settings
from django.contrib.auth.context_processors import PermWrapper
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured, ObjectDoesNotExist, PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import BooleanField, Case, Count, F, FloatField, IntegerField, Max, Min, Q, Sum, Value, When
from django.db.models.expressions import CombinedExpression
from django.db.models.query import Prefetch
from django.http import Http404, HttpResponse, HttpResponseForbidden, HttpResponseRedirect, JsonResponse
from django.shortcuts import redirect, render
from django.template.defaultfilters import date as date_filter, floatformat
from django.template.loader import get_template
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_cache_control
from django.utils.crypto import constant_time_compare
from django.utils.functional import cached_property
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe
from django.utils.timezone import make_aware
from django.utils.translation import gettext as _, gettext_lazy
from django.views.generic import FormView, ListView, TemplateView, View
from django.views.generic.detail import DetailView, SingleObjectMixin
from django.views.generic.edit import CreateView, UpdateView
from icalendar import Calendar as ICalendar, Event
from reversion import revisions

from judge.comments import CommentedDetailView
from judge.contest_format import ICPCContestFormat
from judge.contest_format import IOIContestFormat
from judge.forms import ContestAnnouncementForm, ContestCloneForm, ContestDownloadDataForm, ContestForm, \
    ProposeContestProblemFormSet
from judge.models import CombinedContestRanking, Contest, ContestAnnouncement, ContestMoss, ContestParticipation, \
    ContestProblem, ContestTag, Language, Organization, Problem, ProblemClarification, ProblemTranslation, Submission
from judge.tasks import on_new_contest, prepare_contest_data, rescore_contest, run_moss
from judge.utils.celery import redirect_to_task_status, task_status_by_id, task_status_url_by_id
from judge.utils.cms import parse_csv_ranking
from judge.utils.file_cache import export_filename
from judge.utils.opengraph import generate_opengraph
from judge.utils.problems import _get_result_data, user_attempted_ids, user_completed_ids
from judge.utils.ranker import ranker
from judge.utils.resolver import build_resolver_payload, supports_resolver
from judge.utils.stats import get_bar_chart, get_pie_chart, get_stacked_bar_chart
from judge.utils.views import DiggPaginatorMixin, QueryStringSortMixin, SingleObjectFormView, TitleMixin, \
    export_response, generic_message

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
    hide_private_contests = False

    def get_queryset(self):
        if self.hide_private_contests is not None:
            if 'hide_private_contests' in self.request.GET:
                self.hide_private_contests = self.request.session['hide_private_contests'] \
                                           = self.request.GET.get('hide_private_contests').lower() == 'true'
            else:
                self.hide_private_contests = self.request.session.get('hide_private_contests', False)

        queryset = Contest.get_visible_contests(self.request.user)
        if self.hide_private_contests:
            queryset = queryset.filter(is_organization_private=False)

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

    @cached_property
    def _now(self):
        return timezone.now()

    def get(self, request, *args, **kwargs):
        if 'page' in kwargs:
            query = request.GET.copy()
            query['page'] = kwargs['page']
            return HttpResponseRedirect('%s?%s#past-contests' % (reverse('contest_list'), query.urlencode()))
        return super().get(request, *args, **kwargs)

    def _get_queryset(self):
        return super().get_queryset().prefetch_related('tags', 'organizations', 'authors', 'curators', 'testers')

    def _get_filtered_queryset(self):
        query_set = self._get_queryset()
        self.tag_filter = ' '.join(self.request.GET.getlist('tag')).strip()
        if self.tag_filter:
            query_set = query_set.filter(tags__name=self.tag_filter)
        return query_set

    def get_queryset(self):
        self.virtual_only = self.request.GET.get('virtual') == '1'
        self.search_query = None
        query_set = self._get_filtered_queryset().order_by(self.order, 'key').filter(end_time__lt=self._now)
        if self.virtual_only:
            query_set = query_set.filter(disallow_virtual=False)
        if 'search' in self.request.GET:
            self.search_query = search_query = ' '.join(self.request.GET.getlist('search')).strip()
            if search_query:
                query_set = query_set.filter(Q(key__icontains=search_query) | Q(name__icontains=search_query))
        return query_set

    def get_paginator(self, queryset, per_page, orphans=0, allow_empty_first_page=True, **kwargs):
        return super().get_paginator(queryset, per_page, orphans, allow_empty_first_page,
                                     count=queryset.values('id').count(), **kwargs)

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
        context['now'] = self._now
        context['page_suffix'] = '#past-contests'
        context['virtual_only'] = self.virtual_only
        if self.search_query or self.virtual_only:
            query = self.request.GET.copy()
            for key in ('virtual', 'search', 'page'):
                query.pop(key, None)
            query_string = '?' + query.urlencode() if query else ''
            context['clear_archive_url'] = self.request.path + query_string + '#past-contests'
        context['search_query'] = self.search_query
        context['tag_filter'] = self.tag_filter
        visible_for_tags = Contest.get_visible_contests(self.request.user)
        if self.hide_private_contests:
            visible_for_tags = visible_for_tags.filter(is_organization_private=False)
        context['tag_filter_options'] = ContestTag.objects.filter(
            contests__in=visible_for_tags,
        ).distinct().order_by('name')
        context.update(self.get_sort_context())
        context.update(self.get_sort_paginate_context())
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
    def can_view_all_problems(self):
        if self.is_editor or self.is_tester or self.request.user.is_superuser:
            return True
        if self.is_in_contest:
            return True
        if not self.object.ended:
            return False
        problems = Problem.objects.filter(contests__contest=self.object).prefetch_related(
            'organizations', 'authors', 'curators', 'testers',
        )
        return all(
            problem.is_accessible_by(self.request.user, skip_contest_problem_check=True)
            for problem in problems
        )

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

    def get_practice_review(self, context):
        if not self.object.ended or self.request.in_contest or not self.request.user.is_authenticated:
            return
        live = context['live_participation']
        if live and (live.pre_registered or live.is_disqualified):
            live = None
        virtual = (self.request.profile.contest_history
                   .filter(contest=self.object, virtual__gt=0, is_disqualified=False).order_by('-virtual').first())
        if virtual:
            virtual.contest = self.object
            if not virtual.ended:
                virtual = None
        if not (live or virtual):
            return

        visible = Problem.get_visible_problems(self.request.user).filter(contests__contest=self.object)
        available_ids = set(visible.values_list('pk', flat=True))
        remaining = [problem for problem in context['contest_problems']
                     if problem.pk in available_ids and problem.pk not in context['completed_problem_ids']]
        return {
            'live': live,
            'virtual': virtual,
            'show_scores': (self.object.show_scoreboard and not self.object.is_frozen and
                            not self.object.format.has_hidden_subtasks and not self.object.csv_ranking),
            'available_count': len(available_ids),
            'solved_count': len(available_ids) - len(remaining),
            'remaining': remaining,
        }

    def get_context_data(self, **kwargs):
        context = super(ContestDetail, self).get_context_data(**kwargs)
        context['can_view_all_problems'] = self.can_view_all_problems
        context['contest_problems'] = Problem.objects.filter(contests__contest=self.object) \
            .order_by('contests__order').defer('description') \
            .annotate(has_public_editorial=Case(
                When(solution__is_public=True, solution__publish_on__lte=timezone.now(), then=True),
                default=False,
                output_field=BooleanField(),
            ), contest_points=F('contests__points')) \
            .add_i18n_name(self.request.LANGUAGE_CODE)

        # convert to problem points in contest instead of actual points
        for p in context['contest_problems']:
            p.points = p.contest_points

        context['metadata'] = {
            'has_public_editorials': any(
                problem.is_public and problem.has_public_editorial for problem in context['contest_problems']
            ) if self.object.ended else False,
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

        clarifications = list(
            ProblemClarification.objects.filter(problem__contests__contest=self.object)
            .select_related('problem')
            .order_by('-date'),
        )
        context['has_clarifications'] = bool(clarifications)
        context['clarifications'] = clarifications
        announcements = list(ContestAnnouncement.objects.filter(contest=self.object).order_by('-date'))
        context['has_announcements'] = bool(announcements)
        context['announcements'] = announcements
        context['can_announce'] = self.object.is_editable_by(self.request.user)

        authenticated = self.request.user.is_authenticated
        context['completed_problem_ids'] = user_completed_ids(self.request.profile) if authenticated else []
        context['attempted_problem_ids'] = user_attempted_ids(self.request.profile) if authenticated else []

        context['practice_review'] = self.get_practice_review(context)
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
            problem.points = contest_problem.points
            contest_problems.append(problem)
        context['contest_problems'] = contest_problems

        authenticated = self.request.user.is_authenticated
        context['completed_problem_ids'] = user_completed_ids(self.request.profile) if authenticated else []
        context['attempted_problem_ids'] = user_attempted_ids(self.request.profile) if authenticated else []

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
    access_code = forms.CharField(max_length=255, widget=forms.PasswordInput(attrs={
        'autocomplete': 'off', 'autocapitalize': 'none', 'spellcheck': 'false',
    }))

    def mark_invalid(self):
        self.fields['access_code'].widget.attrs.update({'aria-invalid': 'true', 'aria-describedby': 'code-error'})


class ContestRegister(LoginRequiredMixin, ContestMixin, SingleObjectMixin, View):
    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        if not self.object.access_code:
            return HttpResponseRedirect(reverse('contest_view', args=(self.object.key,)))
        return self.ask_for_access_code()

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        try:
            return self.register_contest(request)
        except ContestAccessDenied:
            if 'access_code' in request.POST:
                return self.ask_for_access_code(ContestAccessCodeForm(request.POST))
            else:
                return HttpResponseRedirect(request.path)

    def register_contest(self, request, access_code=None):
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

    def ask_for_access_code(self, form=None):
        contest = self.object
        wrong_code = False
        if form:
            if form.is_valid():
                if constant_time_compare(form.cleaned_data['access_code'], contest.access_code):
                    return self.register_contest(self.request, form.cleaned_data['access_code'])
                wrong_code = True
        else:
            form = ContestAccessCodeForm()
        if wrong_code or form.errors:
            form.mark_invalid()
        return render(self.request, 'contest/access_code.html', {
            'form': form, 'wrong_code': wrong_code, 'contest': contest, 'submit_label': _('Register'),
            'title': _('Enter access code for "%s"') % contest.name,
        })


class ContestJoin(LoginRequiredMixin, ContestMixin, SingleObjectMixin, View):
    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        if self.object.ended:
            if self.object.disallow_virtual or self.is_in_contest:
                return HttpResponseRedirect(self.object.get_absolute_url())
            if not request.user.is_superuser and self.object.banned_users.filter(pk=request.profile.pk).exists():
                return HttpResponseRedirect(self.object.get_absolute_url())
            return self.ask_for_access_code()
        if not self.object.access_code:
            return HttpResponseRedirect(reverse('contest_view', args=(self.object.key,)))
        return self.ask_for_access_code()

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        try:
            return self.join_contest(request)
        except ContestAccessDenied:
            if 'access_code' in request.POST:
                return self.ask_for_access_code(ContestAccessCodeForm(request.POST))
            else:
                return HttpResponseRedirect(request.path)

    def join_contest(self, request, access_code=None):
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

            contest.join_virtual(profile)
            return HttpResponseRedirect(contest.get_absolute_url())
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
        profile.save(update_fields=['current_contest'])
        contest._updating_stats_only = True
        contest.update_user_count()
        return HttpResponseRedirect(reverse('contest_view', args=(contest.key,)))

    def ask_for_access_code(self, form=None):
        contest = self.object
        wrong_code = False
        if form:
            if form.is_valid():
                if constant_time_compare(form.cleaned_data['access_code'], contest.access_code):
                    return self.join_contest(self.request, form.cleaned_data['access_code'])
                wrong_code = True
        else:
            form = ContestAccessCodeForm()
        virtual = contest.ended and not contest.disallow_virtual
        if wrong_code or form.errors:
            form.mark_invalid()
        return render(self.request, 'contest/access_code.html', {
            'form': form if not virtual or (contest.access_code and not self.can_edit) else None,
            'wrong_code': wrong_code, 'contest': contest, 'virtual': virtual,
            'submit_label': _('Start virtual contest') if virtual else _('Join Contest'),
            'title': _('Virtual contest') if virtual else _('Enter access code for "%s"') % contest.name,
        })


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

        expected = request.POST.get('participation')
        if expected is None or expected == str(profile.current_contest_id):
            profile.remove_contest()
        return HttpResponseRedirect(contest.get_absolute_url())


ContestDay = namedtuple('ContestDay', 'date is_pad is_today starts ends oneday')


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

    def get_contest_data(self, start, end):
        end += timedelta(days=1)
        contests = self.get_queryset().filter(Q(start_time__gte=start, start_time__lt=end) |
                                              Q(end_time__gte=start, end_time__lt=end))
        starts, ends, oneday = (defaultdict(list) for i in range(3))
        for contest in contests:
            start_date = timezone.localtime(contest.start_time).date()
            end_date = timezone.localtime(contest.end_time - timedelta(seconds=1)).date()
            if start_date == end_date:
                oneday[start_date].append(contest)
            else:
                starts[start_date].append(contest)
                ends[end_date].append(contest)
        return starts, ends, oneday

    def get_table(self):
        calendar = Calendar(self.firstweekday).monthdatescalendar(self.year, self.month)
        starts, ends, oneday = self.get_contest_data(make_aware(datetime.combine(calendar[0][0], time.min)),
                                                     make_aware(datetime.combine(calendar[-1][-1], time.min)))
        return [[ContestDay(
            date=date, is_pad=date.month != self.month,
            is_today=date == self.today, starts=starts[date], ends=ends[date], oneday=oneday[date],
        ) for date in week] for week in calendar]

    def get_context_data(self, **kwargs):
        context = super(ContestCalendar, self).get_context_data(**kwargs)

        try:
            month = date(self.year, self.month, 1)
        except ValueError:
            raise Http404()
        else:
            context['title'] = _('Contests in %(month)s') % {'month': date_filter(month, _('F Y'))}

        visible_contests = self.get_queryset()
        dates = visible_contests.aggregate(min=Min('start_time'), max=Max('end_time'))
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
        first_day = context['curr_month'] = date(self.year, self.month, 1)
        context['grid_view'] = self.request.GET.get('view') == 'grid'
        if context['grid_view']:
            context['calendar'] = self.get_table()
        else:
            start = make_aware(datetime.combine(first_day, time.min))
            last_day = first_day.replace(day=monthrange(self.year, self.month)[1])
            end = make_aware(datetime.combine(last_day + timedelta(days=1), time.min))
            context['agenda'] = visible_contests.filter(start_time__lt=end, end_time__gt=start) \
                .order_by('start_time', 'key').values('key', 'name', 'start_time', 'end_time')

        if month > min_month:
            context['prev_month'] = date(self.year - (self.month == 1), 12 if self.month == 1 else self.month - 1, 1)
        else:
            context['prev_month'] = None

        if month < max_month:
            context['next_month'] = date(self.year + (self.month == 12), 1 if self.month == 12 else self.month + 1, 1)
        else:
            context['next_month'] = None
        return context


def contest_calendar_response(request, contests):
    cal = ICalendar()
    cal.add('prodid', '-//DMOJ//NONSGML Contests Calendar//')
    cal.add('version', '2.0')
    now = timezone.now().astimezone(timezone.utc)
    domain = request.get_host()
    for contest in contests:
        event = Event()
        event.add('uid', f'contest-{contest.key}@{domain}')
        event.add('summary', contest.name)
        location = request.build_absolute_uri(contest.get_absolute_url())
        event.add('location', location)
        event.add('url', location)
        event.add('dtstart', contest.start_time.astimezone(timezone.utc))
        event.add('dtend', contest.end_time.astimezone(timezone.utc))
        event.add('dtstamp', now)
        cal.add_component(event)
    response = HttpResponse(cal.to_ical(), content_type='text/calendar')
    patch_cache_control(response, private=True)
    return response


class ContestICal(ContestListMixin, View):
    def get(self, request):
        return contest_calendar_response(request, self.get_queryset())


class ContestEventDownload(ContestMixin, SingleObjectMixin, View):
    def get(self, request, *args, **kwargs):
        contest = self.get_object()
        response = contest_calendar_response(request, [contest])
        response['Content-Disposition'] = f'attachment; filename="contest-{contest.key}.ics"'
        return response


class ContestStats(TitleMixin, ContestMixin, DetailView):
    template_name = 'contest/stats.html'

    def get_title(self):
        return _('%s Statistics') % self.object.name

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        if not self.object.can_see_full_submission_list(self.request.user):
            raise Http404()

        queryset = Submission.objects.filter(contest_object=self.object, date__gte=self.object.start_time)

        ac_count = Count(Case(When(result='AC', then=Value(1)), output_field=IntegerField()))
        ac_rate = CombinedExpression(ac_count / Count('problem'), '*', Value(100.0), output_field=FloatField())

        status_count_queryset = list(
            queryset.values('problem__code', 'result').annotate(count=Count('result'))
                    .values_list('problem__code', 'result', 'count'),
        )
        labels, codes = [], []
        contest_problems = self.object.contest_problems.order_by('order').values_list('problem__name', 'problem__code')
        if contest_problems:
            labels, codes = zip(*contest_problems)
        num_problems = len(labels)
        status_counts = [[] for i in range(num_problems)]
        for problem_code, result, count in status_count_queryset:
            if problem_code in codes:
                status_counts[codes.index(problem_code)].append((result, count))

        result_data = defaultdict(partial(list, [0] * num_problems))
        for i in range(num_problems):
            for category in _get_result_data(defaultdict(int, status_counts[i]))['categories']:
                result_data[category['code']][i] = category['count']

        language_id_to_name = {id: name for id, name in Language.objects.values_list('id', 'name')}

        def id_to_name(data):
            return (language_id_to_name[data[0]], data[1])

        stats = {
            'problem_status_count': get_stacked_bar_chart(
                labels, result_data, settings.DMOJ_STATS_SUBMISSION_RESULT_COLORS,
            ),
            'problem_ac_rate': get_bar_chart(
                queryset.values('contest__problem__order', 'problem__name').annotate(ac_rate=ac_rate)
                        .order_by('contest__problem__order').values_list('problem__name', 'ac_rate'),
            ),
            'language_count': get_pie_chart(
                list(map(id_to_name, queryset.values('language_id').annotate(count=Count('language_id'))
                         .filter(count__gt=0).order_by('-count').values_list('language_id', 'count'))),
            ),
            'language_ac_rate': get_bar_chart(
                list(map(id_to_name, queryset.values('language_id').annotate(ac_rate=ac_rate)
                         .filter(ac_rate__gt=0).values_list('language_id', 'ac_rate'))),
            ),
        }

        context['stats'] = mark_safe(json.dumps(stats))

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
        # When the contest format is changed, `format_data` might be invalid.
        # This will cause `display_user_problem` to error, so we display '???' instead.
        try:
            html = contest.format.display_user_problem(participation, contest_problem, first_solves, frozen)
        except (KeyError, TypeError, ValueError):
            return mark_safe('<td>???</td>')

        best_results = getattr(participation, 'best_results', {})
        res_info = best_results.get(contest_problem.id)
        res = res_info.get('result', '') if res_info else ''

        format_data = (participation.format_data or {}).get(str(contest_problem.id))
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
    contest, problems, queryset, frozen=False, result_hidden=False, can_see_submissions=False,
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

    from collections import defaultdict
    from judge.models.contest import ContestSubmission

    best_results = defaultdict(dict)
    if participations:
        submissions_qs = ContestSubmission.objects.filter(
            participation__in=participations,
        )
        if frozen:
            frozen_time = contest.frozen_time
            if frozen_time:
                submissions_qs = submissions_qs.filter(submission__date__lt=frozen_time)

        submissions_qs = submissions_qs.select_related('submission').order_by(
            'submission__date', 'id',
        ).values(
            'participation_id', 'problem_id', 'points', 'submission__result', 'submission__status',
        )

        for sub in submissions_qs:
            part_id = sub['participation_id']
            prob_id = sub['problem_id']
            points = sub['points'] if sub['points'] is not None else 0
            result = sub['submission__result'] or sub['submission__status'] or ''

            existing = best_results[part_id].get(prob_id)
            if not existing or points >= existing['points']:
                best_results[part_id][prob_id] = {
                    'points': points,
                    'result': result,
                }

        for participation in participations:
            participation.best_results = best_results.get(participation.id, {})

    first_solves, total_ac = contest.format.get_first_solves_and_total_ac(problems, participations, frozen)
    users = [
        make_contest_ranking_profile(
            contest, participation, problems, first_solves, frozen, result_hidden, can_see_submissions,
        )
        for participation in participations
    ]
    return users, total_ac


def base_contest_ranking_queryset(contest):
    return contest.users.filter(virtual__gt=ContestParticipation.SPECTATE) \
        .annotate(submission_count=Count('submission')) \
        .order_by('is_disqualified', '-score', 'cumtime', 'tiebreaker', '-submission_count')


def base_contest_frozen_ranking_queryset(contest):
    return contest.users.filter(virtual__gt=ContestParticipation.SPECTATE) \
        .annotate(submission_count=Count('submission')) \
        .order_by('is_disqualified', '-frozen_score', 'frozen_cumtime', 'frozen_tiebreaker', '-submission_count')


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
        return self.object.scoreboard_is_frozen_for(self.request.user)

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
        return get_contest_ranking_list(
            self.request, self.object,
            ranking_list=partial(base_contest_ranking_list, queryset=queryset, frozen=self.is_frozen),
        )

    def get_ranking_list(self):
        if not self.object.can_see_full_scoreboard(self.request.user):
            queryset = self.object.users.filter(
                user=self.request.profile,
                virtual__gte=ContestParticipation.LIVE,
            ).order_by('virtual')
            return get_contest_ranking_list(
                self.request, self.object,
                ranking_list=partial(base_contest_ranking_list, queryset=queryset),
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
            contest.id: contest.scoreboard_is_frozen_for(user)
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
            frozen = contest_is_frozen[participation.contest_id]
            scores[profile.id] += participation.scoreboard_value('score', frozen)
            for contest_problem in problems_by_contest[participation.contest_id]:
                format_data = participation.scoreboard_problem(contest_problem.id, frozen)
                if format_data:
                    problem_scores[profile.id][contest_problem.id] = round(format_data.get('points', 0), precision)
            cumtimes[profile.id] += participation.scoreboard_value('cumtime', frozen)
            tiebreakers[profile.id] += participation.scoreboard_value('tiebreaker', frozen)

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
        context['users'] = users
        context['show_penalty'] = show_penalty
        return context


class ContestResolverMixin(ContestMixin):
    tab = 'resolver'

    def get_title(self):
        return _('%s Resolver') % self.object.name

    def get_content_title(self):
        return self.object.name

    def get_access_denied_response(self):
        return generic_message(
            self.request,
            _('Permission denied'),
            _('You do not have permission to access the resolver for this contest.'),
            status=403,
        )

    def validate_resolver_access(self):
        is_authorized = self.can_edit or self.request.user.is_staff or self.request.user.is_superuser
        if not is_authorized:
            return self.get_access_denied_response()
        if not self.object.ended and not self.can_edit:
            return generic_message(
                self.request,
                _('Resolver unavailable'),
                _('The resolver is only available after the contest ends.'),
                status=403,
            )
        if self.object.csv_ranking:
            return generic_message(
                self.request,
                _('Resolver unavailable'),
                _('This contest uses an official CSV ranking, so a reliable resolver replay is unavailable.'),
                status=409,
            )
        if not supports_resolver(self.object):
            return generic_message(
                self.request,
                _('Resolver unavailable'),
                _('Resolver replay is currently only supported for ICPC and VNOJ contests.'),
                status=404,
            )
        return None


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
        query_string = self.request.GET.urlencode()
        resolver_data_url = reverse('contest_resolver_data', args=[self.object.key])
        if query_string:
            resolver_data_url = f'{resolver_data_url}?{query_string}'
        context['resolver_data_url'] = resolver_data_url
        context['debug_mode'] = settings.DEBUG
        return context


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

    def get_access_denied_response(self):
        return JsonResponse({
            'error': _('You do not have permission to access the resolver for this contest.'),
        }, status=403)

    def validate_resolver_access(self):
        is_authorized = self.can_edit or self.request.user.is_staff or self.request.user.is_superuser
        if not is_authorized:
            return self.get_access_denied_response()
        if not self.object.ended and not self.can_edit:
            return JsonResponse({
                'error': _('The resolver is only available after the contest ends.'),
            }, status=403)
        if self.object.csv_ranking:
            return JsonResponse({
                'error': _('This contest uses an official CSV ranking, so a reliable resolver replay is unavailable.'),
            }, status=409)
        if not supports_resolver(self.object):
            return JsonResponse({
                'error': _('Resolver replay is currently only supported for ICPC and VNOJ contests.'),
            }, status=404)
        return None

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        denial = self.validate_resolver_access()
        if denial is not None:
            return denial
        return JsonResponse(build_resolver_payload(self.object))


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

        results = list(ContestMoss.objects.filter(contest=self.object).select_related('problem'))
        moss_results = defaultdict(list)
        for result in results:
            moss_results[result.problem].append(result)

        for result_list in moss_results.values():
            result_list.sort(key=lambda x: languages.index(x.language))

        context['languages'] = languages
        context['has_results'] = bool(results)
        context['moss_results'] = [(problem, moss_results[problem]) for problem in problems]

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


class EditContest(ContestMixin, LoginRequiredMixin, TitleMixin, UpdateView):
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
            scoring_fields = (
                'format_name', 'format_config', 'frozen_last_minutes',
                'start_time', 'end_time', 'points_precision',
            )
            needs_rescore = any(field in form.changed_data for field in scoring_fields) or form_set.has_changed()
            with revisions.create_revision(atomic=True):
                form.save()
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


class ContestPrepareData(ContestDataMixin, TitleMixin, SingleObjectMixin, FormView):
    title = gettext_lazy('Download contest data')
    template_name = 'contest/prepare-data.html'
    form_class = ContestDownloadDataForm

    @cached_property
    def _now(self):
        return timezone.now()

    @cached_property
    def can_prepare_data(self):
        return (
            self.object.data_last_downloaded is None or
            self.object.data_last_downloaded + settings.DMOJ_CONTEST_DATA_DOWNLOAD_RATELIMIT < self._now or
            not os.path.exists(self.data_path)
        )

    @cached_property
    def data_cache_key(self):
        return 'celery_status_id:contest_data_download_%s' % self.object.id

    @cached_property
    def in_progress_url(self):
        status_id = cache.get(self.data_cache_key)
        status = task_status_by_id(status_id).status if status_id else None
        return (
            self.build_task_url(status_id)
            if status in ('PENDING', 'PROGRESS', 'STARTED')
            else None
        )

    def build_task_url(self, status_id):
        return task_status_url_by_id(
            status_id,
            message=_('Preparing data for %s...') % (self.object.name,),
            redirect=reverse('contest_prepare_data', args=(self.object.key,)),
        )

    def form_valid(self, form):
        self.object.data_last_downloaded = self._now
        self.object.save(update_fields=['data_last_downloaded'])
        status = prepare_contest_data.delay(self.object.id, json.dumps(form.cleaned_data))
        cache.set(self.data_cache_key, status.id)
        return HttpResponseRedirect(self.build_task_url(status.id))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['can_prepare_data'] = self.can_prepare_data
        context['can_download_data'] = os.path.exists(self.data_path)
        context['in_progress_url'] = self.in_progress_url
        context['ratelimit'] = settings.DMOJ_CONTEST_DATA_DOWNLOAD_RATELIMIT

        if not self.can_prepare_data:
            context['time_until_can_prepare'] = (
                settings.DMOJ_CONTEST_DATA_DOWNLOAD_RATELIMIT - (self._now - self.object.data_last_downloaded)
            )
        return context

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        if not self.can_prepare_data or self.in_progress_url is not None:
            raise PermissionDenied('You are not allowed to prepare new data.')
        return super().post(request, *args, **kwargs)


class ContestDownloadData(ContestDataMixin, SingleObjectMixin, View):
    def get(self, request, *args, **kwargs):
        self.object = self.get_object()

        if not os.path.exists(self.data_path):
            raise Http404()

        internal = getattr(settings, 'DMOJ_CONTEST_DATA_INTERNAL', None)
        url_path = internal and internal.rstrip('/') + '/' + os.path.basename(self.data_path)
        return export_response(request, url_path, self.data_path, f'{self.object.key}-data.zip')
