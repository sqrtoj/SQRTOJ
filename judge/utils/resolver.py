from collections import Counter
from math import isfinite

from django.db.models import Prefetch

from judge.jinja2.gravatar import gravatar
from judge.models import ContestParticipation, ContestSubmission, Organization
from judge.ratings import rating_class


def supports_resolver(contest):
    return contest.format_name in ('icpc', 'vnoj')


class InvalidStandings(ValueError):
    """The saved records cannot be displayed without guessing a score."""


def _number(value):
    if type(value) not in (int, float) or not isfinite(value):
        raise InvalidStandings
    return value


def _problem_cell(record, problem, first, frozen, icpc):
    if record is None:
        return None
    if not isinstance(record, dict):
        raise InvalidStandings

    pending = False
    if frozen:
        pending = record.get('is_frozen' if icpc else 'pending')
        if icpc and not isinstance(pending, bool):
            raise InvalidStandings
        if not icpc and (type(pending) is not int or pending < 0):
            raise InvalidStandings
    prefix = 'frozen_' if frozen and (icpc or pending) else ''
    points = _number(record.get(prefix + 'points'))
    attempts = _number(record.get(prefix + ('tries' if icpc else 'penalty')))
    if attempts < 0 or int(attempts) != attempts:
        raise InvalidStandings
    if icpc and not attempts and not pending:
        return None
    if pending and points < problem.points:
        # A pending attempt must never expose its final solve time or penalty.
        return {'pending': True, 'points': points}
    cell = {'points': points, 'first': first}
    if points:
        elapsed = record.get(prefix + 'time')
        if elapsed is None and not pending:
            elapsed = record.get('time')
        cell['time'] = int(_number(elapsed))
    if attempts:
        cell['tries' if icpc else 'penalty'] = attempts
    return cell


def _snapshot(entry, problems, first_solves, frozen, icpc):
    records = entry.format_data or {}
    if not isinstance(records, dict):
        raise InvalidStandings
    return {
        'points': _number(entry.frozen_score if frozen else entry.score),
        'penalty': _number(entry.frozen_cumtime if frozen else entry.cumtime),
        'tie': _number(entry.frozen_tiebreaker if frozen else entry.tiebreaker),
        'cells': [
            _problem_cell(records.get(str(problem.pk)), problem, first_solves.get(str(problem.pk)) == entry.pk,
                          frozen, icpc)
            for problem in problems
        ],
    }


def _first_solves(contest, problems, entries, frozen):
    try:
        first, _ = contest.format.get_first_solves_and_total_ac(problems, entries, frozen)
    except (KeyError, TypeError, AttributeError) as error:
        raise InvalidStandings from error
    return first


def _reveal_steps(standing, icpc):
    pending = [index for index, cell in enumerate(standing['cells']) if cell and cell.get('pending')]
    if not pending:
        return []
    if not icpc:
        return [pending]
    # A partially solved task can already contribute a penalty. Its original
    # try count isn't saved separately, so settle such tasks with the official total.
    partial = [index for index in pending if standing['cells'][index]['points']]
    steps = [[index] for index in pending if not standing['cells'][index]['points']]
    if partial:
        steps.append(partial)
    return steps


def _intermediate_totals(contest, row, result):
    """Only ICPC tasks with no earlier credit can precede the last step."""
    standing = row['standing']
    # The stored total was already rounded. Add raw cell values before rounding each displayed score.
    points = sum(cell['points'] for cell in standing['cells'] if cell)
    penalty, tie = standing['penalty'], standing['tie']
    for (index,) in row['steps'][:-1]:
        cell = result['cells'][index]
        if cell and cell['points']:
            minutes = cell['time'] // 60
            points += cell['points']
            penalty += minutes + max(0, cell.get('tries', 0) - 1) * contest.format.config['penalty']
            tie = max(tie, minutes)
        yield {'points': round(points, contest.points_precision), 'penalty': penalty, 'tie': tie}


def build_resolver_standings(contest, queryset, reveal=False):
    """Project the stored standings. Never replay judging or derive penalties from a submission log."""
    problems = list(contest.contest_problems.only('contest_id', 'points', 'order').order_by('order', 'pk'))
    frozen = contest.frozen_last_minutes > 0
    icpc = contest.format_name == 'icpc'
    entries = list(
        queryset.filter(virtual=ContestParticipation.LIVE, is_disqualified=False)
        .select_related('user__user').only(
            'user__user__username', 'user__rating', 'user__display_rank', 'user__username_display_override',
            'contest_id', 'virtual', 'is_disqualified', 'score', 'cumtime', 'tiebreaker', 'format_data',
            'frozen_score', 'frozen_cumtime', 'frozen_tiebreaker',
        ),
    )
    names = Counter(entry.user.display_name for entry in entries)
    first = _first_solves(contest, problems, entries, frozen)
    rows = []
    for entry in entries:
        name = entry.user.display_name
        if names[name] > 1:
            name = f'{name} ({entry.user.username})'
        standing = _snapshot(entry, problems, first, frozen, icpc)
        rows.append({
            'name': name,
            'rating': entry.user.css_class,
            'standing': standing,
            'steps': _reveal_steps(standing, icpc),
        })
    data = {
        'format': contest.format_name,
        'freezeMinutes': contest.frozen_last_minutes,
        'precision': contest.points_precision,
        'problems': [
            {'label': str(contest.get_label_for_problem(index)), 'points': problem.points}
            for index, problem in enumerate(problems)
        ],
        'rows': rows,
    }
    # Fetch final scores only on an explicit reveal. The initial response contains no hidden cells.
    if reveal and frozen:
        official = sorted(entries, key=lambda entry: (
            -entry.score, entry.cumtime, entry.tiebreaker, -entry.submission_count, entry.pk,
        ))
        final_first = _first_solves(contest, problems, official, False)
        order = {entry.pk: index for index, entry in enumerate(official)}
        data['results'] = []
        for row, entry in zip(rows, entries):
            result = _snapshot(entry, problems, final_first, False, icpc)
            result['order'] = order[entry.pk]
            if len(row['steps']) > 1:
                result['intermediate'] = list(_intermediate_totals(contest, row, result))
            data['results'].append(result)
    return data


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
