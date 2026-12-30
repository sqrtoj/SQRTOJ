import hashlib
import json
import os
from itertools import groupby
from operator import attrgetter
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.cache import cache
from django.core.exceptions import EmptyResultSet, ImproperlyConfigured, ObjectDoesNotExist, PermissionDenied
from django.core.files.storage import default_storage
from django.core.paginator import EmptyPage
from django.db.models import F, Prefetch, Q
from django.http import Http404, HttpResponse, HttpResponseBadRequest, HttpResponseNotFound, HttpResponseRedirect, \
    JsonResponse
from django.shortcuts import get_object_or_404, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.functional import cached_property
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import DetailView, ListView

from judge.highlight_code import source_listing
from judge.jinja2.reference import link_user
from judge.models import Contest, Language, Problem, ProblemTranslation, Profile, Submission
from judge.models.problem import ProblemTestcaseResultAccess, SubmissionSourceAccess
from judge.utils.compiler import compiler_issues
from judge.utils.infinite_paginator import InfinitePaginationMixin
from judge.utils.lazy import memo_lazy
from judge.utils.local_dates import local_day_bounds
from judge.utils.problem_data import get_problem_testcases_data
from judge.utils.problems import get_result_data, submission_status_filter, user_completed_ids, user_tester_ids
from judge.utils.raw_sql import join_sql_subquery, use_straight_join
from judge.utils.submission_navigation import list_filters, list_path, return_id, return_url, submission_navigation
from judge.utils.submission_visibility import visible_submission_list, visible_submission_organizations
from judge.utils.views import DiggPaginatorMixin, TitleMixin, add_file_response, generic_message
from judge.views.contests import ContestStats
from judge.views.submission_rejudge import review_rejudge


def submission_row_context(request):
    """Share permission lookups across rows, including rows requested after page load."""
    profile = request.profile if request.user.is_authenticated else None

    def editor_ids():
        return set(Problem.objects.filter(Q(authors=profile) | Q(curators=profile)).values_list('id', flat=True))

    return {
        'profile_id': profile.pk if profile else 0,
        'completed_problem_ids': memo_lazy(lambda: user_completed_ids(profile), set) if profile else set(),
        'editor_problem_ids': memo_lazy(editor_ids, set) if profile else set(),
        'tester_problem_ids': memo_lazy(lambda: user_tester_ids(profile), set) if profile else set(),
    }


def submission_related(queryset, *, include_source_id=False):
    if include_source_id:
        queryset = queryset.annotate(source_id=F('source__pk'))
    return queryset.select_related('user__user', 'user__display_badge', 'problem', 'language') \
        .only('id', 'user__user__username', 'user__display_rank', 'user__rating', 'problem__name', 'problem__code',
              'problem__is_public', 'problem__is_organization_private',
              'language__short_name', 'language__key', 'language__file_only', 'date', 'time',
              'memory', 'points', 'result', 'status', 'case_points', 'case_total', 'current_testcase', 'contest_object',
              'locked_after', 'is_pretested', 'problem__submission_source_visibility_mode',
              'problem__testcase_result_visibility_mode',
              'user__username_display_override', 'user__display_badge__name', 'user__display_badge__mini',
              'contest_object__key', 'contest_object__name', 'problem__suggester_id') \
        .prefetch_related('contest_object__authors', 'contest_object__curators')


class SubmissionPermissionDenied(PermissionDenied):
    def __init__(self, submission):
        self.submission = submission


class SubmissionSourcePermissionDenied(PermissionDenied):
    pass


class SubmissionMixin(object):
    model = Submission
    context_object_name = 'submission'
    pk_url_kwarg = 'submission'


class SubmissionDetailBase(LoginRequiredMixin, TitleMixin, SubmissionMixin, DetailView):
    show_source_actions = True

    def get_queryset(self):
        queryset = super().get_queryset().select_related(
            'problem', 'language', 'judged_on', 'user__user', 'user__display_badge',
        )
        if self.show_source_actions:
            queryset = queryset.annotate(source_id=F('source__pk'))
        return queryset

    def get_object(self, queryset=None):
        submission = super(SubmissionDetailBase, self).get_object(queryset)
        if not submission.can_see_detail(self.request.user):
            raise SubmissionPermissionDenied(submission)
        return submission

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        submission = self.object
        context.update(submission_navigation(self.request.GET, submission.pk))
        context['can_resubmit'] = not submission.language.file_only and (
            submission.user_id == self.request.profile.pk or self.request.user.has_perm('judge.resubmit_other')
        )
        if (self.show_source_actions and submission.source_id and not submission.language.file_only and
                submission.user_id == self.request.profile.pk):
            context['previous_id'] = Submission.objects.filter(
                user_id=submission.user_id, problem_id=submission.problem_id,
                contest_object_id=submission.contest_object_id, pk__lt=submission.pk,
                language__file_only=False, source__isnull=False,
            ).order_by('-pk').values_list('pk', flat=True).first()
        return context

    def get(self, request, *args, **kwargs):
        try:
            return super().get(request, *args, **kwargs)
        except SubmissionPermissionDenied as e:
            return self.no_permission(e.submission)

    def no_permission(self, submission):
        problem = submission.problem
        if problem.is_accessible_by(self.request.user) and \
                problem.submission_source_visibility == SubmissionSourceAccess.SOLVED:

            message = escape(_('Permission denied. Solve %(problem)s in order to view it.')) % {
                'problem': format_html('<a href="{0}">{1}</a>',
                                       reverse('problem_detail', args=[problem.code]),
                                       problem.translated_name(self.request.LANGUAGE_CODE)),
            }
            return generic_message(self.request, _("Can't access submission"), mark_safe(message), status=403)
        else:
            return generic_message(self.request, _("Can't access submission"), _('Permission denied.'), status=403)

    def get_title(self):
        submission = self.object
        return _('Submission of %(problem)s by %(user)s') % {
            'problem': submission.problem.translated_name(self.request.LANGUAGE_CODE),
            'user': submission.user.display_name,
        }

    def get_content_title(self):
        submission = self.object
        return mark_safe(escape(_('Submission of %(problem)s by %(user)s')) % {
            'problem': format_html('<a href="{0}">{1}</a>',
                                   reverse('problem_detail', args=[submission.problem.code]),
                                   submission.problem.translated_name(self.request.LANGUAGE_CODE)),
            'user': link_user(submission.user),
        })


class SubmissionSource(SubmissionDetailBase):
    template_name = 'submission/source.html'

    def get_queryset(self):
        return super().get_queryset().select_related('source').filter(source__isnull=False)

    def get_object(self, queryset=None):
        submission = super().get_object(queryset)
        if submission.language.file_only and not self.request.user.is_superuser:
            raise SubmissionSourcePermissionDenied()
        return submission

    def get_context_data(self, **kwargs):
        context = super(SubmissionSource, self).get_context_data(**kwargs)
        submission = self.object
        context.update(source_listing(submission.source.source, submission.language.pygments))
        return context

    def get(self, request, *args, **kwargs):
        try:
            return super().get(request, *args, **kwargs)
        except SubmissionSourcePermissionDenied:
            return generic_message(
                request,
                _('Access denied'),
                _('This source cannot be viewed by normal users.'),
                status=403,
            )


@require_GET
@login_required
def SubmissionSourceDiff(request):
    try:
        first_id = int(request.GET['first_id'])
        second_id = int(request.GET['second_id'])
    except (KeyError, ValueError):
        raise Http404()

    submissions = Submission.objects.filter(language__file_only=False, source__isnull=False).select_related(
        'problem', 'language', 'contest_object', 'source',
    ).in_bulk([first_id, second_id])
    if first_id not in submissions or second_id not in submissions:
        raise Http404()
    first_sub, second_sub = submissions[first_id], submissions[second_id]

    if not first_sub.can_see_detail(request.user) or not second_sub.can_see_detail(request.user):
        raise PermissionDenied()

    title = _('Comparing submission %(first)s with %(second)s') % {
        'first': first_id,
        'second': second_id,
    }

    return render(request, 'submission/source-diff.html', {
        **submission_navigation(request.GET, second_id),
        'title': title,
        'first_sub': first_sub,
        'second_sub': second_sub,
        'identical': first_sub.source.source == second_sub.source.source,
    })


def case_failed(case):
    return case.status not in ('AC', 'SC', 'AB')


def make_batch(batch, cases):
    result = {'id': batch, 'cases': cases}
    if batch is None:
        return result

    # A short-circuited case can precede the first actual failure.
    status = next((case.status for case in cases if case_failed(case)), None)
    if not status:
        status = next((case.status for case in cases if case.status != 'AC'), 'AC')
    result['points'] = min((case.points for case in cases if case.points is not None), default=0)
    result['total'] = max((case.total for case in cases if case.total is not None), default=0)
    result['status'] = status
    result['long_status'] = Submission.USER_DISPLAY_CODES.get(status, '')
    result['result_class'] = Submission.result_class_from_code(status, result['points'], result['total'])
    return result


def group_test_cases(cases):
    return [make_batch(batch, list(group)) for batch, group in groupby(cases, key=attrgetter('batch'))]


def can_abort_submission(request, submission):
    return request.user.has_perm('judge.abort_any_submission') or (
        submission.rejudged_date is None and request.profile == submission.user and not request.official_contest_mode
    )


@method_decorator(never_cache, name='dispatch')
class SubmissionStatus(SubmissionDetailBase):
    template_name = 'submission/status.html'

    def get_queryset(self):
        return super().get_queryset().select_related('contest', 'contest_object', 'contest__problem')

    def get_context_data(self, **kwargs):
        context = super(SubmissionStatus, self).get_context_data(**kwargs)
        submission = self.object
        context['can_abort'] = can_abort_submission(self.request, submission)

        problem = submission.problem
        if submission.error and submission.status in ('CE', 'D') and not submission.language.file_only:
            issues, incomplete = compiler_issues(
                submission.error, problem.code, submission.language.extension,
                lambda: submission.source.source if hasattr(submission, 'source') else None,
            )
            context['compiler_issues'] = issues
            context['expand_log'] = incomplete or (submission.status == 'CE' and all(item.warning for item in issues))
        can_edit_problem = problem.is_editable_by(self.request.user)
        can_view_cases = (self.request.user.is_superuser or can_edit_problem or
                          problem.testcase_result_visibility_mode == ProblemTestcaseResultAccess.ALL_TEST_CASE)
        can_view_batches = problem.testcase_result_visibility_mode == ProblemTestcaseResultAccess.ONLY_BATCH_RESULT
        context['can_view_testcase_status'] = can_view_cases
        context['can_view_batch_status'] = can_view_batches
        context['can_view_test'] = can_view_cases and problem.is_testcase_accessible_by(self.request.user)
        context['can_rejudge'] = (can_edit_problem and self.request.user.has_perm('judge.rejudge_submission') and
                                  not submission.is_locked)

        cases = []
        if (can_view_cases or can_view_batches) and submission.status not in ('IE', 'CE', 'QU', 'P'):
            queryset = submission.test_cases.order_by('case')
            if not can_view_cases:
                queryset = queryset.only('batch', 'status', 'points', 'total')
            cases = list(queryset)
        context['cases_data'] = get_problem_testcases_data(problem) if cases and context['can_view_test'] else {}
        batches = group_test_cases(cases)
        if not submission.is_graded and batches and batches[-1]['id'] is not None:
            batches[-1]['not_graded'] = True
        context['batches'] = batches if can_view_cases else [batch for batch in batches if batch['id'] is not None]

        # A batch may start with a short-circuited case. Its summary cannot
        # tell us which individual cases the reader should investigate.
        if can_view_cases and submission.status == 'D':
            failed = [case for case in cases if case_failed(case)]
            context['case_count'] = len(cases)
            context['failed_case_ids'] = {case.id for case in failed}
            context['first_failure'] = failed[0] if failed else None

        # Use the same limits for rendering and for invalidating a selected live report.
        feedback_limit = 0
        if can_view_cases and not self.request.in_contest and (
                not submission.contest_object or submission.contest_object.ended):
            feedback_limit = max(0, min(3, len(cases) - 1))
        context['feedback_limit'] = feedback_limit
        context['can_view_feedback'] = context['can_view_test'] or self.request.user.is_superuser or \
            can_edit_problem or problem.allow_view_feedback
        contest_submission = submission.contest_or_none
        context['prefix_length'] = 0
        if contest_submission and context['can_view_test']:
            context['prefix_length'] = contest_submission.problem.output_prefix_override or 0
        if can_view_cases:
            feedback = 'all' if context['can_view_feedback'] else str(feedback_limit)
            tests = str(context['prefix_length']) if context['can_view_test'] else 'hidden'
            context['report_access'] = 'cases:%s:%s' % (feedback, tests)
        else:
            context['report_access'] = 'batches' if can_view_batches else 'summary'
        context['time_limit'] = submission.problem.time_limit
        try:
            lang_limit = submission.problem.language_limits.get(language=submission.language)
        except ObjectDoesNotExist:
            pass
        else:
            context['time_limit'] = lang_limit.time_limit
        return context


class SubmissionTestCaseQuery(SubmissionStatus):
    template_name = 'submission/status-testcases.html'
    show_source_actions = False

    def handle_no_permission(self):
        if self.request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return HttpResponse(status=401)
        return super().handle_no_permission()

    def get(self, request, *args, **kwargs):
        try:
            submission_id = int(request.GET['id'])
        except (KeyError, ValueError):
            return HttpResponseBadRequest()
        if submission_id <= 0:
            return HttpResponseBadRequest()
        self.kwargs[self.pk_url_kwarg] = kwargs[self.pk_url_kwarg] = submission_id
        return super(SubmissionTestCaseQuery, self).get(request, *args, **kwargs)


class SubmissionSourceRaw(SubmissionSource):
    def get(self, request, *args, **kwargs):
        try:
            submission = self.get_object()
            return HttpResponse(submission.source.source, content_type='text/plain')
        except PermissionDenied:
            return HttpResponseNotFound()


class SubmissionSourceDownload(SubmissionDetailBase):
    def get_queryset(self):
        return super().get_queryset().filter(language__file_only=True, source__isnull=False).select_related('source')

    def get(self, request, *args, **kwargs):
        try:
            submission = self.get_object()

            problem_code = submission.problem.code
            user_id = submission.user.user.id
            username = submission.user.user.username
            id = submission.id
            ext = submission.language.extension

            response = HttpResponse()
            response['Content-Type'] = 'application/octet-stream'
            response['Content-Disposition'] = 'attachment; filename=%s_%s_%s.%s' % (problem_code, username, id, ext)

            url_path = submission.source.source
            file_path = default_storage.path(os.path.join(settings.SUBMISSION_FILE_UPLOAD_MEDIA_DIR, problem_code,
                                                          str(user_id), os.path.basename(url_path)))
            add_file_response(request, response, url_path, file_path)

            return response
        except (PermissionDenied, OSError, IOError):
            return HttpResponseNotFound()


@require_POST
def abort_submission(request, submission):
    submission = get_object_or_404(Submission, id=int(submission))
    if not can_abort_submission(request, submission):
        raise PermissionDenied()
    submission.abort()
    return HttpResponseRedirect(reverse('submission_status', args=(submission.id,)))


def filter_submissions_by_visible_problems(queryset, user):
    join_sql_subquery(
        queryset,
        subquery=str(Problem.get_visible_problems(user).only('id').query),
        params=[],
        join_fields=[('problem_id', 'id')],
        alias='visible_problems',
        related_model=Problem,
    )


class SubmissionsListBase(DiggPaginatorMixin, TitleMixin, ListView):
    model = Submission
    chronological = True
    allow_rejudge_all = True
    dynamic_update = False
    update_ids = None
    paginate_by = 50
    show_problem = True
    show_contest_navigation = False
    problem_checked = False
    title = gettext_lazy('All submissions')
    content_title = gettext_lazy('Submissions')
    tab = 'all_submissions_list'
    template_name = 'submission/list.html'
    context_object_name = 'submissions'
    first_page_href = None
    stats_update_interval = 60
    status_labels = {
        'AC': 'AC + PA', 'AC_ONLY': 'AC', 'PENDING': gettext_lazy('Pending'),
        'UNCLASSIFIED': gettext_lazy('Other'),
    }

    @property
    def pending_only(self):
        return bool(self.selected_statuses) and self.selected_statuses.issubset(
            ('PENDING', *Submission.IN_PROGRESS_GRADING_STATUS),
        )

    def get_result_data(self):
        result = self._get_result_data()
        for category in result['categories']:
            category['name'] = _(category['name'])
        return result

    @cached_property
    def live_scope(self):
        # Compare the account and applied filters even when live requests only fetch a few IDs.
        if self.in_contest and self.contest:
            contest_scope = (self.contest.pk, self.contest.can_see_full_submission_list(self.request.user))
        else:
            contest_scope = None
        parts = [
            self.__class__.__name__, self.request.user.pk, self.request.user.is_staff,
            self.request.user.is_superuser, self.can_rejudge_all(), contest_scope,
            str(self.problem.id) if hasattr(self, 'problem') else '',
            str(self.profile.id) if hasattr(self, 'profile') else '',
            str(self.organization.id) if hasattr(self, 'organization') else '',
            sorted(self.selected_languages),
            sorted(self.selected_statuses),
            str(self.selected_organization or ''),
            self.selected_username, self.selected_problem, self.selected_day,
            self.since_start.isoformat() if self.since_start else '',
            timezone.get_current_timezone_name(), self.request.LANGUAGE_CODE,
        ]
        return hashlib.sha256(json.dumps(parts).encode()).hexdigest()

    def _get_result_data(self, queryset=None):
        if queryset is not None:
            return get_result_data(queryset.order_by())
        matches = (self.object_list if hasattr(self, 'object_list') else self.get_queryset()).order_by()
        if any((self.since_start, self.selected_day, self.pending_only, self.selected_username,
                hasattr(self, 'profile'))):
            # Drill-downs from statistics and personal histories need current verdicts.
            return get_result_data(matches)

        # The list query already contains the visible contest and problem IDs. A freeze or
        # change of access can alter these without changing the URL or the viewer's account.
        try:
            query = matches.query.sql_with_params()
        except EmptyResultSet:
            return get_result_data(matches)
        digest = hashlib.sha256(repr(query).encode()).hexdigest()
        cache_key = f'submission_result_data:v4:{digest}'
        result = cache.get(cache_key)
        if result is not None:
            return result

        result = get_result_data(matches)
        cache.set(cache_key, result, self.result_refresh_interval)
        return result

    def access_check(self, request):
        pass

    @cached_property
    def in_contest(self):
        return self.request.in_contest and self.contest is not None

    @cached_property
    def contest(self):
        if self.request.participation:
            return self.request.participation.contest
        if getattr(self.request, 'profile', None) and self.request.profile.current_contest:
            return self.request.profile.current_contest.contest
        return None

    # _get_id_queryset removed — use _get_base_id_queryset instead (was duplicate code)
    # _get_queryset removed — dead code after two-step pagination refactor

    def _get_base_id_queryset(self):
        """Get a lightweight queryset for fetching submission IDs with minimal JOINs."""
        if self.day_error:
            return Submission.objects.none()
        queryset = Submission.objects.order_by('-id')
        if self.update_ids is not None:
            queryset = queryset.filter(pk__in=self.update_ids)
        queryset = visible_submission_list(
            queryset, self.request.user, contest=self.contest if self.in_contest else None,
            problem_checked=self.problem_checked, limit_to_batch=self.update_ids is not None,
        )
        if self.since_start:
            queryset = queryset.filter(date__gte=self.since_start)
        if self.day_bounds:
            queryset = queryset.filter(date__gte=self.day_bounds[0], date__lt=self.day_bounds[1])
        if self.selected_username:
            queryset = queryset.filter(user__user__username__iexact=self.selected_username)
        if self.selected_problem:
            queryset = queryset.filter(problem__code=self.selected_problem)
        if self.selected_languages:
            queryset = queryset.filter(language__in=list(
                Language.objects.filter(key__in=self.selected_languages).values_list('id', flat=True)))
        if self.selected_statuses:
            queryset = queryset.filter(submission_status_filter(self.selected_statuses))
        if self.selected_organization:
            queryset = queryset.filter(user__organizations=self.filtered_organization)

        return queryset

    def get_queryset(self):
        # Return the lightweight ID queryset; actual data fetching happens in paginate_queryset.
        return self._get_base_id_queryset().values_list('id', flat=True)

    def _fetch_full_submissions(self, ids):
        """Fetch full submission data for a list of IDs, maintaining order."""
        queryset = Submission.objects.filter(id__in=ids)
        if self.in_contest:
            use_straight_join(queryset)
        queryset = submission_related(queryset, include_source_id=self.request.user.is_authenticated)
        if self.show_problem:
            queryset = queryset.prefetch_related(Prefetch('problem__translations',
                                                          queryset=ProblemTranslation.objects.filter(
                                                              language=self.request.LANGUAGE_CODE), to_attr='_trans'))
        if not self.in_contest:
            queryset = queryset.select_related('contest_object') \
                .defer('contest_object__description', 'contest_object__summary',
                       'contest_object__access_code', 'contest_object__format_config',
                       'contest_object__problem_label_script', 'contest_object__csv_ranking',
                       'contest_object__ranking_access_code')

        objects = {obj.id: obj for obj in queryset}
        return [objects[i] for i in ids if i in objects]

    def get_my_submissions_page(self):
        return None

    def get_all_submissions_page(self):
        if self.in_contest and self.contest:
            return reverse('contest_all_submissions', kwargs={'contest': self.contest.key})
        return reverse('all_submissions')

    def paginate_queryset(self, queryset, page_size):
        """Override to implement two-step pagination for submissions.

        Step 1: Get submission IDs from the lightweight queryset (fast, uses PRIMARY KEY index).
        Step 2: Fetch full related data for only those IDs.
        """
        paginator, page, object_list, has_other = super().paginate_queryset(queryset, page_size)

        # object_list contains lightweight submission objects (only IDs).
        # Now fetch full data with all relations for these specific IDs.
        ids = [obj.id if hasattr(obj, 'id') else obj for obj in object_list]
        if ids:
            full_submissions = self._fetch_full_submissions(ids)
            # Replace the object_list with fully-loaded submissions
            page.object_list = full_submissions
            object_list = full_submissions

        return paginator, page, object_list, has_other

    def get_searchable_organizations(self):
        return visible_submission_organizations(self.request.user).values_list('pk', 'name')

    def can_rejudge_all(self):
        if not self.allow_rejudge_all or not Submission.can_rejudge_all(self.request.user):
            return False
        if self.in_contest and not self.contest.can_see_full_submission_list(self.request.user):
            return False
        return not hasattr(self, 'problem') or self.problem.is_subs_manageable_by(self.request.user)

    def rejudge_scope(self):
        return [
            (_('Contest'), self.contest.name if self.in_contest else None),
            (_('Organization'), self.organization.name if hasattr(self, 'organization') else None),
            (_('Member organization'), self.filtered_organization.name if self.selected_organization else None),
            (_('Username'), getattr(self, 'username', self.selected_username)),
            (_('Problem code'), self.problem.code if hasattr(self, 'problem') else self.selected_problem),
            (_('Since contest start'), timezone.localtime(self.since_start).isoformat() if self.since_start else None),
            (_('Submission date'), self.day_label),
            (_('Status'), ', '.join(str(self.status_labels.get(key, key)) for key in sorted(self.selected_statuses))),
            (_('Language'), ', '.join(sorted(self.selected_languages))),
        ]

    def get_searchable_status_codes(self):
        hidden_codes = ['SC', 'AC', *Submission.IN_PROGRESS_GRADING_STATUS]
        if not self.request.user.is_superuser and not self.request.user.is_staff:
            hidden_codes += ['IE', 'D']
        choices = [('AC_ONLY', _('Accepted')), ('PA', _('Partial score')), ('PENDING', self.status_labels['PENDING'])]
        if 'UNCLASSIFIED' in self.selected_statuses:
            choices.append(('UNCLASSIFIED', _('Unclassified result')))
        choices.extend(
            (key, value) for key, value in Submission.SEARCHABLE_STATUS
            if key not in hidden_codes or (
                key in self.selected_statuses and key not in Submission.IN_PROGRESS_GRADING_STATUS
            )
        )
        # The menu already has a separate column for the code.
        return [(key, str(name).removesuffix(' (%s)' % ('AC' if key == 'AC_ONLY' else key))) for key, name in choices]

    @cached_property
    def stats_order(self):
        order = self.request.GET.get('stats_order', '')
        if self.since_start and order.removeprefix('-') in ContestStats.all_sorts:
            return order
        return ''

    def contest_stats_url(self):
        if not (self.show_contest_navigation or self.since_start):
            return None
        if not self.contest.can_see_full_submission_list(self.request.user):
            return None
        url = reverse('contest_stats', args=[self.contest.key])
        if self.stats_order:
            url += '?' + urlencode({'order': self.stats_order})
        if self.since_start and self.selected_languages and not self.selected_problem:
            return url + '#language-stats'
        if self.stats_order or (self.since_start and self.selected_problem):
            return url + '#problem-stats'
        return url

    def filter_fields(self, *, mine=False, contest_problem=False, remove=()):
        # Carry only the effective search. Page numbers and review actions belong to the old view.
        optional = [
            ('username', '' if mine else self.selected_username),
            ('problem', self.problem.code if contest_problem else self.selected_problem),
            ('organization', self.selected_organization),
            ('since', 'start' if self.since_start else ''),
            ('date', self.selected_day),
        ]
        params = [pair for pair in optional if pair[1]]
        if self.stats_order and ('since', 'start') not in remove:
            params.append(('stats_order', self.stats_order))
        params.extend(('status', code) for code in sorted(self.selected_statuses))
        params.extend(('language', key) for key in sorted(self.selected_languages))
        return [pair for pair in params if pair not in remove]

    def filter_url(self, path, **options):
        if not path:
            return None
        query = urlencode(self.filter_fields(**options))
        return path + '?' + query if query else path

    def navigation_fields(self, filters):
        if self.dynamic_update and self.request.GET.getlist('paused') == ['1']:
            return [*filters, ('paused', '1')]
        return filters

    def submission_query(self, page):
        path = list_path(self.request.resolver_match, page)
        return '?' + urlencode([('list', path), *self.navigation_fields(self.filter_fields())], safe='/')

    def active_choices(self, context):
        if self.since_start:
            yield _('Since contest start'), _('Submission date'), self.filter_url('.', remove={('since', 'start')})
        if self.day_label:
            yield self.day_label, _('Submission date'), self.filter_url('.', remove={('date', self.selected_day)})
        for code, name in context['all_statuses']:
            if code in self.selected_statuses:
                yield self.status_labels.get(code, code), name, self.filter_url('.', remove={('status', code)})
        for key, name in context['all_languages']:
            if key in self.selected_languages:
                yield name, _('Language'), self.filter_url('.', remove={('language', key)})
        if self.selected_organization:
            yield self.filtered_organization.name, _('Organization'), self.filter_url(
                '.', remove={('organization', self.selected_organization)},
            )
        for field, values in context['unavailable_filters'].items():
            if not values:
                continue
            if field == 'status':
                progress_values = set(values).intersection(Submission.IN_PROGRESS_GRADING_STATUS)
                for key in sorted(progress_values):
                    yield self.status_labels['PENDING'], _('Status'), self.filter_url('.', remove={(field, key)})
                values = set(values).difference(progress_values)
            if values:
                label = _('Unknown status') if field == 'status' else _('Unknown language')
                yield label, '', self.filter_url('.', remove={(field, key) for key in values})

    def get_context_data(self, **kwargs):
        context = super(SubmissionsListBase, self).get_context_data(**kwargs)
        context.update(submission_row_context(self.request))
        context['submission_query'] = self.submission_query(context['page_obj'].number)
        context['return_id'] = return_id(self.request.GET)
        context['missing_submission'] = context['return_id'] and not any(
            row.pk == context['return_id'] for row in context['submissions']
        )
        context['dynamic_update'] = self.dynamic_update and context['page_obj'].number == 1 and not self.day_error
        if context['dynamic_update']:
            context['live_scope'] = self.live_scope
        context['dynamic_contest_id'] = self.contest.id if (self.in_contest and self.contest) else None
        context['show_problem'] = self.show_problem
        context['show_username_filter'] = not hasattr(self, 'profile')
        context['selected_username'] = self.selected_username
        context['selected_problem'] = self.selected_problem
        context['contest_start'] = self.contest.start_time if self.in_contest else None
        context['since_start'] = self.since_start
        context['stats_order'] = self.stats_order
        context['contest_stats_url'] = self.contest_stats_url()
        if self.show_contest_navigation:
            context['feed_contest'] = self.contest
        context['selected_day'] = self.selected_day
        context['day_error'] = self.day_error
        context['filtered'] = self.has_filters
        if not self.pending_only and self.can_rejudge_all() and (context['submissions'] or context['dynamic_update']):
            context['rejudge_url'] = '?' + urlencode([*list_filters(self.request.GET), ('rejudge', 'all')])
        context['submission_timezone'] = timezone.get_current_timezone_name()
        context['submission_now'] = self.day_bounds[0] if self.day_bounds else timezone.now()

        # A visible match lets the event stream discard unrelated IDs before fetching a row.
        if context['submissions']:
            first = context['submissions'][0]
            if self.selected_username:
                context['dynamic_user_id'] = first.user_id
            if self.selected_problem:
                context['dynamic_problem_id'] = first.problem_id
        context['all_languages'] = Language.objects.all().values_list('key', 'name')
        context['selected_languages'] = self.selected_languages

        context['all_statuses'] = self.get_searchable_status_codes()
        context['status_labels'] = self.status_labels
        context['selected_statuses'] = self.selected_statuses

        context['all_organizations'] = self.get_searchable_organizations()
        context['selected_organization'] = self.selected_organization
        # Old shared links can refer to removed options. Keep their scope until explicitly removed.
        context['unavailable_filters'] = {
            'status': sorted(self.selected_statuses.difference(dict(context['all_statuses']))),
            'language': sorted(self.selected_languages.difference(dict(context['all_languages']))),
        }
        context['active_choices'] = list(self.active_choices(context))

        context['results'] = self.get_result_data()

        context.update(self.pagination_links())
        context['my_submissions_link'] = self.filter_url(self.get_my_submissions_page(), mine=True)
        context['all_submissions_link'] = self.filter_url(
            self.get_all_submissions_page(), contest_problem=self.in_contest and hasattr(self, 'problem'),
        )
        context['tab'] = self.tab
        context['stats_update_interval'] = self.result_refresh_interval
        return context

    @property
    def result_refresh_interval(self):
        if self.pending_only:
            return 5
        # The hour-long site aggregate is too stale for a filtered list.
        return 60 if self.has_filters or self.in_contest else self.stats_update_interval

    def pagination_links(self):
        query = self.navigation_fields(list_filters(self.request.GET))
        suffix = '?' + urlencode(query) if query else ''
        return {'page_suffix': suffix, 'first_page_href': (self.first_page_href or '.') + suffix}

    def live_updates(self, request):
        request.no_profile_update = True
        page = self.kwargs.get(self.page_kwarg) or request.GET.get(self.page_kwarg) or 1
        if not self.dynamic_update or self.day_error or str(page) != '1':
            return HttpResponseBadRequest()

        updates = request.GET['updates']
        data = {'scope': self.live_scope}
        headers = {'Cache-Control': 'private, no-store'}
        if updates == 'stats':
            return JsonResponse({**data, 'results': self.get_result_data()}, headers=headers)
        if updates == 'page':
            self.object_list = self.get_queryset()
            _, page, submissions, has_other = self.paginate_queryset(self.object_list, self.paginate_by)
            data['pagination'] = render_to_string('list-pages.html', {
                'page_obj': page, **self.pagination_links(),
            }) if has_other else ''
        else:
            ids = updates.split(',')
            if len(ids) > self.paginate_by or not all(
                0 < len(pk) <= 16 and pk.isascii() and pk.isdecimal() and pk[0] != '0' for pk in ids
            ):
                return HttpResponseBadRequest()
            # Event IDs are hints. Apply the exact same permissions and filters as the list.
            self.update_ids = [int(pk) for pk in ids]
            submissions = self._fetch_full_submissions(list(self.get_queryset()))
        data['ids'] = [str(submission.pk) for submission in submissions]
        data['rows'] = render_to_string('submission/rows.html', {
            **submission_row_context(request), 'submissions': submissions, 'show_problem': self.show_problem,
            'submission_query': self.submission_query(1),
            'dynamic_contest_id': self.contest.id if self.in_contest else None,
        }, request=request)
        return JsonResponse(data, headers=headers)

    @property
    def has_filters(self):
        return any((self.selected_username, self.selected_problem, self.selected_languages,
                    self.selected_statuses, self.selected_organization, self.selected_day, self.since_start))

    @property
    def day_label(self):
        if self.day_error:
            return _('Invalid date')
        if self.day_bounds:
            return '%s · %s' % (self.selected_day, timezone.get_current_timezone_name())

    def dispatch(self, request, *args, **kwargs):
        check = self.access_check(request)
        if check is not None:
            return check

        # A user or problem fixed by the route always takes precedence.
        self.selected_username = '' if hasattr(self, 'profile') else request.GET.get('username', '').strip()
        self.selected_problem = request.GET.get('problem', '').strip().lower() if self.show_problem else ''
        self.selected_languages = set(request.GET.getlist('language'))
        self.selected_statuses = set(request.GET.getlist('status'))
        self.since_start = None
        if 'since' in request.GET:
            if not self.in_contest or request.GET.getlist('since') != ['start']:
                return generic_message(request, _('Invalid date'),
                                       _('Choose a valid contest start filter.'), status=400)
            self.since_start = self.contest.start_time
        days = request.GET.getlist('date')
        self.selected_day = 'invalid' if len(days) > 1 else request.GET.get('date', '')
        self.day_bounds = None
        self.day_error = False
        if self.selected_day:
            try:
                self.day_bounds = local_day_bounds(self.selected_day)
            except (ValueError, OverflowError):
                self.day_error = True
        self.selected_organization = None if hasattr(self, 'organization') else request.GET.get('organization')
        if self.selected_organization:
            try:
                self.selected_organization = int(self.selected_organization)
            except ValueError:
                raise Http404()
            if self.selected_organization <= 0:
                raise Http404()
            # Validate membership even on statistics cache hits.
            organizations = visible_submission_organizations(request.user)
            self.filtered_organization = get_object_or_404(organizations, pk=self.selected_organization)

        return super().dispatch(request, *args, **kwargs)

    def review_rejudge(self, request):
        if not self.can_rejudge_all():
            raise PermissionDenied()
        if self.day_error:
            return HttpResponseBadRequest()
        scope = {}
        if self.in_contest:
            scope['contest_id'] = self.contest.pk
        if hasattr(self, 'organization'):
            scope['organization_id'] = self.organization.pk
        if self.selected_organization:
            scope['member_organization_id'] = self.selected_organization
        return review_rejudge(request, self.get_queryset(), self.rejudge_scope(), scope)

    def post(self, request, *args, **kwargs):
        if request.GET.get('rejudge') != 'all':
            return self.http_method_not_allowed(request, *args, **kwargs)
        return self.review_rejudge(request)

    def relocate_row(self, row, response=None):
        # Reuse ListView's permission-filtered queryset. A valid page with the row costs no extra queries.
        current = response.context_data['page_obj'].number if response else None
        destination = current or 1
        # A busy feed can move the same row again between the count and the redirect.
        # Locate it once. If the new page itself vanishes, recover on the first page.
        if self.chronological and 'relocated' not in self.request.GET and self.object_list.filter(pk=row).exists():
            destination = self.object_list.filter(pk__gt=row).count() // self.paginate_by + 1
        if destination == current:
            return response
        path = list_path(self.request.resolver_match, destination)
        paused = self.request.GET.getlist('paused') == ['1']
        return HttpResponseRedirect(return_url(path, [*self.filter_fields(), ('relocated', '1')], row, paused))

    def get(self, request, *args, **kwargs):
        if request.GET.get('rejudge') == 'all':
            return self.review_rejudge(request)
        if 'updates' in request.GET:
            return self.live_updates(request)
        if 'results' in request.GET:
            return JsonResponse(self.get_result_data())

        try:
            response = super().get(request, *args, **kwargs)
        except Http404 as error:
            # The last page can disappear when an attempt leaves the filter. Keep access errors intact.
            row = return_id(request.GET)
            if not row or not isinstance(error.__context__, EmptyPage):
                raise
            return self.relocate_row(row)
        if response.context_data['missing_submission']:
            return self.relocate_row(response.context_data['return_id'], response)
        return response


class UserMixin(object):
    def dispatch(self, request, *args, **kwargs):
        if 'user' not in kwargs:
            raise ImproperlyConfigured('Must pass a user')
        self.profile = get_object_or_404(Profile.objects.select_related('user', 'display_badge'),
                                         user__username=kwargs['user'])
        return super().dispatch(request, *args, **kwargs)


class ConditionalUserTabMixin(object):
    @cached_property
    def is_own(self):
        return self.request.user.is_authenticated and self.request.profile == self.profile

    def get_context_data(self, **kwargs):
        context = super(ConditionalUserTabMixin, self).get_context_data(**kwargs)
        if self.is_own:
            context['tab'] = 'my_submissions_tab'
        else:
            context['tab'] = 'user_submissions_tab'
            context['tab_username'] = self.profile.display_name
        return context


class AllUserSubmissions(ConditionalUserTabMixin, UserMixin, SubmissionsListBase):
    dynamic_update = True

    def _get_base_id_queryset(self):
        return super(AllUserSubmissions, self)._get_base_id_queryset().filter(user_id=self.profile.id)

    def get_queryset(self):
        return self._get_base_id_queryset().values_list('id', flat=True)

    def get_title(self):
        if self.is_own:
            return _('All my submissions')
        return _('All submissions by %s') % self.profile.display_name

    def get_content_title(self):
        if self.is_own:
            return _('All my submissions')
        return mark_safe(escape(_('All submissions by %s')) % link_user(self.profile))

    def get_my_submissions_page(self):
        if self.request.user.is_authenticated:
            return reverse('all_user_submissions', kwargs={'user': self.request.user.username})

    def get_context_data(self, **kwargs):
        context = super(AllUserSubmissions, self).get_context_data(**kwargs)
        context['dynamic_user_id'] = self.profile.id
        return context


class ProblemSubmissionsBase(SubmissionsListBase):
    # access_check verifies the fixed problem before building the list.
    problem_checked = True
    show_problem = False
    dynamic_update = True
    check_contest_in_access_check = True

    @cached_property
    def in_contest(self):
        if not self.contest:
            return False
        if super(ProblemSubmissionsBase, self).in_contest:
            return True
        # return true if user is accessing a problem inside a contest
        return self.contest.problems.filter(id=self.problem.id).exists()

    def get_queryset(self):
        if self.in_contest and not self.contest.contest_problems.filter(problem_id=self.problem.id).exists():
            raise Http404()
        return self._get_base_id_queryset().values_list('id', flat=True)

    def _get_base_id_queryset(self):
        queryset = super(ProblemSubmissionsBase, self)._get_base_id_queryset()
        if self.in_contest and not self.contest.contest_problems.filter(problem_id=self.problem.id).exists():
            raise Http404()
        return queryset.filter(problem_id=self.problem.id)

    def get_title(self):
        return _('All submissions for %s') % self.problem_name

    def get_content_title(self):
        return mark_safe(escape(_('All submissions for %s')) % (
            format_html('<a href="{1}">{0}</a>', self.problem_name,
                        reverse('problem_detail', args=[self.problem.code])),
        ))

    def access_check_contest(self, request):
        if self.in_contest and not self.contest.can_see_own_scoreboard(request.user):
            raise Http404()

    def access_check(self, request):
        # FIXME: This should be rolled into the `is_accessible_by` check when implementing #1509
        if self.in_contest and request.user.is_authenticated and request.profile.id in self.contest.editor_ids:
            return

        if not self.in_contest and not self.problem.is_accessible_by(request.user):
            raise Http404()

        if self.check_contest_in_access_check:
            self.access_check_contest(request)

    def dispatch(self, request, *args, **kwargs):
        if 'problem' not in kwargs:
            raise ImproperlyConfigured('Must pass a problem')
        self.problem = get_object_or_404(Problem, code=kwargs['problem'])
        self.problem_name = self.problem.translated_name(self.request.LANGUAGE_CODE)
        return super().dispatch(request, *args, **kwargs)

    def get_all_submissions_page(self):
        if self.in_contest and self.contest:
            return reverse('contest_all_submissions', kwargs={'contest': self.contest.key})
        return reverse('chronological_submissions', kwargs={'problem': self.problem.code})

    def get_context_data(self, **kwargs):
        context = super(ProblemSubmissionsBase, self).get_context_data(**kwargs)
        if self.dynamic_update:
            context['dynamic_problem_id'] = self.problem.id
        if self.in_contest and self.contest:
            best = reverse('contest_ranked_submissions', kwargs={'problem': self.problem.code,
                                                                 'contest': self.contest.key})
        else:
            best = reverse('ranked_submissions', kwargs={'problem': self.problem.code})
        context['best_submissions_link'] = self.filter_url(best)
        return context


class ProblemSubmissions(ProblemSubmissionsBase):
    def get_my_submissions_page(self):
        if self.request.user.is_authenticated:
            if self.in_contest and self.contest:
                return reverse('contest_user_submissions', kwargs={'problem': self.problem.code,
                                                                   'user': self.request.user.username,
                                                                   'contest': self.contest.key})
            return reverse('user_submissions', kwargs={'problem': self.problem.code,
                                                       'user': self.request.user.username})


class UserProblemSubmissions(ConditionalUserTabMixin, UserMixin, ProblemSubmissions):
    check_contest_in_access_check = False

    def access_check(self, request):
        super(UserProblemSubmissions, self).access_check(request)

        if not self.is_own:
            self.access_check_contest(request)

    def _get_base_id_queryset(self):
        return super(UserProblemSubmissions, self)._get_base_id_queryset().filter(user_id=self.profile.id)

    def get_title(self):
        if self.is_own:
            return _('My submissions for %(problem)s') % {'problem': self.problem_name}
        return _("%(user)s's submissions for %(problem)s") % {
            'user': self.profile.display_name, 'problem': self.problem_name,
        }

    def get_content_title(self):
        if self.request.user.is_authenticated and self.request.profile == self.profile:
            return mark_safe(escape(_('My submissions for %(problem)s')) % {
                'problem': format_html('<a href="{1}">{0}</a>', self.problem_name,
                                       reverse('problem_detail', args=[self.problem.code])),
            })
        return mark_safe(escape(_("%(user)s's submissions for %(problem)s")) % {
            'user': link_user(self.profile),
            'problem': format_html('<a href="{1}">{0}</a>', self.problem_name,
                                   reverse('problem_detail', args=[self.problem.code])),
        })

    def get_context_data(self, **kwargs):
        context = super(UserProblemSubmissions, self).get_context_data(**kwargs)
        context['dynamic_user_id'] = self.profile.id
        return context


def single_submission(request):
    request.no_profile_update = True
    try:
        submission_id = int(request.GET['id'])
        show_problem = int(request.GET.get('show_problem', '1'))
    except (KeyError, ValueError):
        return HttpResponseBadRequest()
    if submission_id <= 0:
        return HttpResponseBadRequest()

    authenticated = request.user.is_authenticated
    submission = get_object_or_404(
        submission_related(Submission.objects.all(), include_source_id=authenticated).select_related('contest_object'),
        id=submission_id,
    )
    if not submission.problem.is_accessible_by(request.user):
        raise Http404()
    if submission.contest_object is not None:
        is_own = authenticated and request.profile.id == submission.user_id
        if not (
            is_own or
            request.user.is_staff or
            request.user.has_perm('judge.view_all_submission') or
            (
                submission.contest_object.is_accessible_by(request.user) and
                submission.contest_object.can_see_full_submission_list(request.user)
            )
        ):
            raise Http404()

    return render(request, 'submission/row.html', {
        **submission_row_context(request),
        'submission_query': '',
        'submission': submission,
        'show_problem': show_problem,
        'problem_name': show_problem and submission.problem.translated_name(request.LANGUAGE_CODE),
    })


class AllSubmissions(InfinitePaginationMixin, SubmissionsListBase):
    dynamic_update = True
    stats_update_interval = 3600

    @property
    def use_infinite_pagination(self):
        return not self.in_contest

    def get_my_submissions_page(self):
        if self.request.user.is_authenticated:
            return reverse('all_user_submissions', kwargs={'user': self.request.user.username})

    def paginate_queryset(self, queryset, page_size):
        paginator, page, object_list, has_other = super().paginate_queryset(queryset, page_size)
        # InfinitePaginationMixin bypasses SubmissionsListBase.paginate_queryset
        # when in infinite mode, so object_list may contain raw IDs (integers)
        # instead of full Submission objects. Convert them here.
        if object_list and not isinstance(object_list[0], Submission):
            ids = list(object_list)
            if ids:
                full_submissions = self._fetch_full_submissions(ids)
                page.object_list = full_submissions
                object_list = full_submissions
        return paginator, page, object_list, has_other

    def get_context_data(self, **kwargs):
        context = super(AllSubmissions, self).get_context_data(**kwargs)
        context['site_wide_results'] = self.site_wide_results
        return context

    @property
    def site_wide_results(self):
        return not (self.in_contest or self.has_filters)

    def _get_result_data(self, queryset=None):
        if queryset is not None or not self.site_wide_results:
            return super(AllSubmissions, self)._get_result_data(queryset)

        key = 'global_submission_result_data:v2'
        result = cache.get(key)
        if result:
            return result
        result = super(AllSubmissions, self)._get_result_data(Submission.objects.all())
        cache.set(key, result, self.stats_update_interval)
        return result


class ForceContestMixin(object):
    @property
    def in_contest(self):
        return True

    @property
    def contest(self):
        return self._contest

    def access_check(self, request):
        super(ForceContestMixin, self).access_check(request)

        if not self.contest.is_accessible_by(request.user):
            raise Http404()

        if request.user.is_authenticated and (
            request.user.has_perm('judge.see_private_contest') or
            request.user.has_perm('judge.edit_all_contest') or
            request.profile.id in self.contest.editor_ids or
            request.profile.id in self.contest.tester_ids or
            self.contest.view_contest_scoreboard.filter(id=request.profile.id).exists()
        ):
            return

        if not request.user.has_perm('judge.see_private_contest'):
            if not self.contest.is_visible:
                raise Http404()
            if self.contest.start_time is not None and self.contest.start_time > timezone.now():
                raise Http404()

    def get_problem_number(self, problem):
        return self.contest.contest_problems.select_related('problem').get(problem=problem).order

    def get_problem_label(self, problem):
        return self.contest.get_label_for_problem(self.get_problem_number(problem) - 1)

    def dispatch(self, request, *args, **kwargs):
        if 'contest' not in kwargs:
            raise ImproperlyConfigured('Must pass a contest')
        self._contest = get_object_or_404(Contest, key=kwargs['contest'])
        return super().dispatch(request, *args, **kwargs)


class AllContestSubmissions(ForceContestMixin, AllSubmissions):
    show_contest_navigation = True

    def get_title(self):
        return '%s · %s' % (self.contest.name, _('Submissions'))

    def get_my_submissions_page(self):
        if self.request.user.is_authenticated:
            return reverse('contest_all_user_submissions', kwargs={'user': self.request.user.username,
                                                                   'contest': self.contest.key})


class UserAllContestSubmissions(ForceContestMixin, AllUserSubmissions):
    def get_title(self):
        if self.is_own:
            return _('My submissions in %(contest)s') % {'contest': self.contest.name}
        return _("%(user)s's submissions in %(contest)s") % {
            'user': self.profile.display_name,
            'contest': self.contest.name,
        }

    def get_my_submissions_page(self):
        if self.request.user.is_authenticated:
            return reverse('contest_all_user_submissions', kwargs={'user': self.request.user.username,
                                                                   'contest': self.contest.key})

    def access_check(self, request):
        super().access_check(request)
        if not self.is_own and not self.contest.can_see_full_submission_list(self.request.user):
            raise Http404()

    def get_content_title(self):
        if self.is_own:
            return mark_safe(escape(_('My submissions in %(contest)s')) % {
                'contest': format_html('<a href="{1}">{0}</a>', self.contest.name,
                                       reverse('contest_view', args=[self.contest.key])),
            })
        return mark_safe(escape(_("%(user)s's submissions in %(contest)s")) % {
            'user': link_user(self.profile),
            'contest': format_html('<a href="{1}">{0}</a>', self.contest.name,
                                   reverse('contest_view', args=[self.contest.key])),
        })

    def get_queryset(self):
        queryset = super().get_queryset()
        # FIXME: fix this line of code when #1509 is implemented
        if not self.in_contest:
            filter_submissions_by_visible_problems(queryset, self.request.user)
        return queryset


class UserContestSubmissions(ForceContestMixin, UserProblemSubmissions):
    def get_title(self):
        if self.problem.is_accessible_by(self.request.user):
            return _("{user}'s submissions for {problem} in {contest}").format(
                user=self.profile.display_name,
                problem=self.problem_name,
                contest=self.contest.name,
            )
        return _("{user}'s submissions for problem {number} in {contest}").format(
            user=self.profile.display_name,
            number=self.get_problem_label(self.problem),
            contest=self.contest.name,
        )

    def access_check(self, request):
        super(UserContestSubmissions, self).access_check(request)
        if not self.is_own and not self.contest.can_see_full_submission_list(self.request.user):
            raise Http404()
        if not self.contest.users.filter(user_id=self.profile.id).exists():
            raise Http404()

    def get_content_title(self):
        if self.problem.is_accessible_by(self.request.user):
            return mark_safe(escape(_("{user}'s submissions for {problem} in {contest}")).format(
                user=link_user(self.profile),
                problem=format_html('<a href="{1}">{0}</a>', self.problem_name,
                                    reverse('problem_detail', args=[self.problem.code])),
                contest=format_html('<a href="{1}">{0}</a>', self.contest.name,
                                    reverse('contest_view', args=[self.contest.key])),
            ))
        return mark_safe(escape(_("{user}'s submissions for problem {label} in {contest}")).format(
            user=link_user(self.profile),
            label=self.get_problem_label(self.problem),
            contest=format_html('<a href="{1}">{0}</a>', self.contest.name,
                                reverse('contest_view', args=[self.contest.key])),
        ))
