from judge.models import SubmissionSourceAccess
from judge.utils.submission_metrics import execution_time_ms, memory_limit_mb, memory_mb, submission_points, \
    time_limit_ms, time_limit_s
from . import registry

registry.filter(execution_time_ms)
registry.filter(memory_limit_mb)
registry.filter(memory_mb)
registry.filter(submission_points)
registry.filter(time_limit_ms)
registry.filter(time_limit_s)


# TODO: maybe refactor this?
def get_editor_ids(contest):
    if not hasattr(contest, '_editor_ids_cache'):
        if (hasattr(contest, '_prefetched_objects_cache') and
                'authors' in contest._prefetched_objects_cache and
                'curators' in contest._prefetched_objects_cache):
            contest._editor_ids_cache = {a.id for a in contest.authors.all()} | {c.id for c in contest.curators.all()}
        else:
            contest._editor_ids_cache = set(contest.editor_ids)
    return contest._editor_ids_cache


@registry.function
def submission_layout(submission, profile_id, user, completed_problem_ids, editor_problem_ids, tester_problem_ids):
    if not user.is_authenticated:
        return False, False

    problem_id = submission.problem_id
    submission_source_visibility = submission.problem.submission_source_visibility

    if user.has_perm('judge.edit_own_problem') and (
            user.has_perm('judge.edit_all_problem') or
            (user.has_perm('judge.edit_public_problem') and submission.problem.is_public) or
            (user.has_perm('judge.suggest_new_problem') and submission.problem.is_suggesting) or
            problem_id in editor_problem_ids):
        return True, True
    if user.has_perm('judge.view_all_submission'):
        return True, False
    if profile_id == submission.user_id:
        return True, False
    if (not submission.problem.is_public and user.has_perm('judge.suggest_new_problem') and
            submission.problem.is_suggesting):
        return True, False

    if submission.contest_object is not None:
        contest = submission.contest_object
        if profile_id in get_editor_ids(contest) or user.has_perm('judge.edit_all_contest'):
            return True, False
        if (not contest.is_accessible_by(user) or
                not contest.ended or
                contest.is_frozen or
                contest.scoreboard_visibility == contest.SCOREBOARD_HIDDEN):
            return False, False

    profile = getattr(user, 'profile', None)
    if profile is not None and profile.current_contest is not None and not profile.current_contest.ended:
        if not hasattr(profile.current_contest, '_problem_ids_cache'):
            profile.current_contest._problem_ids_cache = set(
                profile.current_contest.contest.problems.values_list('id', flat=True),
            )
        if problem_id in profile.current_contest._problem_ids_cache:
            return False, False

    if not submission.problem.is_accessible_by(user):
        return False, False

    can_view = False
    if submission_source_visibility == SubmissionSourceAccess.ALWAYS:
        can_view = True
    elif submission_source_visibility == SubmissionSourceAccess.SOLVED:
        if problem_id in completed_problem_ids:
            can_view = submission.problem.is_public or problem_id in tester_problem_ids
    elif submission_source_visibility == SubmissionSourceAccess.ONLY_OWN:
        can_view = problem_id in tester_problem_ids

    return can_view, False
