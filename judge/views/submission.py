import hashlib
import json
import os
from collections import namedtuple
from itertools import groupby
from operator import attrgetter

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured, ObjectDoesNotExist, PermissionDenied
from django.core.files.storage import default_storage
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.http import Http404, HttpResponse, HttpResponseBadRequest, HttpResponseNotFound, HttpResponseRedirect, \
    JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import DetailView, ListView

from judge.highlight_code import highlight_code
from judge.models import Contest, Language, Organization, Problem, ProblemTranslation, Profile, Submission
from judge.models.problem import ProblemTestcaseResultAccess, SubmissionSourceAccess
from judge.models.submission import SubmissionSource as SourceRecord
from judge.utils.infinite_paginator import InfinitePaginationMixin
from judge.utils.lazy import memo_lazy
from judge.utils.problem_data import get_problem_testcases_data
from judge.utils.problems import get_result_data, user_completed_ids, user_editable_ids, user_tester_ids
from judge.utils.raw_sql import join_sql_subquery, use_straight_join
from judge.utils.views import DiggPaginatorMixin, TitleMixin, add_file_response, generic_message


def submission_related(queryset):
    return queryset.select_related('user__user', 'user__display_badge', 'problem', 'language') \
        .only('id', 'user__user__username', 'user__display_rank', 'user__rating', 'problem__name', 'problem__code',
              'problem__is_public', 'language__short_name', 'language__key', 'language__file_only', 'date', 'time',
              'memory', 'points', 'result', 'status', 'case_points', 'case_total', 'current_testcase', 'contest_object',
              'locked_after', 'problem__submission_source_visibility_mode', 'problem__testcase_result_visibility_mode',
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
    def get_queryset(self):
        return super().get_queryset().select_related(
            'problem', 'language', 'judged_on', 'user__user', 'user__display_badge',
        )

    def get_object(self, queryset=None):
        submission = super(SubmissionDetailBase, self).get_object(queryset)
        if not submission.can_see_detail(self.request.user):
            raise SubmissionPermissionDenied(submission)
        return submission

    def get(self, request, *args, **kwargs):
        try:
            return super().get(request, *args, **kwargs)
        except SubmissionPermissionDenied as e:
            return self.no_permission(e.submission)

    @cached_property
    def previous_source_id(self):
        submission = self.object
        if submission.user_id != self.request.user.profile.id or submission.language.file_only:
            return None

        return Submission.objects.filter(
            Q(date__lt=submission.date) | Q(date=submission.date, pk__lt=submission.pk),
            problem_id=submission.problem_id, user_id=submission.user_id, language__file_only=False,
            source__isnull=False,
        ).order_by('-date', '-pk').values_list('pk', flat=True).first()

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
            'user': format_html('<a href="{0}">{1}</a>',
                                reverse('user_page', args=[submission.user.user.username]),
                                submission.user.display_name),
        })


class SubmissionSource(SubmissionDetailBase):
    template_name = 'submission/source.html'

    def get_queryset(self):
        return super().get_queryset().select_related('source')

    def get_object(self, queryset=None):
        submission = super().get_object(queryset)
        if submission.language.file_only and not self.request.user.is_superuser:
            raise SubmissionSourcePermissionDenied()
        if not hasattr(submission, 'source'):
            raise Http404()
        return submission

    def get_context_data(self, **kwargs):
        context = super(SubmissionSource, self).get_context_data(**kwargs)
        submission = self.object
        context['raw_source'] = submission.source.source.rstrip('\n')
        context['highlighted_source'] = highlight_code(submission.source.source, submission.language.pygments)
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
    if 'first_id' not in request.GET or 'second_id' not in request.GET:
        raise Http404()

    try:
        first_id = int(request.GET['first_id'])
        second_id = int(request.GET['second_id'])
    except ValueError:
        raise Http404()

    comparable = Submission.objects.filter(language__file_only=False).select_related('problem', 'source')
    first_sub = get_object_or_404(comparable, pk=first_id)
    second_sub = get_object_or_404(comparable, pk=second_id)

    if not first_sub.can_see_detail(request.user) or not second_sub.can_see_detail(request.user):
        raise PermissionDenied()

    if not hasattr(first_sub, 'source') or not hasattr(second_sub, 'source'):
        raise Http404()

    title = _('Comparing submission %(first)s with %(second)s') % {
        'first': first_id,
        'second': second_id,
    }

    content_title = mark_safe(escape(_('Comparing submission %(first)s with %(second)s')) % {
        'first': format_html('<a href="{0}">{1}</a>', reverse('submission_source', args=[first_id]), first_id),
        'second': format_html('<a href="{0}">{1}</a>', reverse('submission_source', args=[second_id]), second_id),
    })

    return render(request, 'submission/source-diff.html', {
        'title': title,
        'content_title': content_title,
        'sources': (first_sub.source.source, second_sub.source.source),
    })


def make_batch(batch, cases, statuses=None):
    result = {'id': batch, 'cases': cases}
    if batch:
        points = [case.points for case in cases if case.points is not None]
        totals = [case.total for case in cases if case.total is not None]
        result['points'] = min(points) if points else 0
        result['total'] = max(totals) if totals else 0
        result['status'] = statuses[0].status if statuses else None
        if result['status']:
            result['long_status'] = Submission.USER_DISPLAY_CODES.get(result['status'], '')
            result['result_class'] = Submission.result_class_from_code(
                result['status'], result['points'], result['total'],
            )
    return result


TestCase = namedtuple('TestCase', 'id status batch num_combined')


def get_statuses(batch, cases):
    cases = [TestCase(id=case.id, status=case.status, batch=batch, num_combined=1) for case in cases]
    if batch:
        # Get the first non-AC case if it exists.
        return [next((case for case in cases if case.status != 'AC'), cases[0])]
    else:
        return cases


def combine_statuses(status_cases, submission):
    ret = []
    # If the submission is not graded and the final case is a batch,
    # we don't actually know if it is completed or not, so just remove it.
    if not submission.is_graded and len(status_cases) > 0 and status_cases[-1].batch is not None:
        status_cases.pop()

    for key, group in groupby(status_cases, key=attrgetter('status')):
        group = list(group)
        if len(group) > 10:
            # Grab the first case's id so the user can jump to that case, and combine the rest.
            ret.append(TestCase(id=group[0].id, status=key, batch=None, num_combined=len(group)))
        else:
            ret.extend(group)
    return ret


def group_test_cases(cases):
    result = []
    status = []
    buf = []
    last = None
    test_case_count = 0
    for case in cases:
        # Don't use test_case_count = len(cases) because cases is a queryset
        # `cases` is not a list.
        test_case_count += 1
        if case.batch != last and buf:
            statuses = get_statuses(last, buf)
            result.append(make_batch(last, buf, statuses))
            status.extend(statuses)
            buf = []
        buf.append(case)
        last = case.batch
    if buf:
        statuses = get_statuses(last, buf)
        result.append(make_batch(last, buf, statuses))
        status.extend(statuses)
    return result, status, test_case_count


class SubmissionStatus(SubmissionDetailBase):
    template_name = 'submission/status.html'

    def get_queryset(self):
        return super().get_queryset().select_related('contest', 'contest_object', 'contest__problem').annotate(
            has_source=Exists(SourceRecord.objects.filter(submission_id=OuterRef('pk'))),
        )

    def get_context_data(self, **kwargs):
        context = super(SubmissionStatus, self).get_context_data(**kwargs)
        submission = self.object

        context['batches'], statuses, test_case_count = group_test_cases(submission.test_cases.order_by('case'))

        context['feedback_limit'] = min(3, test_case_count - 1)
        # In case the submission is in an on-going contest, we don't want to show any feedback.
        # However, this can be override by setting `submission.problem.allow_view_feedback`.
        if submission.contest_object and not submission.contest_object.ended:
            context['feedback_limit'] = 0

        # copy from combine_statuses
        if not submission.is_graded and len(statuses) > 0 and statuses[-1].batch is not None:
            context['batches'][-1]['not_graded'] = True

        context['statuses'] = combine_statuses(statuses, submission)
        context['can_view_test'] = submission.problem.is_testcase_accessible_by(self.request.user)
        if context['can_view_test']:
            context['cases_data'] = get_problem_testcases_data(submission.problem)
        else:
            context['cases_data'] = {}

        can_edit_problem = submission.problem.is_editable_by(self.request.user)
        context['can_view_testcase_status'] = self.request.user.is_superuser or can_edit_problem or \
            submission.problem.testcase_result_visibility_mode == ProblemTestcaseResultAccess.ALL_TEST_CASE
        context['can_view_batch_status'] = submission.problem.testcase_result_visibility_mode \
            == ProblemTestcaseResultAccess.ONLY_BATCH_RESULT

        context['can_view_feedback'] = self.request.user.is_superuser or can_edit_problem or \
            submission.problem.allow_view_feedback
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
    def get(self, request, *args, **kwargs):
        try:
            submission = self.get_object()
            if not submission.language.file_only or not hasattr(submission, 'source'):
                return HttpResponseNotFound()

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
    if (not request.user.has_perm('judge.abort_any_submission') and
       (submission.rejudged_date is not None or request.profile != submission.user or request.official_contest_mode)):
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


def get_visible_submission_contest_ids(user):
    """Return IDs of contests whose submissions may be shown to `user` in submission lists."""
    now = timezone.now()
    contests = Contest.get_visible_contests(user)

    non_editor_filter = (
        ~Q(scoreboard_visibility=Contest.SCOREBOARD_HIDDEN) & (
            Q(end_time__lt=now) |
            Q(scoreboard_visibility=Contest.SCOREBOARD_VISIBLE, show_submission_list=True, start_time__lte=now)
        )
    )
    if user.is_authenticated:
        editor_ids = set(
            Contest.objects.filter(Q(authors=user.profile) | Q(curators=user.profile)).values_list('id', flat=True),
        )
        scoreboard_viewer_filter = (
            Q(view_contest_scoreboard=user.profile) &
            (Q(end_time__lt=now) | Q(show_submission_list=True, start_time__lte=now))
        )
        candidate_contests = contests.filter(non_editor_filter | scoreboard_viewer_filter | Q(id__in=editor_ids))
    else:
        editor_ids = set()
        candidate_contests = contests.filter(non_editor_filter)

    visible_ids = []
    for contest in candidate_contests.only('id', 'end_time', 'frozen_last_minutes', 'format_name', 'format_config'):
        if contest.id in editor_ids or not contest.is_frozen:
            visible_ids.append(contest.id)
    return visible_ids


def _get_visible_problem_filter(user):
    """Return a Q filter for visible problems, used in the fast two-step query."""
    if (user.is_superuser or user.has_perm('judge.see_private_problem') or
            (user.has_perm('judge.edit_own_problem') and user.has_perm('judge.edit_all_problem'))):
        return Q()
    ids = list(Problem.get_visible_problems(user).values_list('id', flat=True).distinct())
    return Q(problem_id__in=ids)


class SubmissionsListBase(DiggPaginatorMixin, TitleMixin, ListView):
    model = Submission
    paginate_by = 50
    show_problem = True
    title = gettext_lazy('All submissions')
    content_title = gettext_lazy('All submissions')
    tab = 'all_submissions_list'
    template_name = 'submission/list.html'
    context_object_name = 'submissions'
    first_page_href = None
    stats_update_interval = 60

    def get_result_data(self):
        result = self._get_result_data()
        for category in result['categories']:
            category['name'] = _(category['name'])
        return result

    def _get_result_data_cache_key(self):
        if self.in_contest and self.contest:
            can_see_full = self.contest.can_see_full_submission_list(self.request.user)
            user_scope = 'contest_full' if can_see_full else (
                f'u:{self.request.profile.id}' if getattr(self.request, 'profile', None) else 'anon'
            )
        elif self.request.user.is_superuser:
            user_scope = 'super'
        elif self.request.user.is_authenticated:
            user_scope = f'u:{self.request.user.id}'
        else:
            user_scope = 'anon'

        parts = [
            self.__class__.__name__,
            user_scope,
            str(self.contest.id) if (self.in_contest and self.contest) else '',
            str(self.problem.id) if hasattr(self, 'problem') else '',
            str(self.profile.id) if hasattr(self, 'profile') else '',
            str(self.organization.id) if hasattr(self, 'organization') else '',
            ','.join(sorted(self.selected_languages)),
            ','.join(sorted(self.selected_statuses)),
            str(self.selected_organization or ''),
        ]
        digest = hashlib.md5('|'.join(parts).encode('utf-8')).hexdigest()
        return f'submission_result_data:{digest}'

    def _get_result_data(self, queryset=None):
        if queryset is not None:
            return get_result_data(queryset.order_by())

        cache_key = self._get_result_data_cache_key()
        result = cache.get(cache_key)
        if result is not None:
            return result

        # Use the base ID queryset (not the values_list one) for proper aggregation
        result = get_result_data(self._get_base_id_queryset().order_by())
        cache.set(cache_key, result, self.stats_update_interval)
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

    def _apply_visible_problem_filter(self, queryset):
        return queryset.filter(_get_visible_problem_filter(self.request.user))

    def _get_base_id_queryset(self):
        """Get a lightweight queryset for fetching submission IDs with minimal JOINs."""
        queryset = Submission.objects.order_by('-id')

        if self.in_contest and self.contest:
            queryset = queryset.filter(contest_object=self.contest)
            if not self.contest.can_see_full_submission_list(self.request.user):
                if getattr(self.request, 'profile', None):
                    queryset = queryset.filter(user=self.request.profile)
                else:
                    queryset = queryset.none()
        else:
            queryset = self._apply_visible_problem_filter(queryset)

            if not (self.request.user.has_perm('judge.see_private_contest') or
                    self.request.user.has_perm('judge.edit_all_contest')):
                visible_contest_ids = get_visible_submission_contest_ids(self.request.user)
                if self.request.user.is_authenticated:
                    queryset = queryset.filter(Q(user=self.request.profile) |
                                               Q(contest_object_id__in=visible_contest_ids) |
                                               Q(contest_object__isnull=True))
                else:
                    queryset = queryset.filter(Q(contest_object_id__in=visible_contest_ids) |
                                               Q(contest_object__isnull=True))

        if self.selected_languages:
            queryset = queryset.filter(language__in=list(
                Language.objects.filter(key__in=self.selected_languages).values_list('id', flat=True)))
        if self.selected_statuses:
            queryset = queryset.filter(Q(result__in=self.selected_statuses) | Q(status__in=self.selected_statuses))
        if self.selected_organization:
            organization_object = get_object_or_404(self._get_visible_organizations(), pk=self.selected_organization)
            queryset = queryset.filter(user__organizations=organization_object)

        return queryset

    def get_queryset(self):
        # Return the lightweight ID queryset; actual data fetching happens in paginate_queryset.
        return self._get_base_id_queryset().values_list('id', flat=True)

    def _fetch_full_submissions(self, ids):
        """Fetch full submission data for a list of IDs, maintaining order."""
        queryset = Submission.objects.filter(id__in=ids)
        if self.in_contest:
            use_straight_join(queryset)
        queryset = submission_related(queryset)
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

    def _get_visible_organizations(self):
        if self.request.user.has_perm('judge.edit_all_organization'):
            return Organization.objects.all()
        org_filter = Q(is_unlisted=False)
        if self.request.user.is_authenticated and getattr(self.request, 'profile', None):
            org_filter |= Q(id__in=self.request.profile.organizations.values_list('id', flat=True))
        return Organization.objects.filter(org_filter)

    def get_searchable_organizations(self):
        return self._get_visible_organizations().values_list('pk', 'name')

    def get_searchable_status_codes(self):
        hidden_codes = ['SC']
        if not self.request.user.is_superuser and not self.request.user.is_staff:
            hidden_codes += ['IE', 'QU', 'P', 'G', 'D']
        return [(key, value) for key, value in Submission.SEARCHABLE_STATUS if key not in hidden_codes]

    def get_context_data(self, **kwargs):
        context = super(SubmissionsListBase, self).get_context_data(**kwargs)
        authenticated = self.request.user.is_authenticated
        context['dynamic_update'] = False
        context['dynamic_contest_id'] = self.contest.id if (self.in_contest and self.contest) else None
        context['show_problem'] = self.show_problem

        profile = self.request.profile
        context['completed_problem_ids'] = memo_lazy(lambda: user_completed_ids(profile), set) if authenticated else []
        context['editable_problem_ids'] = memo_lazy(lambda: user_editable_ids(profile), set) if authenticated else []
        context['tester_problem_ids'] = memo_lazy(lambda: user_tester_ids(profile), set) if authenticated else []

        context['all_languages'] = Language.objects.all().values_list('key', 'name')
        context['selected_languages'] = self.selected_languages

        context['all_statuses'] = self.get_searchable_status_codes()
        context['selected_statuses'] = self.selected_statuses

        context['all_organizations'] = self.get_searchable_organizations()
        context['selected_organization'] = self.selected_organization

        context['results_json'] = mark_safe(json.dumps(self.get_result_data()))
        context['results_colors_json'] = mark_safe(json.dumps(settings.DMOJ_STATS_SUBMISSION_RESULT_COLORS))

        context['page_suffix'] = suffix = ('?' + self.request.GET.urlencode()) if self.request.GET else ''
        context['first_page_href'] = (self.first_page_href or '.') + suffix
        context['my_submissions_link'] = self.get_my_submissions_page()
        context['all_submissions_link'] = self.get_all_submissions_page()
        context['tab'] = self.tab
        context['stats_update_interval'] = self.stats_update_interval
        return context

    def get(self, request, *args, **kwargs):
        check = self.access_check(request)
        if check is not None:
            return check

        self.selected_languages = set(request.GET.getlist('language'))
        self.selected_statuses = set(request.GET.getlist('status'))
        self.selected_organization = request.GET.get('organization')
        if self.selected_organization:
            try:
                self.selected_organization = int(self.selected_organization)
            except ValueError:
                raise Http404()

        if 'results' in request.GET:
            return JsonResponse(self.get_result_data())

        return super(SubmissionsListBase, self).get(request, *args, **kwargs)


class UserMixin(object):
    def get(self, request, *args, **kwargs):
        if 'user' not in kwargs:
            raise ImproperlyConfigured('Must pass a user')
        self.profile = get_object_or_404(Profile, user__username=kwargs['user'])
        self.username = kwargs['user']
        return super(UserMixin, self).get(request, *args, **kwargs)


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
        return mark_safe(escape(_('All submissions by %s')) % (
            format_html('<a href="{1}">{0}</a>', self.profile.display_name,
                        reverse('user_page', args=[self.username])),
        ))

    def get_my_submissions_page(self):
        if self.request.user.is_authenticated:
            return reverse('all_user_submissions', kwargs={'user': self.request.user.username})

    def get_context_data(self, **kwargs):
        context = super(AllUserSubmissions, self).get_context_data(**kwargs)
        context['dynamic_update'] = context['page_obj'].number == 1
        context['dynamic_user_id'] = self.profile.id
        return context


class ProblemSubmissionsBase(SubmissionsListBase):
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

    def _apply_visible_problem_filter(self, queryset):
        # Problem accessibility is already verified in access_check and filtered by problem_id below.
        return queryset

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

    def get(self, request, *args, **kwargs):
        if 'problem' not in kwargs:
            raise ImproperlyConfigured('Must pass a problem')
        self.problem = get_object_or_404(Problem, code=kwargs['problem'])
        self.problem_name = self.problem.translated_name(self.request.LANGUAGE_CODE)
        return super(ProblemSubmissionsBase, self).get(request, *args, **kwargs)

    def get_all_submissions_page(self):
        if self.in_contest and self.contest:
            return reverse('contest_all_submissions', kwargs={'contest': self.contest.key})
        return reverse('chronological_submissions', kwargs={'problem': self.problem.code})

    def get_context_data(self, **kwargs):
        context = super(ProblemSubmissionsBase, self).get_context_data(**kwargs)
        if self.dynamic_update:
            context['dynamic_update'] = context['page_obj'].number == 1
            context['dynamic_problem_id'] = self.problem.id
        if self.in_contest and self.contest:
            context['best_submissions_link'] = reverse('contest_ranked_submissions',
                                                       kwargs={'problem': self.problem.code,
                                                               'contest': self.contest.key})
        else:
            context['best_submissions_link'] = reverse('ranked_submissions', kwargs={'problem': self.problem.code})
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

    @cached_property
    def comparing(self):
        return self.is_own and 'compare' in self.request.GET

    def _get_base_id_queryset(self):
        queryset = super()._get_base_id_queryset().filter(user_id=self.profile.id)
        if self.comparing:
            queryset = queryset.filter(language__file_only=False, source__isnull=False)
        return queryset

    def _get_result_data_cache_key(self):
        key = super()._get_result_data_cache_key()
        return key + ':comparable' if self.comparing else key

    @cached_property
    def comparable_attempts(self):
        attempts = Submission.objects.filter(user_id=self.profile.pk, problem_id=self.problem.pk,
                                             language__file_only=False, source__isnull=False)
        if self.in_contest:
            attempts = attempts.filter(contest_object=self.contest)
        return attempts.select_related('language').only(
            'date', 'result', 'status', 'language__key', 'language__short_name',
        )

    def _fetch_full_submissions(self, ids):
        if self.comparing:
            return list(self.comparable_attempts.filter(pk__in=ids).order_by('-pk'))
        return super()._fetch_full_submissions(ids)

    def get_comparison_anchor(self):
        value = self.request.GET['compare']
        if not value.isascii() or not value.isdecimal() or len(value) > 19:
            return None
        # Keep the first choice across verdict/language filters and page changes.
        return self.comparable_attempts.filter(pk=int(value)).first()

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
            'user': format_html('<a href="{1}">{0}</a>', self.profile.display_name,
                                reverse('user_page', args=[self.username])),
            'problem': format_html('<a href="{1}">{0}</a>', self.problem_name,
                                   reverse('problem_detail', args=[self.problem.code])),
        })

    def get_context_data(self, **kwargs):
        context = super(UserProblemSubmissions, self).get_context_data(**kwargs)
        context['dynamic_user_id'] = self.profile.id
        if self.is_own:
            filters = self.request.GET.copy()
            filters.pop('compare', None)
            encoded = filters.urlencode()
            context['can_compare_attempts'] = True
            context['comparison_query'] = encoded + '&' if encoded else ''
            context['leave_comparison_url'] = '.?' + encoded if encoded else '.'
        if self.comparing:
            context['comparing'] = True
            context['comparison_anchor'] = self.get_comparison_anchor()
            context['dynamic_update'] = False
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
        submission_related(Submission.objects.all()).select_related('contest_object'),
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
        'submission': submission,
        'completed_problem_ids': user_completed_ids(request.profile) if authenticated else [],
        'editable_problem_ids': user_editable_ids(request.profile) if authenticated else [],
        'tester_problem_ids': user_tester_ids(request.profile) if authenticated else [],
        'show_problem': show_problem,
        'problem_name': show_problem and submission.problem.translated_name(request.LANGUAGE_CODE),
        'profile_id': request.profile.id if authenticated else 0,
    })


class AllSubmissions(InfinitePaginationMixin, SubmissionsListBase):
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
        context['dynamic_update'] = context['page_obj'].number == 1
        context['stats_update_interval'] = self.stats_update_interval
        return context

    def _get_result_data(self, queryset=None):
        if queryset is not None or self.in_contest or self.selected_languages or \
           self.selected_statuses or self.selected_organization:
            return super(AllSubmissions, self)._get_result_data(queryset)

        key = 'global_submission_result_data'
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

    def get(self, request, *args, **kwargs):
        if 'contest' not in kwargs:
            raise ImproperlyConfigured('Must pass a contest')
        self._contest = get_object_or_404(Contest, key=kwargs['contest'])
        return super(ForceContestMixin, self).get(request, *args, **kwargs)


class AllContestSubmissions(ForceContestMixin, AllSubmissions):
    def get_content_title(self):
        return format_html(_('All submissions in <a href="{1}">{0}</a>'),
                           self.contest.name, reverse('contest_view', args=[self.contest.key]))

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
            'user': format_html('<a href="{1}">{0}</a>', self.profile.display_name,
                                reverse('user_page', args=[self.username])),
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
                user=format_html('<a href="{1}">{0}</a>', self.profile.display_name,
                                 reverse('user_page', args=[self.username])),
                problem=format_html('<a href="{1}">{0}</a>', self.problem_name,
                                    reverse('problem_detail', args=[self.problem.code])),
                contest=format_html('<a href="{1}">{0}</a>', self.contest.name,
                                    reverse('contest_view', args=[self.contest.key])),
            ))
        return mark_safe(escape(_("{user}'s submissions for problem {label} in {contest}")).format(
            user=format_html('<a href="{1}">{0}</a>', self.profile.display_name,
                             reverse('user_page', args=[self.username])),
            label=self.get_problem_label(self.problem),
            contest=format_html('<a href="{1}">{0}</a>', self.contest.name,
                                reverse('contest_view', args=[self.contest.key])),
        ))
