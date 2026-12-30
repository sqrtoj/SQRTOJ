from django.db.models import Q
from django.utils import timezone

from judge.models import Contest, Organization, Problem


def visible_submission_list(queryset, user, *, contest=None, problem_checked=False, limit_to_batch=False):
    """Use the same visibility for the activity calendar and the history it opens."""
    if contest is not None:
        queryset = queryset.filter(contest_object=contest)
        if not contest.can_see_full_submission_list(user):
            return queryset.filter(user=user.profile) if user.is_authenticated else queryset.none()
        return queryset

    if not (problem_checked or user.is_superuser or user.has_perm('judge.see_private_problem') or
            (user.has_perm('judge.edit_own_problem') and user.has_perm('judge.edit_all_problem'))):
        ids = Problem.get_visible_problems(user).order_by().values_list('id', flat=True).distinct()
        # An indexed profile query should not materialize the entire problem catalogue.
        queryset = queryset.filter(problem_id__in=ids if limit_to_batch else list(ids))
    return filter_visible_contests(queryset, user, limit_to_batch=limit_to_batch)


def get_visible_submission_contest_ids(user, contest_ids=None):
    """Return IDs of contests whose submissions may be shown to `user` in submission lists."""
    now = timezone.now()
    contests = Contest.get_visible_contests(user)
    if contest_ids is not None:
        contests = contests.filter(pk__in=contest_ids)

    non_editor_filter = (
        ~Q(scoreboard_visibility=Contest.SCOREBOARD_HIDDEN) & (
            Q(end_time__lt=now) |
            Q(scoreboard_visibility=Contest.SCOREBOARD_VISIBLE, show_submission_list=True, start_time__lte=now)
        )
    )
    if user.is_authenticated:
        edited = Contest.objects.filter(Q(authors=user.profile) | Q(curators=user.profile))
        if contest_ids is not None:
            edited = edited.filter(pk__in=contest_ids)
        editor_ids = set(edited.values_list('id', flat=True))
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


def filter_visible_contests(queryset, user, *, limit_to_batch=False):
    if user.has_perm('judge.see_private_contest') or user.has_perm('judge.edit_all_contest'):
        return queryset
    contest_ids = None
    if limit_to_batch:
        # A worker must not load the entire contest archive for each batch of 200 attempts.
        contest_ids = set(queryset.exclude(contest_object=None).order_by()
                          .values_list('contest_object_id', flat=True).distinct())
        if not contest_ids:
            return queryset.filter(contest_object=None)
    visible_ids = get_visible_submission_contest_ids(user, contest_ids)
    visible = Q(contest_object_id__in=visible_ids) | Q(contest_object__isnull=True)
    if user.is_authenticated:
        visible |= Q(user=user.profile)
    return queryset.filter(visible)


def visible_submission_organizations(user):
    if user.has_perm('judge.edit_all_organization'):
        return Organization.objects.all()
    visible = Q(is_unlisted=False)
    if user.is_authenticated:
        visible |= Q(id__in=user.profile.organizations.values_list('id', flat=True))
    return Organization.objects.filter(visible)
