from django.db.models import Prefetch

from judge.jinja2.gravatar import gravatar
from judge.models import ContestParticipation, ContestSubmission, Organization
from judge.ratings import rating_class


def supports_resolver(contest):
    return contest.format_name in ('icpc', 'vnoj')


def build_resolver_payload(contest, show_virtual=False):
    problems = list(contest.contest_problems.select_related('problem').order_by('order'))
    participations_qs = contest.users.filter(
        virtual__gt=ContestParticipation.SPECTATE,
        is_disqualified=False,
    ).select_related('user__user').prefetch_related(
        Prefetch('user__organizations', queryset=Organization.objects.filter(is_unlisted=False)),
    )

    if not show_virtual:
        participations_qs = participations_qs.filter(virtual=ContestParticipation.LIVE)

    participations = list(participations_qs)
    participation_by_id = {}
    raw_names = {}
    name_counts = {}
    for participation in participations:
        participation.contest = contest
        participation_by_id[participation.id] = participation
        base_name = participation.user.display_name or participation.user.username
        if participation.virtual > 0:
            base_name = f'{base_name} (v{participation.virtual})'
        raw_names[participation.id] = base_name
        name_counts[base_name] = name_counts.get(base_name, 0) + 1

    participation_names = {}
    for participation in participations:
        base_name = raw_names[participation.id]
        if name_counts[base_name] > 1:
            participation_names[participation.id] = f'{base_name} ({participation.user.username})'
        else:
            participation_names[participation.id] = base_name

    submissions_qs = ContestSubmission.objects.filter(
        participation__contest=contest,
        participation_id__in=list(participation_by_id.keys()),
        submission__status='D',
    ).exclude(
        submission__result__isnull=True,
    ).exclude(
        submission__result__in=('CE', 'IE'),
    ).select_related('submission').order_by('submission__date', 'id')

    duration_minutes = max(1, int((contest.end_time - contest.start_time).total_seconds() // 60))
    submissions_data = []
    problem_id_to_label = {cp.id: contest.get_label_for_problem(i) for i, cp in enumerate(problems)}

    for cs in submissions_qs:
        label = problem_id_to_label.get(cs.problem_id)
        if not label:
            continue

        participation = participation_by_id[cs.participation_id]
        delta = cs.submission.date - participation.start
        submit_minutes = max(0, min(int(delta.total_seconds() // 60), duration_minutes - 1))

        submissions_data.append({
            'name': participation_names[cs.participation_id],
            'problemIndex': label,
            'submitMinutes': submit_minutes,
            'points': float(cs.points or 0),
            'verdict': cs.submission.result or cs.submission.status,
        })

    data = {
        'contest': {
            'name': contest.name,
            'durationMinutes': duration_minutes,
            'freezeDurationMinutes': contest.frozen_last_minutes,
            'penaltyMinutes': (contest.format.config or {}).get('penalty', 20),
        },
        'problems': [
            {
                'index': contest.get_label_for_problem(i),
                'points': float(p.points),
            } for i, p in enumerate(problems)
        ],
        'contestants': [
            {
                'name': participation_names[p.id],
                'logo': gravatar(p.user, size=64),
                'rank': rating_class(p.user.rating) if p.user.rating is not None else 'rate-newbie',
            } for p in participations
        ],
        'submissions': submissions_data,
    }
    return data
