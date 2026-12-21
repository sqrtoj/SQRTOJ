from celery import shared_task
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from judge.models import Contest, Organization, Problem, Profile, Submission
from judge.utils.celery import Progress
from judge.utils.organization import organization_access
from judge.utils.submission_visibility import filter_visible_contests, visible_submission_organizations

__all__ = ('apply_submission_filter', 'rejudge_problem_filter', 'rejudge_submissions', 'rescore_problem')


def apply_submission_filter(queryset, id_range=None, languages=None, results=None):
    if id_range:
        start, end = id_range
        queryset = queryset.filter(id__gte=start, id__lte=end)
    if languages:
        queryset = queryset.filter(language_id__in=languages)
    if results:
        queryset = queryset.filter(result__in=results)
    queryset = queryset.exclude(locked_after__lt=timezone.now()) \
                       .exclude(status__in=Submission.IN_PROGRESS_GRADING_STATUS)
    return queryset


def rejudgeable_submissions(queryset, user):
    if not Submission.can_rejudge_all(user):
        raise PermissionDenied()
    if not user.has_perm('judge.edit_all_problem'):
        queryset = queryset.filter(problem__in=Problem.get_editable_problems(user))
    return apply_submission_filter(queryset.filter(source__isnull=False))


def _restrict_to_scope(batch, user, *, contest_id=None, organization_id=None, member_organization_id=None,
                       managed_problem_id=None):
    if managed_problem_id is not None:
        problem = Problem.objects.filter(pk=managed_problem_id).first()
        if not problem or not problem.is_subs_manageable_by(user):
            raise PermissionDenied()
        batch = batch.filter(problem_id=managed_problem_id)
    if contest_id is None:
        batch = filter_visible_contests(batch, user, limit_to_batch=True)
    else:
        contest = Contest.objects.filter(pk=contest_id).first()
        if not (contest and contest.is_accessible_by(user) and contest.can_see_full_submission_list(user)):
            raise PermissionDenied()
        batch = batch.filter(contest_object_id=contest_id)
    if organization_id is not None:
        organization = Organization.objects.filter(pk=organization_id).first()
        if not organization or not organization_access(user, organization)['submissions']:
            raise PermissionDenied()
        batch = batch.filter(problem__organizations=organization)
    if member_organization_id is not None:
        if not visible_submission_organizations(user).filter(pk=member_organization_id).exists():
            raise PermissionDenied()
        batch = batch.filter(user__organizations=member_organization_id)
    return batch


@shared_task(bind=True)
def rejudge_submissions(self, submission_ids, user_id, **scope):
    """Recheck permissions and locks in small batches, without expanding a confirmed selection."""
    scheduled = 0
    batch_size = 200
    with Progress(self, len(submission_ids)) as progress:
        for offset in range(0, len(submission_ids), batch_size):
            user = User.objects.get(pk=user_id)
            batch = Submission.objects.filter(pk__in=submission_ids[offset:offset + batch_size])
            batch = _restrict_to_scope(rejudgeable_submissions(batch, user), user, **scope)
            for submission in batch.order_by('pk').iterator():
                if submission.judge(rejudge=True, batch_rejudge=True, rejudge_user=user):
                    scheduled += 1
                elif submission.status == 'IE':
                    raise RuntimeError(_('The judge did not accept the submission. Rejudging stopped.'))
            progress.done = min(len(submission_ids), offset + batch_size)
    return scheduled


@shared_task(bind=True)
def rejudge_problem_filter(self, problem_id, id_range=None, languages=None, results=None, user_id=None):
    queryset = Submission.objects.filter(problem_id=problem_id)
    queryset = apply_submission_filter(queryset, id_range, languages, results)
    user = User.objects.get(id=user_id) if user_id is not None else None

    rejudged = 0
    with Progress(self, queryset.count()) as p:
        for submission in queryset.iterator():
            submission.judge(rejudge=True, batch_rejudge=True, rejudge_user=user)
            rejudged += 1
            if rejudged % 10 == 0:
                p.done = rejudged
    return rejudged


@shared_task(bind=True)
def rescore_problem(self, problem_id, publicy_changed=False, *, managed_by=None, last_id=None):
    problem = Problem.objects.get(id=problem_id)
    all_submissions = Submission.objects.filter(problem_id=problem_id)
    if managed_by is not None:
        if not last_id or not problem.is_subs_manageable_by(User.objects.get(pk=managed_by)):
            raise PermissionDenied()
        all_submissions = all_submissions.filter(pk__lte=last_id)
    if publicy_changed and problem.suggester is not None:
        points = settings.VNOJ_CP_PROBLEM
        if problem.is_public is False:
            points = -points
        problem.suggester.update_contribution_points(points)

    all_submissions.filter(
        Q(status__in=('CE', 'IE')) | Q(result__in=('CE', 'IE')),
    ).exclude(points=0, case_points=0).update(points=0, case_points=0)

    submissions = all_submissions.filter(status='D').exclude(result__in=('CE', 'IE'))

    with Progress(self, submissions.count(), stage=_('Modifying submissions')) as p:
        rescored = 0
        for submission in submissions.iterator():
            case_points = submission.case_points or 0
            case_total = submission.case_total or 0
            sub_points = round(case_points / case_total * problem.points if case_total > 0 else 0, 3)
            if not problem.partial and case_points < case_total:
                sub_points = 0
            submission.points = sub_points
            submission.save(update_fields=['points'])
            submission.update_contest()
            rescored += 1
            if rescored % 10 == 0:
                p.done = rescored

    user_ids = all_submissions.values('user_id').distinct()
    with Progress(self, user_ids.count(), stage=_('Recalculating user points')) as p:
        users = 0
        profiles = Profile.objects.filter(id__in=all_submissions.values_list('user_id', flat=True).distinct())
        for profile in profiles.iterator():
            profile._updating_stats_only = True
            profile.calculate_points()
            cache.delete('user_complete:%d' % profile.id)
            cache.delete('user_attempted:%d' % profile.id)
            users += 1
            if users % 10 == 0:
                p.done = users
    return rescored
