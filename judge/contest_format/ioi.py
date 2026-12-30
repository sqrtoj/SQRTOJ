from collections import namedtuple
from datetime import timedelta

from django.db import connection
from django.db.models import Count
from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _, gettext_lazy, ngettext

from judge.contest_format.legacy_ioi import LegacyIOIContestFormat
from judge.contest_format.registry import register_contest_format
from judge.timezone import from_database_time, to_database_time
from judge.utils.timedelta import nice_repr

ParticipationInfo = namedtuple('ParticipationInfo', 'cumtime score tiebreaker format_data')


@register_contest_format('ioi16')
class IOIContestFormat(LegacyIOIContestFormat):
    name = gettext_lazy('New IOI')
    config_defaults = {'cumtime': False}
    """
        cumtime: Specify True if time penalties are to be computed. Defaults to False.
    """

    def calculate_participation_info(self, participation, frozen=False) -> ParticipationInfo:
        cumtime = 0
        score = 0
        format_data = {}

        if frozen:
            freeze_clause = 'AND sub.date < %s'
            db_time = to_database_time(participation.contest.frozen_time)
            params = (participation.id, db_time, participation.id, db_time)
        else:
            freeze_clause = ''
            params = (participation.id, participation.id)

        with connection.cursor() as cursor:
            cursor.execute(f"""
                SELECT q.prob,
                       MIN(q.date) AS `date`,
                       MAX(q.batch_points) AS `batch_points`
                FROM (
                    SELECT cp.id AS `prob`,
                           sub.id AS `subid`,
                           sub.date AS `date`,
                           tc.batch AS `batch`,
                           CASE WHEN tc.batch IS NULL THEN tc.case ELSE 0 END AS `case_num`,
                           CASE
                               WHEN sub.case_total > 0 THEN
                                   MIN(COALESCE(tc.points, 0)) * cp.points / sub.case_total
                               WHEN prob_tbl.points > 0 THEN
                                   MIN(COALESCE(tc.points, 0)) * cp.points / prob_tbl.points
                               ELSE 0
                           END AS `batch_points`
                    FROM judge_contestproblem cp
                    INNER JOIN judge_problem prob_tbl ON (prob_tbl.id = cp.problem_id)
                    INNER JOIN judge_contestsubmission cs
                        ON (cs.problem_id = cp.id AND cs.participation_id = %s)
                    INNER JOIN judge_submission sub
                        ON (sub.id = cs.submission_id AND sub.status = 'D' {freeze_clause})
                    INNER JOIN judge_submissiontestcase tc
                        ON (sub.id = tc.submission_id)
                    GROUP BY cp.id, cp.points, prob_tbl.points, sub.id, sub.date, sub.case_total, tc.batch,
                             CASE WHEN tc.batch IS NULL THEN tc.case ELSE 0 END
                ) q
                INNER JOIN (
                    SELECT r.prob, r.batch, r.case_num, MAX(r.batch_points) AS `max_batch_points`
                    FROM (
                        SELECT cp.id AS `prob`,
                               tc.batch AS `batch`,
                               CASE WHEN tc.batch IS NULL THEN tc.case ELSE 0 END AS `case_num`,
                               CASE
                                   WHEN sub.case_total > 0 THEN
                                       MIN(COALESCE(tc.points, 0)) * cp.points / sub.case_total
                                   WHEN prob_tbl.points > 0 THEN
                                       MIN(COALESCE(tc.points, 0)) * cp.points / prob_tbl.points
                                   ELSE 0
                               END AS `batch_points`
                        FROM judge_contestproblem cp
                        INNER JOIN judge_problem prob_tbl ON (prob_tbl.id = cp.problem_id)
                        INNER JOIN judge_contestsubmission cs
                            ON (cs.problem_id = cp.id AND cs.participation_id = %s)
                        INNER JOIN judge_submission sub
                            ON (sub.id = cs.submission_id AND sub.status = 'D' {freeze_clause})
                        INNER JOIN judge_submissiontestcase tc
                            ON (sub.id = tc.submission_id)
                        GROUP BY cp.id, cp.points, prob_tbl.points, sub.id, sub.case_total, tc.batch,
                                 CASE WHEN tc.batch IS NULL THEN tc.case ELSE 0 END
                    ) r
                    GROUP BY r.prob, r.batch, r.case_num
                ) p
                ON p.prob = q.prob
                   AND (p.batch = q.batch OR (p.batch IS NULL AND q.batch IS NULL))
                   AND p.case_num = q.case_num
                WHERE p.max_batch_points = q.batch_points
                GROUP BY q.prob, q.batch, q.case_num
            """, params)

            for problem_id, time, subtask_points in cursor.fetchall():
                problem_id = str(problem_id)
                time = from_database_time(time)
                if self.config['cumtime']:
                    dt = max((time - participation.start).total_seconds(), 0)
                else:
                    dt = 0

                if format_data.get(problem_id) is None:
                    format_data[problem_id] = {'points': 0, 'time': 0}
                format_data[problem_id]['points'] += subtask_points
                if subtask_points > 0:
                    format_data[problem_id]['time'] = max(dt, format_data[problem_id]['time'])

            for problem_data in format_data.values():
                problem_data['points'] = round(problem_data['points'], self.contest.points_precision)
                penalty = problem_data['time']
                points = problem_data['points']
                if self.config['cumtime'] and points:
                    cumtime += penalty
                score += points

        return ParticipationInfo(
            cumtime=max(int(cumtime), 0),
            score=round(score, self.contest.points_precision),
            tiebreaker=0,
            format_data=format_data,
        )

    def update_participation(self, participation):
        actual_info = self.calculate_participation_info(participation, frozen=False)
        format_data = actual_info.format_data

        participation.cumtime = actual_info.cumtime
        participation.score = actual_info.score
        participation.tiebreaker = actual_info.tiebreaker

        if participation.contest.frozen_last_minutes > 0 and participation.virtual == 0:
            frozen_info = self.calculate_participation_info(participation, frozen=True)
            participation.frozen_cumtime = frozen_info.cumtime
            participation.frozen_score = frozen_info.score
            participation.frozen_tiebreaker = frozen_info.tiebreaker

            pending_counts = {
                str(row['problem_id']): row['count']
                for row in participation.submissions
                .exclude(submission__result__isnull=True)
                .exclude(submission__result__in=['IE', 'CE'])
                .filter(submission__date__gte=participation.contest.frozen_time)
                .values('problem_id')
                .annotate(count=Count('id'))
            }

            all_problems = set(format_data.keys()) | set(frozen_info.format_data.keys()) | set(pending_counts.keys())
            for prob in all_problems:
                data = format_data.get(prob, {'points': 0, 'time': 0})
                frozen_data = frozen_info.format_data.get(prob, {})
                new_prob_data = {
                    **data,
                    'frozen_points': frozen_data.get('points', 0),
                    'frozen_time': frozen_data.get('time', 0),
                }
                if pending_counts.get(prob, 0):
                    new_prob_data['pending'] = pending_counts[prob]
                format_data[prob] = new_prob_data
        else:
            participation.frozen_cumtime = actual_info.cumtime
            participation.frozen_score = actual_info.score
            participation.frozen_tiebreaker = actual_info.tiebreaker
            for prob, data in format_data.items():
                data['frozen_points'] = data['points']
                data['frozen_time'] = data['time']

        participation.format_data = format_data
        participation.save()

    def get_first_solves_and_total_ac(self, problems, participations, frozen=False):
        first_solves = {}
        total_ac = {}

        show_time = self.config['cumtime']
        for problem in problems:
            problem_id = str(problem.id)
            min_time = None
            first_solves[problem_id] = None
            total_ac[problem_id] = 0

            for participation in participations:
                if participation.is_disqualified:
                    continue
                format_data = (participation.format_data or {}).get(problem_id)
                if format_data:
                    prefix = 'frozen_' if frozen and 'frozen_points' in format_data else ''
                    points = format_data[prefix + 'points']
                    time = format_data.get(prefix + 'time', format_data.get('time', 0))

                    if points == problem.points:
                        total_ac[problem_id] += 1

                        # Only acknowledge first solves for live participations
                        if show_time and participation.virtual == 0 and (min_time is None or min_time > time):
                            min_time = time
                            first_solves[problem_id] = participation.id

        return first_solves, total_ac

    def display_user_problem(self, participation, contest_problem, first_solves, frozen=False):
        format_data = (participation.format_data or {}).get(str(contest_problem.id))
        if not format_data:
            return mark_safe('<td></td>')

        show_time = self.config['cumtime']
        url = reverse('contest_user_submissions',
                      args=[self.contest.key, participation.user.user.username, contest_problem.problem.code])
        first_solved = first_solves.get(str(contest_problem.id), None) == participation.id

        if not frozen:
            return format_html(
                '<td class="{state}"><a href="{url}">{points}<div class="solving-time">{time}</div></a></td>',
                state=(('pretest-' if self.contest.run_pretests_only and contest_problem.is_pretested else '') +
                       ('first-solve ' if first_solved else '') +
                       self.best_solution_state(format_data['points'], contest_problem.points)),
                url=url,
                points=floatformat(format_data['points'], -self.contest.points_precision),
                time=nice_repr(timedelta(seconds=format_data['time']), 'noday') if show_time else '',
            )

        has_pending = bool(format_data.get('pending', 0))
        prefix = 'frozen_' if 'frozen_points' in format_data else ''
        raw_points = format_data[prefix + 'points']
        raw_time = format_data.get(prefix + 'time', format_data.get('time', 0))

        if has_pending and raw_points == contest_problem.points:
            has_pending = False

        state = (('frozen ' if has_pending else '') +
                 ('pretest-' if self.contest.run_pretests_only and contest_problem.is_pretested else '') +
                 ('first-solve ' if first_solved else '') +
                 self.best_solution_state(raw_points, contest_problem.points))
        points = floatformat(raw_points, -self.contest.points_precision)
        time = nice_repr(timedelta(seconds=raw_time), 'noday') if show_time else ''
        pending = format_html(' <small class="pending-count">[{pending}]</small>',
                              pending=floatformat(format_data['pending'])) if has_pending else ''

        if has_pending:
            if show_time:
                time = '?'
            points = '?' if raw_points == 0 else points + '?'

        return format_html(
            '<td class="{state}"><a href="{url}" title="{frozen_label}">'
            '<span class="visually-hidden">{frozen_label}</span>'
            '<div>{points}{pending}</div>'
            '<div class="solving-time">{time}</div></a></td>',
            state=state,
            url=url,
            frozen_label=_('Frozen') if has_pending else '',
            points=points,
            pending=pending,
            time=time,
        )

    def display_participation_result(self, participation, frozen=False):
        points = participation.frozen_score if frozen else participation.score
        cumtime = participation.frozen_cumtime if frozen else participation.cumtime
        return format_html(
            '<td class="user-points"><a href="{url}">{points}<div class="solving-time">{cumtime}</div></a></td>',
            url=reverse('contest_all_user_submissions',
                        args=[self.contest.key, participation.user.user.username]),
            points=floatformat(points, -self.contest.points_precision),
            cumtime=nice_repr(timedelta(seconds=cumtime), 'noday') if self.config['cumtime'] else '',
        )

    def get_short_form_display(self):
        yield _('The maximum score for each problem batch will be used.')

        if self.config['cumtime']:
            yield _('Ties will be broken by the sum of the last score altering submission time on problems with a '
                    'non-zero score.')
        else:
            yield _('Ties by score will **not** be broken.')

        if self.contest.frozen_last_minutes:
            yield ngettext(
                'The scoreboard will be frozen in the **last %d minute**.',
                'The scoreboard will be frozen in the **last %d minutes**.',
                self.contest.frozen_last_minutes,
            ) % self.contest.frozen_last_minutes
