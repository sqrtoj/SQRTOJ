from django.db.models import Count, F, Max, Q, Window
from django.db.models.functions import FirstValue

from judge.models import Submission
from judge.utils.submission_visibility import get_visible_submission_contest_ids


SOLVED = Q(status='D', result='AC', case_points__gte=F('case_total'))
REPORT_FIELDS = ('id', 'problem_id', 'status', 'result', 'case_points', 'case_total')


def practice_attempts(profile, problem_ids=None):
    """Only show released results here, even when full personal history is available."""
    attempts = Submission.objects.filter(user=profile, is_pretested=False)
    if problem_ids is not None:
        attempts = attempts.filter(problem_id__in=problem_ids)
    contest_ids = set(attempts.exclude(contest_object=None).order_by().values_list('contest_object_id', flat=True)
                      .distinct())
    visible = Q(contest_object=None)
    if contest_ids:
        visible |= Q(contest_object_id__in=get_visible_submission_contest_ids(profile.user, contest_ids))
    return attempts.filter(visible).order_by('-date', '-pk')


class PracticeHistory:
    """One row per attempted problem, shared by filtering, ordering and the visible reports."""

    def __init__(self, attempts):
        self.attempts = attempts
        # A correlated ORDER BY date LIMIT 1 can scan the entire date index for each untried problem.
        partition = F('problem_id')
        rows = attempts.order_by().annotate(
            report_id=Window(FirstValue('pk'), partition_by=partition, order_by=[F('date').desc(), F('pk').desc()]),
            latest=Window(Max('date'), partition_by=partition),
            completed=Window(Count('pk', filter=SOLVED), partition_by=partition),
        ).values_list('problem_id', 'report_id', 'completed', 'latest').order_by('-latest', '-report_id').distinct()
        self.reports = {}
        self.solved = set()
        for problem_id, report_id, completed, _ in rows:
            self.reports[problem_id] = report_id
            if completed:
                self.solved.add(problem_id)

    def page_context(self, problems):
        ids = {problem.pk for problem in problems}
        public = {problem.pk for problem in problems if problem.is_public and not problem.is_organization_private}
        report_ids = [self.reports[pk] for pk in public & self.reports.keys()]
        reports = self.attempts.filter(pk__in=report_ids).only(*REPORT_FIELDS).order_by()
        return {
            'attempted_problems': ids & self.reports.keys(),
            'completed_problem_ids': ids & self.solved,
            'reports': {report.problem_id: report for report in reports},
        }


def attempt_summary(profile, problem, *, can_resume):
    attempts = practice_attempts(profile, [problem.pk])
    latest = attempts.only(*REPORT_FIELDS).first()
    if not latest:
        return None
    summary = attempts.aggregate(count=Count('pk'), solved=Count('pk', filter=SOLVED))
    best = latest if latest.has_case_score else None
    if summary['count'] > 1:
        scored = attempts.filter(status='D', result__isnull=False, case_total__gt=0).exclude(
            result__in=('', 'AB', 'CE', 'IE'),
        )
        best = scored.order_by((F('case_points') / F('case_total')).desc(), '-date', '-pk').only(
            'id', 'case_points', 'case_total',
        ).first()

    resume = None
    if can_resume:
        resume = attempts.filter(
            source__isnull=False, language__file_only=False, language__in=problem.usable_languages,
        ).exclude(source__source='').values_list('pk', flat=True).first()
    return {**summary, 'latest': latest, 'best': best, 'resume': resume}
