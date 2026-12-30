from collections import Counter
from math import e

from django.conf import settings
from django.core.cache import cache
from django.db.models import Case, CharField, Count, ExpressionWrapper, F, Q, Value, When
from django.db.models.fields import FloatField
from django.utils import timezone
from django.utils.translation import gettext_noop

from judge.models import Problem, Submission

__all__ = ['contest_completed_ids', 'get_result_data', 'statement_context', 'user_completed_ids',
           'user_editable_ids', 'user_tester_ids']


def statement_context(problem, translated, language):
    statement = translated or problem
    return {
        'problem_name': statement.name,
        'language': language if translated else settings.LANGUAGE_CODE,
        'description': statement.description,
        'sample_input': statement.sample_input or problem.sample_input,
        'sample_output': statement.sample_output or problem.sample_output,
        'translated': translated is not None,
    }


def user_tester_ids(profile):
    return set(Problem.testers.through.objects.filter(profile=profile).values_list('problem_id', flat=True))


def user_editable_ids(profile):
    return set(Problem.get_editable_problems(profile.user).values_list('id', flat=True))


def contest_completed_ids(participation):
    key = 'contest_complete:%d' % participation.id
    result = cache.get(key)
    if result is None:
        result = set(participation.submissions.filter(submission__result='AC', points__gte=F('problem__points'))
                     .values_list('problem__problem_id', flat=True).distinct())
        cache.set(key, result, 86400)
    return result


def user_completed_ids(profile):
    key = 'user_complete:%d' % profile.id
    result = cache.get(key)
    if result is None:
        result = set(Submission.objects.filter(user=profile, result='AC', case_points__gte=F('case_total'))
                     .values_list('problem_id', flat=True).distinct())
        cache.set(key, result, 86400)
    return result


def contest_attempted_ids(participation):
    key = 'contest_attempted:%s' % participation.id
    result = cache.get(key)
    if result is None:
        result = set(participation.submissions.values_list('problem__problem_id', flat=True).distinct())
        cache.set(key, result, 86400)
    return result


def user_attempted_ids(profile):
    key = 'user_attempted:%s' % profile.id
    result = cache.get(key)
    if result is None:
        result = set(profile.submission_set.values_list('problem_id', flat=True).distinct())
        cache.set(key, result, 86400)
    return result


ERROR_RESULTS = ('MLE', 'OLE', 'IR', 'RTE', 'AB', 'IE')
PARTIAL_ACCEPT = Q(status='D', result='AC') & ~Q(case_points=F('case_total'))
UNCLASSIFIED = ~Q(status__in=Submission.STATUS_CODES) | (Q(status='D') & ~Q(result__in=Submission.RESULT_CODES))


def submission_status_filter(codes):
    """Match the displayed outcome, keeping old AC links inclusive of partial accepts."""
    states = codes.difference({'PENDING', 'PA', 'AC_ONLY', 'UNCLASSIFIED'})
    if 'PENDING' in codes:
        states.update(Submission.IN_PROGRESS_GRADING_STATUS)
    # A previous verdict can outlive its completed state during a rejudge.
    matches = (Q(status__in=states.intersection(Submission.STATUS_CODES)) |
               Q(status='D', result__in=states.intersection(Submission.RESULT_CODES)))
    if 'PA' in codes:
        matches |= PARTIAL_ACCEPT
    if 'AC_ONLY' in codes:
        matches |= Q(status='D', result='AC', case_points=F('case_total'))
    if 'UNCLASSIFIED' in codes:
        matches |= UNCLASSIFIED
    return matches


def submission_outcome():
    """Mirror Submission.display_outcome, including a verdict left over during a rejudge."""
    return Case(
        When(status__in=Submission.IN_PROGRESS_GRADING_STATUS, then=Value('PENDING')),
        When(PARTIAL_ACCEPT, then=Value('PA')),
        When(UNCLASSIFIED, then=Value('OTHER')),
        When(status='D', then=F('result')),
        default=F('status'), output_field=CharField(),
    )


def result_data_from_counts(counts, *, split_short_circuits=False):
    """Group displayed verdicts. Cached feed labels must stay language neutral."""
    total = sum(counts.values())
    categories = [
        {'code': 'AC', 'name': gettext_noop('Accepted'), 'count': counts['AC']},
        {'code': 'PA', 'name': gettext_noop('Partial score'), 'count': counts['PA']},
        {'code': 'WA', 'name': gettext_noop('Wrong'), 'count': counts['WA']},
        {'code': 'CE', 'name': gettext_noop('Compile Error'), 'count': counts['CE']},
        {'code': 'TLE', 'name': gettext_noop('Timeout'), 'count': counts['TLE']},
        {'code': 'ERR', 'name': gettext_noop('Error'), 'count': sum(counts[code] for code in ERROR_RESULTS)},
    ]
    if split_short_circuits:
        categories.append({'code': 'SC', 'name': gettext_noop('Short Circuited'), 'count': counts['SC']})
    categories.append({'code': 'PENDING', 'name': gettext_noop('Pending'), 'count': counts['PENDING']})
    remaining = total - sum(entry['count'] for entry in categories)
    categories.append({'code': 'OTHER', 'name': gettext_noop('Other'), 'count': remaining})
    return {'categories': categories, 'total': total}


def get_result_data(*args, **kwargs):
    if args:
        submissions = args[0]
        if kwargs:
            raise ValueError("Can't pass both queryset and keyword filters")
    else:
        submissions = Submission.objects.filter(**kwargs) if kwargs is not None else Submission.objects
    raw = submissions.values(outcome=submission_outcome()).annotate(count=Count('pk')).values_list('outcome', 'count')
    return result_data_from_counts(Counter(dict(raw)))


def hot_problems(duration, limit):
    cache_key = 'hot_problems:%d:%d' % (duration.total_seconds(), limit)
    qs = cache.get(cache_key)
    if qs is None:
        qs = Problem.get_public_problems() \
                    .filter(submission__date__gt=timezone.now() - duration, points__gt=0)
        qs0 = qs.annotate(k=Count('submission__user', distinct=True)).order_by('-k').values_list('k', flat=True)

        if not qs0 or not qs0[0]:
            return []
        # make this an aggregate
        mx = float(qs0[0])

        qs = qs.annotate(unique_user_count=Count('submission__user', distinct=True))
        # fix braindamage in excluding CE
        qs = qs.annotate(submission_volume=Count(Case(
            When(submission__result='AC', then=1),
            When(submission__result='WA', then=1),
            When(submission__result='IR', then=1),
            When(submission__result='RTE', then=1),
            When(submission__result='TLE', then=1),
            When(submission__result='OLE', then=1),
            output_field=FloatField(),
        )))
        qs = qs.annotate(ac_volume=Count(Case(
            When(submission__result='AC', then=1),
            output_field=FloatField(),
        )))
        qs = qs.filter(unique_user_count__gt=max(mx / 3.0, 1))

        ac_ratio = Case(
            When(submission_volume__gt=0, then=0.4 * F('ac_volume') / F('submission_volume')),
            default=Value(0.0),
            output_field=FloatField(),
        )
        qs = qs.annotate(ordering=ExpressionWrapper(
            0.5 * F('points') * (ac_ratio + 0.6 * F('ac_rate')) +
            100 * e ** (F('unique_user_count') / mx), output_field=FloatField(),
        )).order_by('-ordering').defer('description')[:limit]

        cache.set(cache_key, qs, 900)
    return qs
