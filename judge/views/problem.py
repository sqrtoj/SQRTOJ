import json
import logging
import os
import re
import tempfile
import time
from datetime import timedelta
from hashlib import sha256
from operator import itemgetter
from random import randrange

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.auth.views import redirect_to_login
from django.core.cache import cache
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.db import transaction
from django.db.models import BooleanField, Case, IntegerField, OuterRef, Prefetch, Q, Subquery, Value, When
from django.db.utils import ProgrammingError
from django.http import Http404, HttpResponse, HttpResponseRedirect, JsonResponse, QueryDict
from django.shortcuts import get_object_or_404, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, FormView, ListView, UpdateView, View
from django.views.generic.base import TemplateResponseMixin
from django.views.generic.detail import SingleObjectMixin
from lxml.etree import XMLSyntaxError
from reversion import revisions

from judge.comments import CommentedDetailView
from judge.forms import LanguageLimitFormSet, ProblemCloneForm, ProblemEditForm, ProblemImportPolygonForm, \
    ProblemImportPolygonStatementFormSet, ProblemSubmitForm, ProposeProblemSolutionFormSet
from judge.models import ContestParticipation, ContestSubmission, Judge, Language, \
    LanguageLimit, Problem, ProblemBookmark, ProblemClarification, ProblemGroup, ProblemTranslation, ProblemType, \
    RuntimeVersion, Solution, Submission, SubmissionSource
from judge.tasks import on_new_problem, rescore_problem
from judge.template_context import misc_config
from judge.utils.codeforces_polygon import ImportPolygonError, PolygonImporter
from judge.utils.opengraph import generate_opengraph
from judge.utils.pdfoid import PDF_RENDERING_ENABLED, render_statement_pdf
from judge.utils.practice import PracticeHistory, attempt_summary, practice_attempts
from judge.utils.problem_navigation import ProblemNavigation, ProblemPaginator, problem_row_code
from judge.utils.problems import hot_problems, statement_context, user_attempted_ids, user_completed_ids
from judge.utils.strings import safe_float_or_none, safe_int_or_none
from judge.utils.tickets import own_ticket_filter
from judge.utils.views import DraftUpdateView, QueryStringSortMixin, SingleObjectFormView, TitleMixin, \
    add_file_response, generic_message
from judge.views.widgets import pdf_statement_uploader, submission_uploader
from judge.widgets import MartorWidget

recjk = re.compile(r'[\u2E80-\u2E99\u2E9B-\u2EF3\u2F00-\u2FD5\u3005\u3007\u3021-\u3029\u3038-\u303A\u303B\u3400-\u4DB5'
                   r'\u4E00-\u9FC3\uF900-\uFA2D\uFA30-\uFA6A\uFA70-\uFAD9\U00020000-\U0002A6D6\U0002F800-\U0002FA1D]')


def get_contest_problem(problem, profile):
    try:
        return problem.contests.get(contest_id=profile.current_contest.contest_id)
    except ObjectDoesNotExist:
        return None


def get_contest_submission_count(problem, profile, virtual):
    return profile.current_contest.submissions.exclude(submission__status__in=['IE']) \
                  .filter(problem__problem=problem, participation__virtual=virtual).count()


def catalogue_mode(request):
    return not request.in_contest and not request.official_contest_mode and not hasattr(request, 'organization')


def personal_practice(request):
    return request.user.is_authenticated and catalogue_mode(request)


@require_POST
def problem_bookmark(request):
    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    if not request.user.is_authenticated:
        if ajax:
            return JsonResponse({'saved': None}, status=401)
        return redirect_to_login(reverse('problem_list'))
    if not personal_practice(request) or request.POST.get('owner') != str(request.profile.pk):
        raise PermissionDenied()

    save = 'save' in request.POST
    if len(request.POST.getlist('save')) + len(request.POST.getlist('remove')) != 1:
        return HttpResponse(status=400)
    code = request.POST['save' if save else 'remove']
    problem = get_object_or_404(Problem.get_public_problems().only('code'), code=code)
    if save:
        ProblemBookmark.objects.get_or_create(profile=request.profile, problem=problem)
    else:
        ProblemBookmark.objects.filter(profile=request.profile, problem=problem).delete()
    if ajax:
        return JsonResponse({'saved': save, 'code': problem.code})

    anchor = '#bookmark-' + problem.code
    if request.POST.get('origin') == 'statement':
        return HttpResponseRedirect(problem.get_absolute_url() + statement_query(request) + anchor)
    query = request.GET
    if not save and query.get('saved') == '1':
        anchor = '#filter-form'
    suffix = '?' + query.urlencode() if query else ''
    return HttpResponseRedirect(reverse('problem_list') + suffix + anchor)


class ProblemMixin(object):
    model = Problem
    slug_url_kwarg = 'problem'
    slug_field = 'code'

    def get_object(self, queryset=None):
        problem = super(ProblemMixin, self).get_object(queryset)
        if not problem.is_accessible_by(self.request.user):
            raise Http404()
        return problem

    @cached_property
    def statement_translation(self):
        try:
            return self.object.translations.get(language=self.request.LANGUAGE_CODE)
        except ProblemTranslation.DoesNotExist:
            return None

    def get_statement_context(self):
        return statement_context(self.object, self.statement_translation, self.request.LANGUAGE_CODE)

    def no_such_problem(self):
        code = self.kwargs.get(self.slug_url_kwarg, None)
        recovery = None
        catalogue = statement_catalogue(self.request)
        if catalogue and code:
            navigation = catalogue.navigation
            recovery = (navigation.list_url(catalogue.position, code), navigation.label)
        return generic_message(self.request, _('No such problem'),
                               _('Could not find a problem with the code "%s".') % code,
                               status=404, recovery_link=recovery)

    def get(self, request, *args, **kwargs):
        try:
            return super(ProblemMixin, self).get(request, *args, **kwargs)
        except Http404:
            return self.no_such_problem()


class SolvedProblemMixin(object):
    def get_completed_problems(self):
        return user_completed_ids(self.profile) if self.profile is not None else ()

    def get_attempted_problems(self):
        return user_attempted_ids(self.profile) if self.profile is not None else ()

    @cached_property
    def in_contest(self):
        return self.contest is not None

    @cached_property
    def contest(self):
        if getattr(self.request, 'participation', None):
            return self.request.participation.contest
        if self.profile is not None and self.profile.current_contest is not None:
            return self.profile.current_contest.contest
        return None

    @cached_property
    def profile(self):
        if not self.request.user.is_authenticated:
            return None
        return self.request.profile


class ProblemSolution(SolvedProblemMixin, ProblemMixin, TitleMixin, CommentedDetailView):
    context_object_name = 'problem'
    template_name = 'problem/editorial.html'

    def get_title(self):
        return _('Editorial for {0}').format(self.object.name)

    def get_content_title(self):
        return mark_safe(escape(_('Editorial for {0}')).format(
            format_html('<a href="{1}">{0}</a>', self.object.name, reverse('problem_detail', args=[self.object.code])),
        ))

    def get_context_data(self, **kwargs):
        context = super(ProblemSolution, self).get_context_data(**kwargs)

        solution = get_object_or_404(Solution, problem=self.object)

        if not solution.is_accessible_by(self.request.user) or self.request.in_contest:
            raise Http404()
        context['solution'] = solution
        context['has_solved_problem'] = self.object.id in self.get_completed_problems()
        context['has_submissions'] = self.object.id in self.get_attempted_problems()
        return context

    def get_comment_page(self):
        return 's:' + self.object.code

    def no_such_problem(self):
        code = self.kwargs.get(self.slug_url_kwarg, None)
        return generic_message(self.request, _('No such editorial'),
                               _('Could not find an editorial with the code "%s".') % code, status=404)


class ProblemRaw(ProblemMixin, TitleMixin, TemplateResponseMixin, SingleObjectMixin, View):
    context_object_name = 'problem'
    template_name = 'problem/raw.html'

    def get_title(self):
        return self.object.name

    def get_context_data(self, **kwargs):
        context = super(ProblemRaw, self).get_context_data(**kwargs)

        context.update(self.get_statement_context())
        context['base_url'] = self.request.build_absolute_uri()
        return context

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        return self.render_to_response(self.get_context_data(object=self.object))


class ProblemDetail(ProblemMixin, SolvedProblemMixin, CommentedDetailView):
    context_object_name = 'problem'
    template_name = 'problem/problem.html'

    def get_queryset(self):
        return Problem.objects.select_related('group').prefetch_related(
            'organizations',
            'authors__user', 'authors__display_badge',
            'curators__user', 'curators__display_badge',
            'testers__user', 'testers__display_badge',
            'types',
        )

    def get_object(self, queryset=None):
        problem = super(ProblemDetail, self).get_object(queryset)

        user = self.request.user
        authed = user.is_authenticated
        self.contest_problem = (None if not authed or user.profile.current_contest is None else
                                get_contest_problem(problem, user.profile))

        return problem

    def is_comment_locked(self):
        if self.contest_problem and self.contest_problem.contest.use_clarifications:
            return True

        return super(ProblemDetail, self).is_comment_locked()

    def get_comment_page(self):
        return 'p:%s' % self.object.code

    def get_context_data(self, **kwargs):
        context = super(ProblemDetail, self).get_context_data(**kwargs)
        user = self.request.user
        contest_problem = self.contest_problem
        practice = personal_practice(self.request) and self.object.is_public and not self.object.is_organization_private
        context['practice'] = practice
        if practice:
            context['bookmarked'] = ProblemBookmark.objects.filter(profile=self.profile, problem=self.object).exists()
            banned = not user.is_superuser and self.object.banned_users.filter(pk=self.profile.pk).exists()
            context['submission_banned'] = banned
            context['attempt'] = attempt_summary(self.profile, self.object, can_resume=not banned)
        if not contest_problem:
            context['navigation'] = problem_navigation(self.request, self.object)
        context['contest_problem'] = contest_problem
        if contest_problem:
            clarifications = list(
                ProblemClarification.for_language(self.request.LANGUAGE_CODE)
                .filter(problem=self.object).order_by('-date', '-pk'),
            )
            context['has_clarifications'] = bool(clarifications)
            context['clarifications'] = clarifications
            context['submission_limit'] = contest_problem.max_submissions
            if contest_problem.max_submissions:
                context['submissions_left'] = max(contest_problem.max_submissions -
                                                  get_contest_submission_count(self.object, user.profile,
                                                                               user.profile.current_contest.virtual), 0)

        context['available_judges'] = Judge.objects.filter(online=True, problems=self.object)
        context['show_languages'] = self.object.allowed_languages.count() != Language.objects.count()
        context['has_pdf_render'] = PDF_RENDERING_ENABLED
        if practice:
            attempt = context['attempt']
            context['completed_problem_ids'] = {self.object.pk} if attempt and attempt['solved'] else set()
            context['attempted_problems'] = {self.object.pk} if attempt else set()
        else:
            context['completed_problem_ids'] = self.get_completed_problems()
            context['attempted_problems'] = self.get_attempted_problems()
        context['has_submissions'] = self.object.pk in context['attempted_problems']
        can_edit = self.object.is_editable_by(user)
        context['can_edit_problem'] = can_edit
        if user.is_authenticated:
            tickets = self.object.tickets
            if not can_edit:
                tickets = tickets.filter(own_ticket_filter(user.profile.id))
            context['has_tickets'] = tickets.exists()
            context['num_open_tickets'] = tickets.filter(is_open=True).values('id').distinct().count()

        try:
            context['editorial'] = Solution.objects.get(problem=self.object)
        except ObjectDoesNotExist:
            pass
        context.update(self.get_statement_context())
        context['title'] = context['problem_name']

        if not self.object.og_image or not self.object.summary:
            metadata = generate_opengraph('generated-meta-problem:%s:%d' % (context['language'], self.object.id),
                                          context['description'], 'problem')
        context['meta_description'] = self.object.summary or metadata[0]
        context['og_image'] = self.object.og_image or metadata[1]
        context['settings'] = settings
        return context


class LatexError(Exception):
    pass


class ProblemPdfView(ProblemMixin, SingleObjectMixin, View):
    logger = logging.getLogger('judge.problem.pdf')
    languages = set(map(itemgetter(0), settings.LANGUAGES))

    def get(self, request, *args, **kwargs):
        if not PDF_RENDERING_ENABLED:
            raise Http404()

        language = kwargs.get('language', self.request.LANGUAGE_CODE)
        if language not in self.languages:
            raise Http404()

        problem = self.get_object()
        # A problem may have switched to an uploaded PDF since its last cached rendering.
        context = None
        if problem.pdf_url:
            translated = problem.translations.filter(language=language).first()
            context = statement_context(problem, translated, language)
            if not context['description'].strip():
                context.update(problem=problem, base_url=request.build_absolute_uri())
                return render(request, 'problem/raw.html', context)
        try:
            return self.pdf_response(request, problem, language)
        except RuntimeError:
            if context is None:
                translated = problem.translations.filter(language=language).first()
                context = statement_context(problem, translated, language)
            context.update(problem=problem, base_url=request.build_absolute_uri(), pdf_failed=True)
            response = render(request, 'problem/raw.html', context)
            response['Cache-Control'] = 'no-store'
            return response

    def pdf_response(self, request, problem, language):
        pdf_basename = '%s.%s.pdf' % (problem.code, language)

        def render_problem_pdf():
            self.logger.info('Rendering PDF in %s: %s', language, problem.code)

            return render_statement_pdf(problem, language, request.build_absolute_uri())

        response = HttpResponse()
        response['Content-Type'] = 'application/pdf'
        response['Content-Disposition'] = f'inline; filename={pdf_basename}'

        if settings.DMOJ_PDF_PROBLEM_CACHE:
            pdf_filename = os.path.join(settings.DMOJ_PDF_PROBLEM_CACHE, pdf_basename)
            if not os.path.exists(pdf_filename):
                pdf_content = render_problem_pdf()
                os.makedirs(settings.DMOJ_PDF_PROBLEM_CACHE, exist_ok=True)
                tmp_path = None
                try:
                    with tempfile.NamedTemporaryFile(
                        dir=settings.DMOJ_PDF_PROBLEM_CACHE, prefix='.tmp_', suffix='.pdf', delete=False,
                    ) as f:
                        tmp_path = f.name
                        f.write(pdf_content)
                    os.replace(tmp_path, pdf_filename)
                except Exception:
                    if tmp_path and os.path.exists(tmp_path):
                        os.unlink(tmp_path)
                    raise

            if settings.DMOJ_PDF_PROBLEM_INTERNAL:
                url_path = f'{settings.DMOJ_PDF_PROBLEM_INTERNAL}/{pdf_basename}'
            else:
                url_path = None

            add_file_response(request, response, url_path, pdf_filename)
        else:
            response.content = render_problem_pdf()

        return response


class ProblemCatalogue(QueryStringSortMixin, SolvedProblemMixin):
    """The same visibility, preferences and ordering for lists and contextual problem links."""

    paginate_by = 50
    sql_sort = frozenset(('points', 'ac_rate', 'user_count', 'code', 'date'))
    manual_sort = frozenset(('name', 'group', 'solved', 'type', 'editorial', 'last_attempt'))
    all_sorts = sql_sort | manual_sort
    default_desc = frozenset(('points', 'ac_rate', 'user_count', 'last_attempt'))
    default_sort = '-date'
    preferences = ('hide_solved', 'show_types', 'has_public_editorial', 'full_text')

    def get_default_sort_order(self, request):
        return '-last_attempt' if self.practice and self.progress == 'attempted' else self.default_sort

    def get_history(self, page_ids=None):
        # Only progress filters and sorts need history beyond the visible page.
        if self._history is None:
            if self.saved and page_ids is None:
                page_ids = ProblemBookmark.objects.filter(profile=self.profile).values('problem_id')
            self._history = PracticeHistory(practice_attempts(self.profile, page_ids))
        return self._history

    def progress_ids(self):
        if not self.practice:
            return self.get_completed_problems(), self.get_attempted_problems()
        history = self.get_history()
        return history.solved, history.reports.keys()

    def get_paginator(self, queryset, per_page, orphans=0,
                      allow_empty_first_page=True, **kwargs):
        sort_key = self.order.lstrip('-')
        count = None if sort_key == 'last_attempt' else queryset.values('pk').count()
        queryset = queryset.add_i18n_name(self.request.LANGUAGE_CODE)
        recent = None
        if sort_key in self.sql_sort:
            queryset = queryset.order_by(self.order, 'id')
        elif sort_key == 'last_attempt':
            history = self.get_history().reports
            recent = history if self.order.startswith('-') else reversed(history)
        elif sort_key == 'name':
            prefix = '-' if self.order.startswith('-') else ''
            queryset = queryset.order_by(prefix + 'i18n_name', self.order, 'id')
        elif sort_key == 'group':
            queryset = queryset.order_by(self.order + '__name', 'name', 'id')
        elif sort_key == 'editorial':
            queryset = queryset.order_by(self.order.replace('editorial', 'has_public_editorial'), 'id')
        elif sort_key == 'solved':
            if self.request.user.is_authenticated:
                solved, attempted = self.progress_ids()

                queryset = queryset.annotate(
                    solved_order=Case(
                        When(id__in=solved, then=Value(1)),
                        When(id__in=attempted, then=Value(0)),
                        default=Value(-1),
                        output_field=IntegerField(),
                    ),
                ).order_by(('-' if self.order.startswith('-') else '') + 'solved_order', 'id')
        elif sort_key == 'type':
            if self.show_types:
                first_type_name = (
                    Problem.types.through.objects.filter(problem=OuterRef('pk'))
                    .order_by('problemtype__full_name')
                    .values('problemtype__full_name')[:1]
                )
                queryset = queryset.annotate(
                    first_type=Subquery(first_type_name),
                ).order_by(('-' if self.order.startswith('-') else '') + 'first_type', 'id')
        return ProblemPaginator(
            queryset, per_page, body=6, padding=2, orphans=orphans, count=count,
            saved=self.saved, recent=recent, focus=self.focus, allow_empty_first_page=allow_empty_first_page, **kwargs,
        )

    @staticmethod
    def apply_full_text(queryset, query):
        if recjk.search(query):
            # MariaDB can't tokenize CJK properly, fallback to LIKE '%term%' for each term.
            for term in query.split():
                queryset = queryset.filter(Q(code__icontains=term) | Q(name__icontains=term) |
                                           Q(description__icontains=term))
            return queryset
        return queryset.search(query, queryset.BOOLEAN).extra(order_by=['-relevance'])

    def get_filter(self):
        if self.in_contest:
            return Q(contests__contest=self.contest)
        _filter = Q(is_public=True) & Q(is_organization_private=False)
        if self.saved:
            bookmarks = ProblemBookmark.objects.filter(profile=self.profile).values('problem_id')
            return _filter & Q(pk__in=bookmarks)
        if self.profile is not None:
            _filter = Problem.q_add_author_curator_tester(_filter, self.profile)
        return _filter

    def get_normal_queryset(self):
        _filter = self.get_filter()
        queryset = Problem.objects.filter(_filter).select_related('group').defer('description', 'summary')

        if self.progress or self.hide_solved:
            solved, attempted = self.progress_ids()
            if self.progress == 'solved':
                queryset = queryset.filter(pk__in=solved)
            else:
                queryset = queryset.exclude(pk__in=solved)
                if self.progress == 'attempted':
                    queryset = queryset.filter(pk__in=attempted)
        if self.show_types:
            queryset = queryset.prefetch_related('types')
        queryset = queryset.annotate(has_public_editorial=Case(
            When(solution__is_public=True, solution__publish_on__lte=timezone.now(), then=True),
            default=False,
            output_field=BooleanField(),
        ))
        if self.has_public_editorial:
            queryset = queryset.filter(has_public_editorial=True)
        if self.category is not None:
            queryset = queryset.filter(group__id=self.category)
        if self.selected_types:
            queryset = queryset.filter(types__in=self.selected_types)
        if self.search_query:
            query = self.search_query
            if self.full_text:
                queryset = self.apply_full_text(queryset, query)
            else:
                queryset = queryset.filter(
                    Q(code__icontains=query) | Q(name__icontains=query) | Q(source__icontains=query) |
                    Q(translations__name__icontains=query, translations__language=self.request.LANGUAGE_CODE))
        if self.point_start is not None:
            queryset = queryset.filter(points__gte=self.point_start)
        if self.point_end is not None:
            queryset = queryset.filter(points__lte=self.point_end)
        return queryset.distinct()

    def get_queryset(self):
        return self.get_normal_queryset()

    def GET_with_session(self, request, key):
        if not set(request.GET) - {'order', 'page'}:
            return request.session.get(key, False)
        return request.GET.get(key, None) == '1'

    def setup_problem_list(self, request):
        self.request = request
        self._history = None
        self.catalogue = catalogue_mode(request) and not self.in_contest and request.resolver_match.url_name in (
            'problem_list', 'problem_random', 'problem_detail', 'problem_submit', 'problem_bookmark',
        )
        self.practice = self.catalogue and request.user.is_authenticated
        focus = request.GET.getlist('at')
        self.focus = problem_row_code(focus[0]) if self.catalogue and len(focus) == 1 else None
        self.saved = self.practice and request.GET.get('saved') == '1'
        progress = request.GET.get('progress')
        self.progress = progress if (self.profile and not self.in_contest and
                                     progress in ('solved', 'attempted')) else None
        self.hide_solved = (self.profile is not None and not self.progress and
                            self.GET_with_session(request, 'hide_solved'))
        self.show_types = self.GET_with_session(request, 'show_types')
        self.full_text = settings.ENABLE_FTS and self.GET_with_session(request, 'full_text')
        self.has_public_editorial = not self.in_contest and self.GET_with_session(request, 'has_public_editorial')

        self.search_query = ' '.join(request.GET.getlist('search')).strip() or None

        self.all_sorts = set(self.all_sorts)
        if not self.practice:
            self.all_sorts.discard('last_attempt')
        if not request.user.is_authenticated:
            self.all_sorts.discard('solved')
        if self.in_contest:
            self.all_sorts.discard('editorial')
        if not self.show_types:
            self.all_sorts.discard('type')

        self.category = safe_int_or_none(request.GET.get('category'))
        type_ids = map(safe_int_or_none, request.GET.getlist('type'))
        self.selected_types = list(dict.fromkeys(key for key in type_ids if key is not None))

        self.point_start = safe_float_or_none(request.GET.get('point_start'))
        self.point_end = safe_float_or_none(request.GET.get('point_end'))
        self.invalid_range = (self.point_start is not None and self.point_end is not None and
                              self.point_start > self.point_end)

    def invalid_full_text_query(self, error):
        return settings.ENABLE_FTS and self.full_text and self.search_query and error.args[0] == 1064

    @cached_property
    def navigation(self):
        # Make inherited preferences explicit, so a search in a second tab cannot replace them.
        query = QueryDict(mutable=True)
        if self.saved:
            query['saved'] = '1'
        if self.search_query:
            query['search'] = self.search_query
        if self.progress:
            query['progress'] = self.progress
        for key in self.preferences:
            if getattr(self, key):
                query[key] = '1'
        if self.category is not None:
            query['category'] = str(self.category)
        if self.selected_types:
            query.setlist('type', list(map(str, self.selected_types)))
        for key in ('point_start', 'point_end'):
            value = getattr(self, key)
            if value is not None:
                query[key] = str(value).removesuffix('.0')
        if self.order != self.get_default_sort_order(self.request) or self.request.GET.get('order') == self.order:
            query['order'] = self.order
        return ProblemNavigation(query, self.paginate_by)


def statement_catalogue(request):
    positions = request.GET.getlist('list')
    if len(positions) != 1 or not re.fullmatch('[1-9][0-9]{0,8}', positions[0]) or not catalogue_mode(request):
        return None
    if not request.user.is_authenticated and (
        request.GET.get('saved') == '1' or request.GET.get('hide_solved') == '1' or request.GET.get('progress') or
        request.GET.get('order', '').removeprefix('-') in ('solved', 'last_attempt')
    ):
        return None
    catalogue = ProblemCatalogue()
    catalogue.setup_problem_list(request)
    if not catalogue.catalogue:
        return None
    catalogue.order = catalogue.get_sort_order(request)
    catalogue.position = int(positions[0])
    return catalogue


def statement_query(request):
    catalogue = statement_catalogue(request)
    if catalogue:
        return catalogue.navigation.statement_query(catalogue.position)
    return ''


def problem_navigation(request, problem):
    catalogue = statement_catalogue(request)
    if not catalogue:
        return None
    try:
        paginator = catalogue.get_paginator(catalogue.get_queryset(), catalogue.paginate_by)
        return catalogue.navigation.for_problem(paginator, problem.code, catalogue.position)
    except ProgrammingError as error:
        if not catalogue.invalid_full_text_query(error):
            raise
        return None


class ProblemList(ProblemCatalogue, TitleMixin, ListView):
    model = Problem
    title = gettext_lazy('Problem list')
    context_object_name = 'problems'
    template_name = 'problem/list.html'
    transient_params = ('at',)

    def get_title(self):
        return _('Saved problems') if self.saved else super().get_title()

    def get_hot_problems(self):
        return hot_problems(timedelta(days=1), settings.DMOJ_PROBLEM_HOT_PROBLEM_COUNT)

    def saved_filter_url(self):
        query = self.navigation.page_query(1, saved=not self.saved)
        return self.request.path + '?' + query.urlencode()

    def practice_context(self, problems):
        page_ids = {problem.pk for problem in problems}
        saved_ids = page_ids if self.saved else set(
            ProblemBookmark.objects.filter(profile=self.profile, problem_id__in=page_ids)
            .values_list('problem_id', flat=True),
        )
        return {
            'saved_filter_url': self.saved_filter_url(),
            'empty_saved_list': self.saved and not page_ids and not Problem.objects.filter(self.get_filter()).exists(),
            'bookmark_ids': saved_ids,
            **self.get_history(page_ids).page_context(problems),
        }

    def get_context_data(self, **kwargs):
        context = super(ProblemList, self).get_context_data(**kwargs)
        context['hide_solved'] = int(self.hide_solved)
        context['progress'] = self.progress
        context['show_types'] = int(self.show_types)
        context['has_public_editorial'] = int(self.has_public_editorial)
        context['full_text'] = int(self.full_text)
        context['category'] = self.category
        context['categories'] = categories = list(ProblemGroup.objects.all())
        if self.category is not None and not any(group.pk == self.category for group in categories):
            categories.append({'id': self.category, 'full_name': _('Unavailable category')})
        context['selected_types'] = self.selected_types
        context['problem_types'] = problem_types = list(ProblemType.objects.all())
        known_types = {item.pk for item in problem_types}
        for type_id in self.selected_types:
            if type_id not in known_types:
                problem_types.append({'id': type_id, 'full_name': _('Unavailable type #%s') % type_id})
        context['has_fts'] = settings.ENABLE_FTS
        context['search_query'] = self.search_query
        context['practice'] = self.practice
        context['saved'] = self.saved
        page_query = None
        if self.catalogue:
            page = context['page_obj']
            page_query = self.navigation.page_query(page.number)
            context['navigation'] = self.navigation
            context['first_position'] = page.start_index()
            context['bookmark_query'] = '?' + page_query.urlencode()
        if self.practice:
            context.update(self.practice_context(context['problems']))
        else:
            context['completed_problem_ids'] = self.get_completed_problems()
            context['attempted_problems'] = self.get_attempted_problems()
        context['hot_problems'] = None if self.saved else self.get_hot_problems()
        context['point_start'] = self.point_start
        context['point_end'] = self.point_end
        context['invalid_range'] = self.invalid_range
        context['order'] = self.order
        context['default_order'] = self.get_default_sort_order(self.request)
        context['explicit_order'] = self.order if self.order == self.request.GET.get('order') else ''
        filters = (self.category is not None, self.full_text, self.hide_solved or self.progress,
                   self.has_public_editorial, self.show_types, self.order != context['default_order'],
                   self.point_start is not None or self.point_end is not None)
        context['filter_count'] = sum(map(bool, filters)) + len(self.selected_types)
        context['filter_active'] = bool(context['filter_count'])
        context.update(self.get_sort_context(query=page_query))
        context.update(self.get_sort_paginate_context(query=page_query))
        return context

    def get(self, request, *args, **kwargs):
        self.setup_problem_list(request)
        if not request.user.is_authenticated and request.GET.get('saved') == '1':
            return redirect_to_login(request.get_full_path())

        try:
            return super(ProblemList, self).get(request, *args, **kwargs)
        except ProgrammingError as error:
            if not self.invalid_full_text_query(error):
                raise
            # Invalid searches have no pages or row to recover. Show the editable filters even for old links.
            self.kwargs[self.page_kwarg] = 1
            self.focus = None
            self.object_list = Problem.objects.none()
            return self.render_to_response(self.get_context_data(search_error=True), status=400)

    @staticmethod
    def remove_filter(query, choice):
        if choice.startswith('type:'):
            value = choice.partition(':')[2]
            remaining = [item for item in query.pop('type', []) if item != value]
            if remaining:
                query.setlist('type', remaining)
        elif choice == 'points':
            query.pop('point_start', None)
            query.pop('point_end', None)
        elif choice == 'progress':
            query.pop('progress', None)
            query.pop('hide_solved', None)
        elif choice in ('category', 'full_text', 'show_types', 'has_public_editorial', 'order', 'search', 'saved'):
            query.pop(choice, None)
            if choice == 'show_types' and query.get('order', '').lstrip('-') == 'type':
                query.pop('order')

    def post(self, request, *args, **kwargs):
        # Older clients send their filters in the query string with an empty POST.
        query = request.GET
        path = request.path
        if 'filter_form' in request.POST:
            query = QueryDict(mutable=True)
            if (request.POST.get('saved') == '1' and personal_practice(request) and
                    request.resolver_match.url_name == 'problem_list'):
                query['saved'] = '1'
            if 'clear' not in request.POST:
                for key in self.preferences + ('search', 'category', 'type', 'point_start', 'point_end', 'order'):
                    values = [value for value in request.POST.getlist(key) if value]
                    if values:
                        query.setlist(key, values)
                progress = request.POST.get('progress', request.POST.get('current_progress'))
                if progress == 'unsolved':
                    query['hide_solved'] = '1'
                elif progress in ('solved', 'attempted'):
                    query['progress'] = progress
                if 'remove' in request.POST:
                    self.remove_filter(query, request.POST['remove'])
                if 'random' in request.POST and request.resolver_match.url_name == 'problem_list':
                    path = reverse('problem_random')
        if query.get('saved') != '1':
            for key in self.preferences:
                if query.get(key) == '1':
                    request.session[key] = True
                else:
                    request.session.pop(key, None)
        return HttpResponseRedirect('%s?%s' % (path, query.urlencode()) if query else path)


class SuggestList(ProblemList):
    title = gettext_lazy('Suggested problem list')
    template_name = 'problem/suggest-list.html'
    permission_required = 'superuser'

    def get_filter(self):
        return Q(is_public=False) & ~Q(suggester=None)

    def get(self, request, *args, **kwargs):
        if not request.user.has_perm('judge.suggest_new_problem'):
            raise Http404
        return super(SuggestList, self).get(request, *args, **kwargs)


class LanguageTemplateAjax(View):
    def get(self, request, *args, **kwargs):
        try:
            language = get_object_or_404(Language, id=int(request.GET.get('id', 0)))
        except ValueError:
            raise Http404()
        return HttpResponse(language.template, content_type='text/plain')


class RandomProblem(ProblemList):
    def get(self, request, *args, **kwargs):
        if not request.user.is_authenticated and request.GET.get('saved') == '1':
            return redirect_to_login(request.get_full_path())
        self.setup_problem_list(request)
        if self.in_contest:
            return self.get_random_contest_problem()

        try:
            self.order = self.get_sort_order(request)
            paginator = self.get_paginator(self.get_normal_queryset(), self.paginate_by)
            if paginator.count:
                index = randrange(paginator.count)
                codes = paginator.codes(index, index + 1)
                if codes and codes[0]:
                    url = reverse('problem_detail', args=[codes[0]])
                    if self.catalogue:
                        url += self.navigation.statement_query(index + 1)
                    return HttpResponseRedirect(url)
        except ProgrammingError as error:
            if not self.invalid_full_text_query(error):
                raise
        # A failed draw has no page or previous row. Return only to the effective search.
        query = self.navigation.page_query(1) if self.catalogue else request.GET
        return HttpResponseRedirect(reverse('problem_list') + ('?' + query.urlencode() if query else ''))

    def get_random_contest_problem(self):
        problem_codes = list(self.contest.contest_problems.values_list('problem__code', flat=True))
        if not problem_codes:
            return HttpResponseRedirect(self.contest.get_absolute_url())
        code = problem_codes[randrange(len(problem_codes))]
        return HttpResponseRedirect(reverse('problem_detail', args=(code,)))


user_logger = logging.getLogger('judge.user')
user_submit_ip_logger = logging.getLogger('judge.user_submit_ip_logger')


class ProblemSubmit(LoginRequiredMixin, ProblemMixin, TitleMixin, SingleObjectFormView):
    template_name = 'problem/submit.html'
    form_class = ProblemSubmitForm

    @property
    def is_overlay(self):
        return (self.request.GET.get('overlay') == '1' and
                self.request.headers.get('X-Requested-With') == 'XMLHttpRequest')

    def get_template_names(self):
        if self.is_overlay:
            return ['problem/solution-form.html']
        return super().get_template_names()

    @cached_property
    def contest_problem(self):
        if self.request.profile.current_contest is None:
            return None
        return get_contest_problem(self.object, self.request.profile)

    @cached_property
    def remaining_submission_count(self):
        max_subs = self.contest_problem and self.contest_problem.max_submissions
        if max_subs is None:
            return None
        # When an IE submission is rejudged into a non-IE status, it will count towards the
        # submission limit. We max with 0 to ensure that `remaining_submission_count` returns
        # a non-negative integer, which is required for future checks in this view.
        return max(
            0,
            max_subs - get_contest_submission_count(
                self.object, self.request.profile, self.request.profile.current_contest.virtual,
            ),
        )

    @cached_property
    def default_language(self):
        # If the old submission exists, use its language, otherwise use the user's default language.
        if self.old_submission is not None:
            return self.old_submission.language
        return self.request.profile.language

    def get_content_title(self):
        return mark_safe(
            escape(_('Submit to %s')) % format_html(
                '<a href="{0}">{1}</a>',
                reverse('problem_detail', args=[self.object.code]),
                (self.statement_translation or self.object).name,
            ),
        )

    def get_title(self):
        return _('Submit to %s') % (self.statement_translation or self.object).name

    def get_initial(self):
        initial = {'language': self.default_language}
        if self.old_submission is not None:
            initial['source'] = self.old_submission.source.source
        return initial

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['instance'] = Submission(user=self.request.profile, problem=self.object)

        if self.object.is_editable_by(self.request.user):
            kwargs['judge_choices'] = tuple(
                Judge.objects.filter(online=True, problems=self.object).values_list('name', 'name'),
            )
        else:
            kwargs['judge_choices'] = ()

        return kwargs

    def get_form(self, form_class=None):
        form = super().get_form(form_class)

        form.fields['language'].queryset = (
            self.object.usable_languages.order_by('name', 'key')
            .prefetch_related(Prefetch('runtimeversion_set', RuntimeVersion.objects.order_by('priority')))
        )

        form_data = getattr(form, 'cleaned_data', form.initial)
        if 'language' in form_data:
            form.fields['source'].widget.mode = form_data['language'].ace
        form.fields['source'].widget.theme = self.request.profile.resolved_ace_theme

        return form

    def get_success_url(self):
        return reverse('submission_status', args=(self.new_submission.id,))

    def submission_limit_error(self, form, message, status=200):
        form.add_error(None, message)
        return self.render_to_response(self.get_context_data(form=form), status=status)

    def form_valid(self, form):
        if (
            not self.request.user.has_perm('judge.spam_submission') and
            Submission.objects.filter(user=self.request.profile, rejudged_date__isnull=True)
                              .exclude(status__in=['D', 'IE', 'CE', 'AB']).count() >= settings.DMOJ_SUBMISSION_LIMIT
        ):
            return self.submission_limit_error(form, _('You submitted too many submissions.'), status=429)
        if not self.object.allowed_languages.filter(id=form.cleaned_data['language'].id).exists():
            raise PermissionDenied()
        if not self.request.user.is_superuser and self.object.banned_users.filter(id=self.request.profile.id).exists():
            return generic_message(self.request, _('Banned from submitting'),
                                   _('You have been declared persona non grata for this problem. '
                                     'You are permanently barred from submitting to this problem.'))
        # Must check for zero and not None. None means infinite submissions remaining.
        if self.remaining_submission_count == 0:
            return self.submission_limit_error(form, _('You have exceeded the submission limit for this problem.'))

        if settings.VNOJ_ENABLE_ORGANIZATION_CREDIT_LIMITATION:
            # check if the problem belongs to any organization
            organizations = []
            if self.object.is_organization_private:
                organizations = self.object.organizations.all()

            if len(organizations) == 0:
                # check if the contest belongs to any organization
                if self.contest_problem is not None:
                    contest_object = self.request.profile.current_contest.contest

                    if contest_object.is_organization_private:
                        organizations = contest_object.organizations.all()

            # check if org have credit to execute this submission
            for org in organizations:
                if not org.has_credit_left():
                    org_name = org.name
                    return generic_message(
                        self.request,
                        _('No credit'),
                        _(
                            'The organization %s has no credit left to execute this submission. '
                            'Ask the organization to buy more credit.',
                        )
                        % org_name,
                    )

        with transaction.atomic():
            self.new_submission = form.save(commit=False)

            contest_problem = self.contest_problem
            if contest_problem is not None:
                participation = ContestParticipation.objects.select_for_update().get(
                    pk=self.request.profile.current_contest_id,
                )
                if contest_problem.max_submissions is not None and get_contest_submission_count(
                    self.object, self.request.profile, participation.virtual,
                ) >= contest_problem.max_submissions:
                    self.remaining_submission_count = 0
                    return self.submission_limit_error(
                        form, _('You have exceeded the submission limit for this problem.'),
                    )
                # Use the contest object from current_contest.contest because we already use it
                # in profile.update_contest().
                self.new_submission.contest_object = self.request.profile.current_contest.contest
                if participation.live:
                    self.new_submission.locked_after = self.new_submission.contest_object.locked_after
                self.new_submission.save()
                ContestSubmission(
                    submission=self.new_submission,
                    problem=contest_problem,
                    participation=participation,
                ).save()
            else:
                self.new_submission.save()

            submission_file = form.files.get('submission_file', None)
            source_url = submission_uploader(
                submission_file=submission_file,
                problem_code=self.new_submission.problem.code,
                user_id=self.new_submission.user.user.id,
            ) if submission_file else ''

            source = SubmissionSource(submission=self.new_submission, source=form.cleaned_data['source'] + source_url)
            source.save()

        # Save a query.
        self.new_submission.source = source
        self.new_submission.judge(force_judge=True, judge_id=form.cleaned_data['judge'])

        # In contest mode, we should log the ip
        if settings.VNOJ_OFFICIAL_CONTEST_MODE:
            ip = self.request.META['REMOTE_ADDR']
            # I didn't log the timestamp here because
            # the logger can handle it.
            user_submit_ip_logger.info(
                '%s,%s,%s',
                self.request.user.username,
                ip,
                self.new_submission.problem.code,
            )

        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['statement_query'] = statement_query(self.request)
        context['no_judges'] = not context['form'].fields['language'].queryset
        context['submission_limit'] = self.contest_problem and self.contest_problem.max_submissions
        context['submissions_left'] = self.remaining_submission_count
        context['ACE_URL'] = settings.ACE_URL
        context['default_lang'] = self.default_language
        context['is_resubmission'] = self.old_submission is not None
        if not context['no_judges'] and (context['submissions_left'] != 0 or context['form'].is_bound):
            context['language_limits'] = {limit.language_id: limit for limit in self.object.language_limits.all()}
            if not self.is_overlay:
                context.update(self.get_statement_context())
        return context

    def post(self, request, *args, **kwargs):
        try:
            return super().post(request, *args, **kwargs)
        except Http404:
            user_logger.info('Submission denied for %s on %s', request.user.username, kwargs.get(self.slug_url_kwarg))
            return generic_message(request, _('Access denied'), _('You are not allowed to submit to this problem.'),
                                   status=403)

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        submission_id = kwargs.get('submission')
        if submission_id is not None:
            self.old_submission = get_object_or_404(
                Submission.objects.select_related('source', 'language'),
                id=submission_id,
                source__isnull=False,
                problem__code=kwargs['problem'],
            )
            if self.old_submission.language.file_only:
                raise Http404()
            if not request.user.has_perm('judge.resubmit_other') and self.old_submission.user != request.profile:
                raise PermissionDenied()
        else:
            self.old_submission = None

        return super().dispatch(request, *args, **kwargs)


class ProblemClone(ProblemMixin, PermissionRequiredMixin, TitleMixin, SingleObjectFormView):
    title = gettext_lazy('Clone Problem')
    template_name = 'problem/clone.html'
    form_class = ProblemCloneForm
    permission_required = 'judge.clone_problem'

    def form_valid(self, form):
        problem = self.object

        languages = list(problem.allowed_languages.all())
        language_limits = list(problem.language_limits.all())
        organizations = list(problem.organizations.all())
        types = list(problem.types.all())
        old_code = problem.code

        problem.pk = None
        problem.is_public = False
        problem.ac_rate = 0
        problem.user_count = 0
        problem.suggester = None
        problem.code = form.cleaned_data['code']
        problem.date = timezone.now()
        with revisions.create_revision(atomic=True):
            problem.save(is_clone=True)
            problem.curators.add(self.request.profile)
            problem.allowed_languages.set(languages)
            for limit in language_limits:
                limit.pk = None
                limit.problem = problem
            LanguageLimit.objects.bulk_create(language_limits)
            problem.organizations.set(organizations)
            problem.types.set(types)
            revisions.set_user(self.request.user)
            revisions.set_comment(_('Cloned problem from %s') % old_code)

        return HttpResponseRedirect(reverse('problem_edit', args=(problem.code,)))

    def dispatch(self, request, *args, **kwargs):
        self.object = self.get_object()
        if not self.object.is_editable_by(request.user):
            raise PermissionDenied()
        return super().dispatch(request, *args, **kwargs)


class ProblemCreate(PermissionRequiredMixin, TitleMixin, CreateView):
    template_name = 'problem/suggest.html'
    model = Problem
    form_class = ProblemEditForm
    permission_required = 'judge.add_problem'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_title(self):
        return _('Creating new problem')

    def get_content_title(self):
        return _('Creating new problem')

    def save_statement(self, form, problem):
        statement_file = form.files.get('statement_file', None)
        if statement_file is not None:
            problem.pdf_url = pdf_statement_uploader(statement_file)

    def form_valid(self, form):
        with revisions.create_revision(atomic=True):
            self.object = problem = form.save()
            problem.curators.add(self.request.user.profile)
            problem.allowed_languages.set(Language.objects.filter(include_in_problem=True))
            problem.date = timezone.now()
            self.save_statement(form, problem)
            problem.save()

            revisions.set_comment(_('Created on site'))
            revisions.set_user(self.request.user)

        return HttpResponseRedirect(self.get_success_url())

    def get_initial(self):
        initial = super(ProblemCreate, self).get_initial()
        initial = initial.copy()
        initial['description'] = misc_config(self.request)['misc_config']['description_example']
        initial['memory_limit'] = 262144  # 256 MB
        initial['partial'] = True
        try:
            initial['group'] = ProblemGroup.objects.get(name='Uncategorized').pk
        except ProblemGroup.DoesNotExist:
            first_group = ProblemGroup.objects.order_by('id').first()
            if first_group is not None:
                initial['group'] = first_group.pk
        try:
            initial['types'] = ProblemType.objects.get(name='uncategorized').pk
        except ProblemType.DoesNotExist:
            first_type = ProblemType.objects.order_by('id').first()
            if first_type is not None:
                initial['types'] = first_type.pk
        return initial


class ProblemSuggest(ProblemCreate):
    permission_required = 'judge.suggest_new_problem'

    def get_title(self):
        return _('Suggesting new problem')

    def get_content_title(self):
        return _('Suggesting new problem')

    def form_valid(self, form):
        with revisions.create_revision(atomic=True):
            self.object = problem = form.save()
            problem.suggester = self.request.user.profile
            problem.allowed_languages.set(Language.objects.filter(include_in_problem=True))
            problem.date = timezone.now()
            self.save_statement(form, problem)
            problem.save()

            revisions.set_comment(_('Created on site'))
            revisions.set_user(self.request.user)

        on_new_problem.delay(problem.code, is_suggested=True)
        return HttpResponseRedirect(self.get_success_url())


class ProblemImportPolygon(PermissionRequiredMixin, TitleMixin, FormView):
    title = gettext_lazy('Import problem from Codeforces Polygon package')
    template_name = 'problem/import-polygon.html'
    model = Problem
    form_class = ProblemImportPolygonForm
    permission_required = 'judge.import_polygon_package'

    def get_formset(self):
        return ProblemImportPolygonStatementFormSet(
            data=self.request.POST if self.request.POST else None,
            prefix='statements',
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if 'formset' not in kwargs:
            context['formset'] = self.get_formset()
        context['default_language'] = dict(settings.LANGUAGES)[settings.LANGUAGE_CODE]
        context['default_language_code'] = settings.LANGUAGE_CODE
        context['language_count'] = len(settings.LANGUAGES)
        return context

    def post(self, request, *args, **kwargs):
        form = self.get_form()
        formset = self.get_formset()
        if form.is_valid() and formset.is_valid():
            package = form.cleaned_data['package'].file
            code = form.cleaned_data['code']
            do_update = form.cleaned_data['do_update']
            config = {
                'ignore_zero_point_batches': form.cleaned_data['ignore_zero_point_batches'],
                'ignore_zero_point_cases': form.cleaned_data['ignore_zero_point_cases'],
                'append_main_solution_to_tutorial': form.cleaned_data['append_main_solution_to_tutorial'],
                'main_tutorial_language': form.cleaned_data.get('main_tutorial_language', None),
                'main_statement_language': None,
                'polygon_to_site_language_map': {},
            }
            for statement in formset:
                if not statement.cleaned_data:
                    continue
                polygon_language = statement.cleaned_data['polygon_language']
                site_language = statement.cleaned_data['site_language']

                if site_language == settings.LANGUAGE_CODE:
                    config['main_statement_language'] = polygon_language
                else:
                    config['polygon_to_site_language_map'][polygon_language] = site_language

            try:
                importer = PolygonImporter(
                    package=package,
                    code=code,
                    authors=[self.request.profile],
                    curators=[],
                    do_update=do_update,
                    interactive=False,
                    config=config,
                )
                importer.run()
            except (ImportPolygonError, XMLSyntaxError, json.JSONDecodeError, UnicodeDecodeError) as error:
                reason = str(error) if isinstance(error, ImportPolygonError) else _('Not valid Polygon package')
                form.add_error('package', reason)
                return self.render_to_response(self.get_context_data(form=form, formset=formset), status=400)

            return HttpResponseRedirect(reverse('problem_detail', args=[code]))

        return self.render_to_response(self.get_context_data(form=form, formset=formset))


class ProblemUpdatePolygon(ProblemImportPolygon, ProblemMixin, SingleObjectMixin):
    title = gettext_lazy('Update problem from Codeforces Polygon package')

    def get_object(self, queryset=None):
        problem = super().get_object(queryset)
        if not problem.is_editable_by(self.request.user):
            raise PermissionDenied()
        return problem

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['code'] = self.object.code
        return kwargs

    def dispatch(self, request, *args, **kwargs):
        self.object = self.get_object()
        return super().dispatch(request, *args, **kwargs)


class ProblemEdit(ProblemMixin, TitleMixin, DraftUpdateView):
    template_name = 'problem/editor.html'
    model = Problem
    form_class = ProblemEditForm

    def get_title(self):
        return _('Editing problem {0}').format(self.object.name)

    def get_content_title(self):
        return mark_safe(escape(_('Editing problem %s')) % (
            format_html('<a href="{1}">{0}</a>', self.object.name,
                        reverse('problem_detail', args=[self.object.code]))))

    def get_object(self, queryset=None):
        problem = super(ProblemEdit, self).get_object(queryset)
        if not problem.is_editable_by(self.request.user):
            raise PermissionDenied()
        if problem.is_full_markup and not self.request.user.has_perm('judge.problem_full_markup'):
            raise PermissionDenied()
        return problem

    def get_solution_formset(self):
        instance = getattr(self, 'object', None) or self.get_object()
        if self.request.POST:
            return ProposeProblemSolutionFormSet(self.request.POST, instance=instance)
        return ProposeProblemSolutionFormSet(instance=instance)

    def get_language_limit_formset(self):
        instance = getattr(self, 'object', None) or self.get_object()
        if self.request.POST:
            return LanguageLimitFormSet(self.request.POST, instance=instance,
                                        form_kwargs={'user': self.request.user})
        return LanguageLimitFormSet(instance=instance, form_kwargs={'user': self.request.user})

    def get_context_data(self, **kwargs):
        data = super().get_context_data(**kwargs)
        if 'lang_limit_formset' not in kwargs:
            data['lang_limit_formset'] = self.get_language_limit_formset()
        if 'solution_formset' not in kwargs:
            data['solution_formset'] = self.get_solution_formset()
        # Check if AI reformat API is properly configured (matching ai_reformat_description)
        provider = getattr(settings, 'AI_REFORMAT_PROVIDER', None)
        api_key = getattr(settings, 'AI_REFORMAT_API_KEY', None)
        if not provider and not api_key:
            gemini_key = getattr(settings, 'GEMINI_API_KEY', None)
            if gemini_key:
                provider = 'gemini'
                api_key = gemini_key
        if provider == 'openai_compatible':
            has_ai_api = bool(
                api_key and getattr(settings, 'AI_REFORMAT_API_URL', None) and
                getattr(settings, 'AI_REFORMAT_MODEL', None),
            )
        elif provider == 'gemini':
            has_ai_api = bool(api_key)
        else:
            has_ai_api = False
        data['has_ai_reformat_api'] = has_ai_api
        return data

    def get_form_kwargs(self):
        kwargs = super(ProblemEdit, self).get_form_kwargs()
        # Due to some limitation with query set in select2
        # We only support this if the problem is private for only
        # 1 organization
        if self.object.is_organization_private and self.object.organizations.count() == 1:
            kwargs['org_pk'] = self.object.organizations.values_list('pk', flat=True)[0]

        kwargs['user'] = self.request.user
        return kwargs

    def get_form(self, form_class=None):
        form = super(ProblemEdit, self).get_form(form_class)
        if 'is_public' in form.fields and not self.request.user.has_perm('judge.change_public_visibility'):
            can_toggle_org_public = (
                self.object.is_organization_private and
                self.object.organizations.filter(admins=self.request.profile).exists()
            )
            if not can_toggle_org_public:
                form.fields.pop('is_public')
        return form

    def save_statement(self, form, problem):
        statement_file = form.files.get('statement_file', None)
        if statement_file is not None:
            problem.pdf_url = pdf_statement_uploader(statement_file)

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form = self.get_form()
        form_lang_limit = self.get_language_limit_formset()
        form_edit = self.get_solution_formset()
        if form.is_valid() and form_edit.is_valid() and form_lang_limit.is_valid():
            needs_rescore = any(
                field in form.changed_data for field in ('is_public', 'is_organization_private', 'partial')
            )
            publicity_changed = 'is_public' in form.changed_data
            with revisions.create_revision(atomic=True):
                problem = form.save()
                self.save_statement(form, problem)
                problem.save()
                form_lang_limit.save()
                form_edit.save()

                revisions.set_comment(_('Edited from site'))
                revisions.set_user(self.request.user)

                if needs_rescore:
                    problem_id = problem.id
                    transaction.on_commit(lambda: rescore_problem.delay(problem_id, publicity_changed))

            return HttpResponseRedirect(reverse('problem_detail', args=[problem.code]))

        return self.render_to_response(self.get_context_data(
            object=self.object,
            form=form,
            lang_limit_formset=form_lang_limit,
            solution_formset=form_edit,
        ))

    def dispatch(self, request, *args, **kwargs):
        try:
            return super(ProblemEdit, self).dispatch(request, *args, **kwargs)
        except PermissionDenied:
            return generic_message(request, _("Can't edit problem"),
                                   _('You are not allowed to edit this problem.'), status=403)


class ProblemTranslationEditForm(forms.ModelForm):
    class Meta:
        model = ProblemTranslation
        fields = ('name', 'description')
        widgets = {
            'description': MartorWidget(attrs={'data-markdownfy-url': reverse_lazy('problem_preview')}),
        }


class ProblemTranslationEdit(LoginRequiredMixin, TitleMixin, UpdateView):
    template_name = 'problem/translate.html'
    model = ProblemTranslation
    form_class = ProblemTranslationEditForm

    def get_title(self):
        return _('Translating problem {0}').format(self.get_problem().name)

    def get_problem(self):
        if not hasattr(self, '_problem'):
            self._problem = get_object_or_404(Problem, code=self.kwargs['problem'])
        return self._problem

    def get_object(self, queryset=None):
        problem = self.get_problem()
        language = self.kwargs.get('language')
        if language not in dict(settings.LANGUAGES):
            raise Http404()
        try:
            return ProblemTranslation.objects.get(problem=problem, language=language)
        except ProblemTranslation.DoesNotExist:
            return ProblemTranslation(
                problem=problem,
                language=language,
                name=problem.name,
                description=problem.description,
                sample_input=problem.sample_input,
                sample_output=problem.sample_output,
            )

    def form_valid(self, form):
        form.save()
        return HttpResponseRedirect(reverse('problem_detail', args=[self.get_problem().code]))

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        problem = self.get_problem()
        if not problem.is_editable_by(request.user):
            return generic_message(request, _('Permission denied'),
                                   _('You are not allowed to translate this problem.'), status=403)
        if problem.is_full_markup and not request.user.has_perm('judge.problem_full_markup'):
            return generic_message(request, _('Permission denied'),
                                   _('You are not allowed to edit full markup problems.'), status=403)
        return super().dispatch(request, *args, **kwargs)


def regex_reformat_description(description):
    import re

    text = description

    # Step 1: Normalize line endings and trailing whitespace
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'[ \t]+$', '', text, flags=re.MULTILINE)
    text = text.replace('\u00a0', ' ')

    # Step 1.5: Normalize basic HTML into markdown-like text
    text = re.sub(r'(?i)<br\s*/?>', '\n', text)
    text = re.sub(r'(?i)</p\s*>', '\n\n', text)
    text = re.sub(r'(?i)<p[^>]*>', '', text)
    text = re.sub(r'(?i)<strong>(.*?)</strong>', r'**\1**', text, flags=re.DOTALL)
    text = re.sub(r'(?i)<b>(.*?)</b>', r'**\1**', text, flags=re.DOTALL)
    text = re.sub(r'(?i)<em>(.*?)</em>', r'*\1*', text, flags=re.DOTALL)
    text = re.sub(r'(?i)<i>(.*?)</i>', r'*\1*', text, flags=re.DOTALL)
    text = re.sub(r'(?i)<code>(.*?)</code>', r'`\1`', text, flags=re.DOTALL)
    text = re.sub(r'(?i)<li[^>]*>\s*', '- ', text)
    text = re.sub(r'(?i)</li\s*>', '\n', text)
    text = re.sub(r'(?i)</?(ul|ol)[^>]*>', '\n', text)
    text = re.sub(r'(?i)</?(div|span)[^>]*>', '', text)

    # Step 2: Convert HTML <sup>...</sup> to ^{...} and <sub>...</sub> to _{...}
    text = re.sub(r'<sup>(.+?)</sup>', r'^{\1}', text, flags=re.IGNORECASE)
    text = re.sub(r'<sub>(.+?)</sub>', r'_{\1}', text, flags=re.IGNORECASE)

    # Step 3: Convert LaTeX display math \[...\] to $$...$$
    text = re.sub(r'\\\[(.*?)\\\]', r'$$\1$$', text, flags=re.DOTALL)

    # Step 4: Convert LaTeX inline math \(...\) to ~...~
    text = re.sub(r'\\\((.+?)\\\)', r'~\1~', text, flags=re.DOTALL)

    # Step 5: Convert $...$ to ~...~ (but NOT $$...$$ or inside code blocks)
    code_parts = re.split(r'(```[\s\S]*?```|`[^`\n]+`)', text)
    for idx in range(0, len(code_parts), 2):
        code_parts[idx] = re.sub(
            r'(?<!\$)(?<!\\)\$(?!\$)(.+?)(?<!\$)(?<!\\)\$(?!\$)',
            r'~\1~',
            code_parts[idx],
            flags=re.DOTALL,
        )
    text = ''.join(code_parts)

    # Step 6: Fix markdown headers without space: ###Text -> ### Text
    text = re.sub(r'^(#{1,6})([^ #\n])', r'\1 \2', text, flags=re.MULTILINE)

    # Step 7: Convert inline section headers like "**Input** : content"
    _section_keywords = (
        r'Dữ liệu vào|Dữ liệu|Đầu vào|Đầu ra|Kết quả|'
        r'Giới hạn|Ràng buộc|Ví dụ|Ghi chú|Chú ý|Lưu ý|Giải thích|'
        r'Yêu cầu|Mô tả|Định dạng|'
        r'Input|Output|Example|Examples|Sample|Constraints?|'
        r'Limits?|Notes?|Hints?|Explanation|Subtask\s*\d*'
    )

    def _inline_header_replace(match):
        header = match.group(1).strip()
        rest = match.group(2).strip()
        if rest:
            return '## ' + header + '\n' + rest
        else:
            return '## ' + header

    pat = r'\*\*(' + _section_keywords + r')\*\*\s*[:\.]?\s*(.*)'
    text = re.sub(pat, _inline_header_replace, text, flags=re.MULTILINE | re.IGNORECASE)

    # Also convert plain "Input: ..." / "Output: ..." style lines
    pat_plain = r'^\s*(' + _section_keywords + r')\s*[:\-–]\s*(.+?)\s*$'
    text = re.sub(
        pat_plain,
        lambda m: '## ' + m.group(1).strip() + '\n' + m.group(2).strip(),
        text,
        flags=re.MULTILINE | re.IGNORECASE,
    )

    # Standalone section header on its own line
    pat2 = r'^(?!\s*#)(' + _section_keywords + r')\s*[:\.]?\s*$'
    text = re.sub(pat2, r'## \1', text, flags=re.MULTILINE | re.IGNORECASE)

    # Step 8: Convert **var** to ~var~ when content looks like math
    def _is_math_content(content):
        content = content.strip()
        if not content or len(content) > 50:
            return False
        if re.match(r'^[a-zA-Z]$', content):
            return True
        if re.match(r'^[a-zA-Z0-9][a-zA-Z0-9_^{}\\]*$', content):
            common_words = {
                'input', 'output', 'example', 'examples', 'note', 'notes',
                'sample', 'constraint', 'constraints', 'hint', 'hints',
                'solution', 'answer', 'result', 'problem', 'description',
                'test', 'case', 'cases', 'data', 'format', 'task',
                'yes', 'no', 'true', 'false', 'none',
            }
            if content.lower() in common_words:
                return False
            if '_' in content or '^' in content:
                return True
            if re.match(r'^[a-zA-Z]\d+$', content):
                return True
            if len(content) <= 3 and content.isalpha():
                return True
            return False
        if re.match(r'^\d+\s*\^\s*[{\d}]+$', content):
            return True
        if re.match(r'^[a-zA-Z0-9_^{}\\]+(\s*[+\-*/=<>]\s*[a-zA-Z0-9_^{}\\]+)+$', content):
            return True
        if any(ch in content for ch in ('≤', '≥', '≠', '≈', '×', '·')):
            return True
        if '\\' in content and re.search(r'\\[a-zA-Z]+', content):
            return True
        return False

    def _bold_to_math(match):
        content = match.group(1)
        if _is_math_content(content):
            return '~' + content + '~'
        return match.group(0)

    text = re.sub(r'(?<!\*)\*\*(?!\*)(.+?)(?<!\*)\*\*(?!\*)', _bold_to_math, text)

    # Step 9: Detect constraint expressions with ≤/≥ and wrap in ~...~
    def _wrap_constraint_line(match):
        pre = match.group(1)
        expr = match.group(2)
        post = match.group(3)
        expr = expr.replace('≤', r' \le ')
        expr = expr.replace('≥', r' \ge ')
        expr = re.sub(r'\s+', ' ', expr).strip()
        return pre + '~' + expr + '~' + post

    constraint_full = (
        r'(^|(?<=\s)|(?<=\n))'      # pre
        r'(\d[\d \t]*[≤≥]'          # start (e.g., 1 <=)
        r'[ \t]*[a-zA-Z_]\w*[ \t]*'  # variable
        r'[≤≥]'                        # <=
        r'[ \t]*[\dA-Za-z_^{},.]+)'   # right side
        r'([\]\};\:\,\.\!\s]|$)'  # post group: trailing punctuation
    )
    text = re.sub(constraint_full, _wrap_constraint_line, text, flags=re.MULTILINE)

    constraint_single = (
        r'((?:^|(?<=\s)))'
        r'([a-zA-Z_]\w*[ \t]*[≤≥][ \t]*[\dA-Za-z_^{},.]+)'
        r'([\]\};\:\,\.\!\s]|$)'    # post group: trailing punctuation
    )
    text = re.sub(constraint_single, _wrap_constraint_line, text, flags=re.MULTILINE)

    # Step 10: Smarter math wrapping in plain text
    # Protected: code blocks, math, markdown links, URLs, headers
    _protected = r'(```[\s\S]*?```|~~.*?~~|\$\$.*?\$\$|~[^~]+~|\[.*?\]\(.*?\)|https?://[^\s]+|^#{1,6}\s.*$)'
    parts = re.split(_protected, text, flags=re.MULTILINE | re.DOTALL)

    for i in range(0, len(parts), 2):
        part = parts[i]
        if not part:
            continue

        # Wrap inequality / range expressions only (avoid wrapping every single token)
        part = re.sub(
            (
                r'(?<!~)\b(\d+[ \t]*(?:<=|>=|<|>|=|≤|≥)[ \t]*'
                r'[A-Za-z_][A-Za-z0-9_]*[ \t]*(?:<=|>=|<|>|=|≤|≥)[ \t]*'
                r'[\dA-Za-z_^\.\(\)\{\},]+)\b(?!~)'
            ),
            r'~\1~',
            part,
        )
        part = re.sub(
            r'(?<!~)\b([A-Za-z_][A-Za-z0-9_]*[ \t]*(?:<=|>=|<|>|=|≤|≥)[ \t]*[\dA-Za-z_^\.\(\)\{\},]+)\b(?!~)',
            r'~\1~',
            part,
        )

        # Wrap compact CP math tokens like a_i, x^2, n^k, i+j
        part = re.sub(r'(?<!~)\b([A-Za-z][A-Za-z0-9]*_[A-Za-z0-9]+)\b(?!~)', r'~\1~', part)
        part = re.sub(r'(?<!~)\b([A-Za-z][A-Za-z0-9]*\^[A-Za-z0-9{}]+)\b(?!~)', r'~\1~', part)
        # Deliberately avoid wrapping generic arithmetic chains (e.g., plain text "a + b")
        # because it can over-capture and corrupt constraint lines.
        parts[i] = part

    text = ''.join(parts)

    # Step 10.5: Auto-wrap sample blocks into fenced code when possible
    lines = text.split('\n')
    wrapped_lines = []
    idx = 0
    sample_heading = re.compile(
        r'^\s*##\s*(Sample\s+Input|Sample\s+Output|Ví\s*dụ\s+vào|Ví\s*dụ\s+ra)\s*$',
        re.IGNORECASE,
    )
    section_heading = re.compile(r'^\s*##\s+')
    while idx < len(lines):
        line = lines[idx]
        wrapped_lines.append(line)
        if not sample_heading.match(line):
            idx += 1
            continue

        j = idx + 1
        while j < len(lines) and lines[j].strip() == '':
            wrapped_lines.append(lines[j])
            j += 1

        if j < len(lines) and lines[j].strip().startswith('```'):
            idx = j
            continue

        block = []
        while j < len(lines):
            cur = lines[j]
            if section_heading.match(cur):
                break
            if cur.strip() == '' and block:
                k = j + 1
                while k < len(lines) and lines[k].strip() == '':
                    k += 1
                if k >= len(lines) or section_heading.match(lines[k]):
                    break
            block.append(cur)
            j += 1

        if block:
            wrapped_lines.append('```')
            wrapped_lines.extend(block)
            wrapped_lines.append('```')
            idx = j
            continue

        idx += 1

    text = '\n'.join(wrapped_lines)

    def _fix_math_symbols(match):
        content = match.group(1)
        replacements = [
            ('≤', r' \le '), ('≥', r' \ge '), ('≠', r' \ne '),
            ('≈', r' \approx '), ('×', r' \times '), ('·', r' \cdot '),
            ('∞', r'\infty'), ('∑', r'\sum'), ('∏', r'\prod'),
            ('→', r' \to '), ('←', r' \leftarrow '),
        ]
        for uc, lc in replacements:
            content = content.replace(uc, lc)
        content = re.sub(r'\s+', ' ', content).strip()
        return '~' + content + '~'

    text = re.sub(r'(?<!~)~([^~]+)~(?!~)', _fix_math_symbols, text)

    # Step 11: Clean up
    text = re.sub(r'\n{3,}', '\n\n', text)

    # Step 12: Remove trailing blank lines inside code blocks (```...```)
    def _clean_code_block(match):
        content = match.group(1)
        # Strip trailing whitespace-only lines
        lines = content.split('\n')
        while lines and lines[-1].strip() == '':
            lines.pop()
        while lines and lines[0].strip() == '':
            lines.pop(0)
        return '```\n' + '\n'.join(lines) + '\n```'

    text = re.sub(r'```\n([\s\S]*?)\n```', _clean_code_block, text)

    return text.strip()


@require_POST
@login_required
def basic_reformat_description(request, problem):
    logger = logging.getLogger('judge.problem')

    try:
        problem_obj = Problem.objects.get(code=problem)
    except Problem.DoesNotExist:
        return JsonResponse({'error': _('Problem not found.')}, status=404)

    if not problem_obj.is_editable_by(request.user):
        return JsonResponse({'error': _('You are not allowed to edit this problem.')}, status=403)
    if problem_obj.is_full_markup and not request.user.has_perm('judge.problem_full_markup'):
        return JsonResponse({'error': _('You are not allowed to edit full markup problems.')}, status=403)

    try:
        data = json.loads(request.body)
        description = data.get('description', '').strip()
    except (json.JSONDecodeError, AttributeError):
        return JsonResponse({'error': _('Invalid request body.')}, status=400)

    if not description:
        return JsonResponse({'error': _('Description is empty.')}, status=400)

    try:
        reformatted = regex_reformat_description(description)
        with revisions.create_revision(atomic=True):
            problem_obj.description = reformatted
            problem_obj.save(update_fields=['description'])
            revisions.set_user(request.user)
            revisions.set_comment(_('Reformatted description'))
        return JsonResponse({'job': True})
    except Exception as e:
        logger.exception('Error in regex reformat for problem %s', problem)
        return JsonResponse({'error': _('Error during formatting: %s') % str(e)}, status=500)


@require_POST
@login_required
def ai_reformat_description(request, problem):
    import requests as http_requests

    logger = logging.getLogger('judge.problem')

    try:
        problem_obj = Problem.objects.get(code=problem)
    except Problem.DoesNotExist:
        return JsonResponse({'error': _('Problem not found.')}, status=404)

    if not problem_obj.is_editable_by(request.user):
        return JsonResponse({'error': _('You are not allowed to edit this problem.')}, status=403)
    if problem_obj.is_full_markup and not request.user.has_perm('judge.problem_full_markup'):
        return JsonResponse({'error': _('You are not allowed to edit full markup problems.')}, status=403)

    try:
        data = json.loads(request.body)
        description = data.get('description', '').strip()
        mode = data.get('mode', 'ai')  # 'basic' or 'ai'
    except (json.JSONDecodeError, AttributeError):
        return JsonResponse({'error': _('Invalid request body.')}, status=400)

    if not description:
        return JsonResponse({'error': _('Description is empty.')}, status=400)

    # Basic (non-AI) mode: use regex-based reformatter
    if mode == 'basic':
        try:
            reformatted = regex_reformat_description(description)
            return JsonResponse({'description': reformatted})
        except Exception as e:
            logger.exception('Error in regex reformat for problem %s', problem)
            return JsonResponse({'error': _('Error during formatting: %s') % str(e)}, status=500)

    # AI mode: determine provider
    provider = getattr(settings, 'AI_REFORMAT_PROVIDER', None)
    api_key = getattr(settings, 'AI_REFORMAT_API_KEY', None)

    # Backward compatibility: if new settings not configured, fall back to GEMINI_API_KEY
    if not provider and not api_key:
        gemini_key = getattr(settings, 'GEMINI_API_KEY', None)
        if gemini_key:
            provider = 'gemini'
            api_key = gemini_key

    if not provider or not api_key:
        return JsonResponse({'error': _('AI API is not configured. '
                                        'Please set AI_REFORMAT_PROVIDER and AI_REFORMAT_API_KEY '
                                        'in local_settings.py.')}, status=400)

    # Guard against accidental rapid repeated clicks/retries.
    cooldown_seconds = max(0, int(getattr(settings, 'AI_REFORMAT_USER_COOLDOWN_SECONDS', 8)))
    if cooldown_seconds > 0:
        cooldown_key = 'ai_reformat:cooldown:%s:%s:%s' % (provider, request.user.id, problem)
        if not cache.add(cooldown_key, True, timeout=cooldown_seconds):
            logger.info('AI reformat throttled for user %s on problem %s', request.user.username, problem)
            return JsonResponse({
                'error': _('You are doing this too quickly. Please wait a few seconds and try again.'),
            }, status=429)

    # Reuse result for identical content to avoid wasting Gemini quota.
    cache_ttl = max(0, int(getattr(settings, 'AI_REFORMAT_RESULT_CACHE_SECONDS', 600)))
    cache_key = None
    if cache_ttl > 0:
        text_hash = sha256(description.encode('utf-8')).hexdigest()[:32]
        cache_key = 'ai_reformat:result:%s:%s:%s' % (provider, problem, text_hash)
        cached_description = cache.get(cache_key)
        if cached_description:
            return JsonResponse({'description': cached_description})

    prompt = (
        'You are a competitive programming problem formatter. '
        'Reformat the following problem statement using clean Markdown. '
        'Rules:\n'
        '- Use proper Markdown headers (##, ###), bold, italic, lists, code blocks, and tables as needed.\n'
        '- For mathematical formulas and expressions, wrap them with tilde characters: ~formula~. '
        'For example: ~n \\le 10^5~, ~a_i~, ~1 \\le i \\le n~.\n'
        '- Do NOT use $...$ or \\(...\\) for math. Always use ~...~ instead.\n'
        '- Keep the content and meaning exactly the same, only improve formatting.\n'
        '- Output ONLY the reformatted Markdown. Do not add any explanation or extra text.\n\n'
        'Problem statement to reformat:\n\n'
        f'{description}'
    )

    try:
        if provider == 'gemini':
            reformatted = _call_gemini_api(prompt, api_key, logger, problem, request)
        elif provider == 'openai_compatible':
            api_url = getattr(settings, 'AI_REFORMAT_API_URL', None)
            model = getattr(settings, 'AI_REFORMAT_MODEL', None)
            if not api_url:
                return JsonResponse({'error': _('AI_REFORMAT_API_URL is not configured.')}, status=400)
            if not model:
                return JsonResponse({'error': _('AI_REFORMAT_MODEL is not configured.')}, status=400)
            reformatted = _call_openai_compatible_api(prompt, api_url, api_key, model, logger, problem, request)
        else:
            return JsonResponse({'error': _('Unknown AI provider: %s') % provider}, status=400)

        if cache_key and cache_ttl > 0 and reformatted:
            cache.set(cache_key, reformatted, timeout=cache_ttl)

        return JsonResponse({'description': reformatted})

    except _AIReformatError as e:
        # If provider is throttled (429), degrade gracefully to regex formatter.
        if e.status_code == 429 and mode == 'ai':
            logger.warning('AI reformat fallback to regex for problem %s by user %s',
                           problem, request.user.username)
            try:
                reformatted = regex_reformat_description(description)
                return JsonResponse({
                    'description': reformatted,
                    'fallback': 'regex',
                    'warning': _('AI is temporarily rate-limited. Used smart regex formatter instead.'),
                })
            except Exception:
                logger.exception('Regex fallback failed for problem %s', problem)
        return JsonResponse({'error': str(e)}, status=e.status_code)
    except http_requests.ConnectionError:
        logger.exception('Cannot connect to AI API for problem %s', problem)
        return JsonResponse({
            'error': _('Cannot connect to AI API. Please check network configuration.'),
        }, status=502)
    except http_requests.Timeout:
        logger.error('AI API request timed out for problem %s', problem)
        return JsonResponse({'error': _('AI API request timed out. Please try again.')}, status=504)
    except Exception as e:
        logger.exception('Unexpected error calling AI API for problem %s', problem)
        return JsonResponse({'error': _('Error calling AI API: %s') % str(e)}, status=500)


class _AIReformatError(Exception):
    """Custom exception for AI reformat errors with HTTP status code."""
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


def _call_gemini_api(prompt, api_key, logger, problem, request):
    import requests as http_requests

    model = getattr(settings, 'AI_REFORMAT_GEMINI_MODEL', 'gemini-2.0-flash')
    url = f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
    headers = {'x-goog-api-key': api_key}
    max_retries = max(0, int(getattr(settings, 'AI_REFORMAT_GEMINI_MAX_RETRIES', 2)))
    base_backoff = max(1, int(getattr(settings, 'AI_REFORMAT_GEMINI_BACKOFF_SECONDS', 2)))
    response = None

    for attempt in range(max_retries + 1):
        response = http_requests.post(
            url,
            headers=headers,
            json={'contents': [{'parts': [{'text': prompt}]}]},
            timeout=30,
        )

        if response.status_code != 429:
            break

        if attempt >= max_retries:
            google_error_message = ''
            try:
                payload = response.json()
                google_error_message = payload.get('error', {}).get('message', '') or ''
            except Exception:
                google_error_message = ''

            logger.warning('Gemini API rate limit exceeded for problem %s by user %s after %d attempts. detail=%s',
                           problem, request.user.username, attempt + 1, google_error_message[:300])
            raise _AIReformatError(
                _('Gemini API rate limit exceeded. Please wait a moment and try again.'),
                status_code=429,
            )

        retry_after = response.headers.get('Retry-After')
        try:
            sleep_seconds = int(retry_after) if retry_after else (base_backoff * (2 ** attempt))
        except (TypeError, ValueError):
            sleep_seconds = base_backoff * (2 ** attempt)

        sleep_seconds = max(1, min(sleep_seconds, 20))
        logger.info('Gemini returned 429 for problem %s, retrying in %ss (attempt %d/%d)',
                    problem, sleep_seconds, attempt + 1, max_retries + 1)
        time.sleep(sleep_seconds)

    if response.status_code != 200:
        logger.error('Gemini API error (status %d) for problem %s: %s',
                     response.status_code, problem, response.text[:500])
        raise _AIReformatError(
            _('Gemini API error (status %d): %s') % (response.status_code, response.text[:200]),
        )

    result = response.json()
    candidates = result.get('candidates', [])
    if not candidates:
        logger.warning('Gemini API returned no candidates for problem %s', problem)
        raise _AIReformatError(_('Gemini API returned no results.'))

    parts = candidates[0].get('content', {}).get('parts') or []
    reformatted = parts[0].get('text', '') if parts and isinstance(parts[0], dict) else ''
    if not reformatted:
        raise _AIReformatError(_('Gemini API returned empty result.'))

    return reformatted


def _call_openai_compatible_api(prompt, api_url, api_key, model, logger, problem, request):
    import requests as http_requests

    headers = {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json',
    }
    payload = {
        'model': model,
        'messages': [
            {'role': 'system', 'content': 'You are a competitive programming problem formatter.'},
            {'role': 'user', 'content': prompt},
        ],
        'temperature': 0.3,
        'max_tokens': 8192,
    }

    response = http_requests.post(api_url, json=payload, headers=headers, timeout=60)

    if response.status_code == 429:
        logger.warning('AI API rate limit exceeded for problem %s by user %s',
                       problem, request.user.username)
        raise _AIReformatError(
            _('AI API rate limit exceeded. Please wait a moment and try again.'),
            status_code=429,
        )

    if response.status_code != 200:
        logger.error('AI API error (status %d) for problem %s: %s',
                     response.status_code, problem, response.text[:500])
        raise _AIReformatError(
            _('AI API error (status %d): %s') % (response.status_code, response.text[:200]),
        )

    result = response.json()
    choices = result.get('choices', [])
    if not choices:
        logger.warning('AI API returned no choices for problem %s', problem)
        raise _AIReformatError(_('AI API returned no results.'))

    reformatted = choices[0].get('message', {}).get('content', '')
    if not reformatted:
        raise _AIReformatError(_('AI API returned empty result.'))

    return reformatted
