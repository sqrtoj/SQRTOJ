from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import connection
from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _, gettext_lazy, ngettext

from judge.contest_format.default import DefaultContestFormat
from judge.contest_format.registry import register_contest_format
from judge.timezone import from_database_time
from judge.utils.timedelta import nice_repr


@register_contest_format('icpc')
class ICPCContestFormat(DefaultContestFormat):
    name = gettext_lazy('ICPC')
    pending_icon = 'question'
    has_hidden_subtasks = True
    config_defaults = {'penalty': 20}
    config_validators = {'penalty': lambda x: x >= 0}
    """
        penalty: Number of penalty minutes each incorrect submission adds. Defaults to 20.
    """

    @classmethod
    def validate(cls, config):
        if config is None:
            return

        if not isinstance(config, dict):
            raise ValidationError('ICPC-styled contest expects no config or dict as config')

        for key, value in config.items():
            if key not in cls.config_defaults:
                raise ValidationError('unknown config key "%s"' % key)
            expected_type = type(cls.config_defaults[key])
            if not isinstance(value, expected_type) or (expected_type is int and isinstance(value, bool)):
                raise ValidationError('invalid type for config key "%s"' % key)
            if not cls.config_validators[key](value):
                raise ValidationError('invalid value "%s" for config key "%s"' % (value, key))

    def __init__(self, contest, config):
        self.config = self.config_defaults.copy()
        self.config.update(config or {})
        self.contest = contest

    def update_participation(self, participation):
        cumtime = 0
        last = 0
        penalty = 0
        score = 0

        frozen_cumtime = 0
        frozen_last = 0
        frozen_penalty = 0
        frozen_score = 0
        frozen_time = participation.contest.frozen_time
        should_freeze = participation.contest.frozen_last_minutes > 0 and participation.virtual == 0

        format_data = {}

        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT MAX(cs.points) as `points`, (
                    SELECT MIN(csub.date)
                        FROM judge_contestsubmission ccs LEFT OUTER JOIN
                             judge_submission csub ON (csub.id = ccs.submission_id)
                        WHERE ccs.problem_id = cp.id AND ccs.participation_id = %s AND ccs.points = MAX(cs.points)
                ) AS `time`, cp.id AS `prob`, cp.points AS `max_points`
                FROM judge_contestproblem cp INNER JOIN
                     judge_contestsubmission cs ON (cs.problem_id = cp.id AND cs.participation_id = %s) LEFT OUTER JOIN
                     judge_submission sub ON (sub.id = cs.submission_id)
                GROUP BY cp.id, cp.points
            """, (participation.id, participation.id))

            for points, time, prob, max_points in cursor.fetchall():
                time = from_database_time(time)
                dt_second = (time - participation.start).total_seconds()
                dt = int(dt_second // 60)

                # An IE can have a submission result of `None`
                subs = participation.submissions.exclude(submission__result__isnull=True) \
                                                .exclude(submission__result__in=['IE', 'CE']) \
                                                .filter(problem_id=prob)
                if points:
                    # Submissions after the first AC do not count toward number of tries
                    tries = subs.filter(submission__date__lte=time).count()
                    penalty += max(tries - 1, 0) * self.config['penalty']
                    cumtime += dt
                    last = max(last, dt)
                    score += points
                else:
                    # We should always display tries even if the user has a score of 0
                    tries = subs.count()

                is_frozen_sub = False
                frozen_points = 0
                frozen_tries = 0
                frozen_time_sec = dt_second

                if should_freeze:
                    has_post_freeze = subs.filter(submission__date__gte=frozen_time).exists()
                    if not has_post_freeze:
                        frozen_points = points
                        frozen_tries = tries
                        if points:
                            frozen_penalty += max(tries - 1, 0) * self.config['penalty']
                            frozen_cumtime += dt
                            frozen_last = max(frozen_last, dt)
                            frozen_score += points
                    else:
                        best_frozen_sub = (
                            participation.submissions
                            .filter(problem_id=prob, submission__date__lt=frozen_time)
                            .order_by('-points', 'submission__date')
                            .values_list('points', 'submission__date')
                            .first()
                        )
                        if best_frozen_sub is not None and best_frozen_sub[0]:
                            bp_points, bp_time = best_frozen_sub
                            bp_dt_second = (bp_time - participation.start).total_seconds()
                            bp_dt = int(bp_dt_second // 60)
                            bp_tries = subs.filter(
                                submission__date__lt=frozen_time,
                                submission__date__lte=bp_time,
                            ).count()
                            frozen_points = bp_points
                            frozen_time_sec = bp_dt_second
                            frozen_penalty += max(bp_tries - 1, 0) * self.config['penalty']
                            frozen_cumtime += bp_dt
                            frozen_last = max(frozen_last, bp_dt)
                            frozen_score += bp_points
                            if bp_points >= max_points:
                                is_frozen_sub = False
                                frozen_tries = bp_tries
                            else:
                                is_frozen_sub = True
                                frozen_tries = subs.count()
                        else:
                            is_frozen_sub = True
                            frozen_points = 0
                            frozen_tries = subs.count()
                else:
                    frozen_points = points
                    frozen_tries = tries
                    if points:
                        frozen_penalty += max(tries - 1, 0) * self.config['penalty']
                        frozen_cumtime += dt
                        frozen_last = max(frozen_last, dt)
                        frozen_score += points

                format_data[str(prob)] = {
                    'time': dt_second,
                    'frozen_time': frozen_time_sec,
                    'points': points,
                    'frozen_points': frozen_points,
                    'tries': tries,
                    'frozen_tries': frozen_tries,
                    'is_frozen': is_frozen_sub,
                }

        participation.cumtime = max(cumtime + penalty, 0)
        participation.score = round(score, self.contest.points_precision)
        participation.tiebreaker = last  # field is sorted from least to greatest

        participation.frozen_cumtime = max(frozen_cumtime + frozen_penalty, 0)
        participation.frozen_score = round(frozen_score, self.contest.points_precision)
        participation.frozen_tiebreaker = frozen_last

        participation.format_data = format_data
        participation.save()

    def get_first_solves_and_total_ac(self, problems, participations, frozen=False):
        first_solves = {}
        total_ac = {}

        prefix = 'frozen_' if frozen else ''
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
                    points = format_data[prefix + 'points']
                    time = format_data.get('frozen_time', format_data['time']) if frozen else format_data['time']

                    if points == problem.points:
                        total_ac[problem_id] += 1

                        # Only acknowledge first solves for live participations
                        if participation.virtual == 0 and (min_time is None or min_time > time):
                            min_time = time
                            first_solves[problem_id] = participation.id

        return first_solves, total_ac

    def display_user_problem(self, participation, contest_problem, first_solves, frozen=False):
        format_data = (participation.format_data or {}).get(str(contest_problem.id))
        if format_data:
            # This prefix is used to help get the correct data from the format_data dictionary
            prefix = 'frozen_' if frozen else ''
            submissions_count = format_data[prefix + 'tries']

            points = format_data[prefix + 'points']
            pending = frozen and format_data.get('is_frozen') and points != contest_problem.points
            if not submissions_count and not pending:
                return mark_safe('<td></td>')

            first = points == contest_problem.points and first_solves.get(str(contest_problem.id)) == participation.id
            state = self.best_solution_state(points, contest_problem.points)
            if self.contest.run_pretests_only and contest_problem.is_pretested:
                state = 'pretest-' + state
            url = reverse('contest_user_submissions',
                          args=[self.contest.key, participation.user.user.username, contest_problem.problem.code])
            if pending:
                state = 'frozen'
                icon, label = self.pending_icon, _('Frozen')
            elif first:
                state = 'first-solve ' + state
                icon, label = 'star', _('Solved first')
            elif points == contest_problem.points:
                icon, label = 'check', _('Solved')
            elif points:
                icon, label = 'adjust', _('Partial score')
            else:
                icon, label = 'times', _('Tried, incorrect')
            if not submissions_count:
                return format_html(
                    '<td class="{state}"><a href="{url}" title="{label}">'
                    '<i class="fa fa-{icon}" aria-hidden="true"></i>'
                    '<span class="visually-hidden">{label}</span></a></td>',
                    state=state, url=url, label=label, icon=icon,
                )
            attempts = ngettext('%(count)d try', '%(count)d tries', submissions_count) % {'count': submissions_count}
            tries = format_html(
                '<span class="attempt-count" title="{0}, {1}">'
                '<span class="visually-hidden">{0}, {1}</span>'
                '<span aria-hidden="true"><i class="fa fa-{2}"></i> {3}</span></span>',
                label, attempts, icon, submissions_count,
            )

            if not points or pending:
                return format_html(
                    '<td class="{state}"><a href="{url}">{tries}</a></td>',
                    state=state,
                    url=url,
                    tries=tries,
                )

            display_time = format_data.get('frozen_time', format_data['time']) if frozen else format_data['time']
            return format_html(
                ('<td class="{state}">'
                 '<a href="{url}"><div class="solving-time-minute">{minute}′</div>'
                 '<div class="solving-time">{time}</div>{tries}</a></td>'),
                state=state,
                url=url,
                tries=tries,
                minute=int(display_time // 60),
                time=nice_repr(timedelta(seconds=display_time), 'noday'),
            )
        else:
            return mark_safe('<td></td>')

    def display_participation_result(self, participation, frozen=False):
        if frozen:
            points = participation.frozen_score
            cumtime = participation.frozen_cumtime
        else:
            points = participation.score
            cumtime = participation.cumtime
        return format_html(
            ('<td class="user-points"><a href="{url}">{points}</a></td>'
             '<td class="user-penalty">{cumtime}</td>'),
            url=reverse('contest_all_user_submissions',
                        args=[self.contest.key, participation.user.user.username]),
            points=floatformat(points, -self.contest.points_precision),
            cumtime=floatformat(cumtime, 0),
        )

    def get_label_for_problem(self, index):
        index += 1
        ret = ''
        while index > 0:
            ret += chr((index - 1) % 26 + 65)
            index = (index - 1) // 26
        return ret[::-1]

    def get_short_form_display(self):
        yield _('The maximum score submission for each problem will be used.')

        penalty = self.config['penalty']
        if penalty:
            yield ngettext(
                'Each submission before the first maximum score submission will incur a **penalty of %d minute**.',
                'Each submission before the first maximum score submission will incur a **penalty of %d minutes**.',
                penalty,
            ) % penalty
            yield _('Ties will be broken by the sum of the last score altering submission time on problems with '
                    'a non-zero score (including penalty), followed by the time of the last score altering submission.')
        else:
            yield _('Ties will be broken by the sum of the last score altering submission time on problems with '
                    'a non-zero score, followed by the time of the last score altering submission.')

        if self.contest.frozen_last_minutes:
            yield ngettext(
                'The scoreboard will be frozen in the **last %d minute**.',
                'The scoreboard will be frozen in the **last %d minutes**.',
                self.contest.frozen_last_minutes,
            ) % self.contest.frozen_last_minutes
