from collections import defaultdict
from math import e
from random import randrange

from django.core.cache import cache
from django.db.models import Case, Count, ExpressionWrapper, F, Value, When
from django.db.models.fields import FloatField
from django.utils import timezone
from django.utils.translation import gettext_noop

from judge.models import Problem, Submission

__all__ = ['contest_completed_ids', 'get_result_data', 'user_completed_ids', 'user_editable_ids', 'user_tester_ids']


def random_problem_code(queryset):
    codes = queryset.order_by('code').values_list('code', flat=True)
    count = codes.count()
    if not count:
        return None
    offset = randrange(count)
    code = codes[offset:offset + 1].first()
    if code is None and offset:
        # A matching problem disappeared between the count and the lookup.
        return codes.first()
    return code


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


def _completed_submissions(profile):
    return Submission.objects.filter(user=profile, result='AC', case_points__gte=F('case_total'))


def last_unfinished_problem(user, language):
    visible = Problem.get_visible_problems(user)
    attempts = (Submission.objects.filter(user=user.profile, problem__in=visible)
                .exclude(problem_id__in=_completed_submissions(user.profile).values('problem_id'))
                .order_by('-date', '-id'))
    return (Problem.objects.filter(pk=attempts.values('problem_id')[:1]).add_i18n_name(language)
            .values('code', 'i18n_name').first())


def user_completed_ids(profile):
    key = 'user_complete:%d' % profile.id
    result = cache.get(key)
    if result is None:
        result = set(_completed_submissions(profile)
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


def _get_result_data(results):
    return {
        'categories': [
            # Using gettext_noop here since this will be tacked into the cache, so it must be language neutral.
            # The caller, SubmissionList.get_result_data will run gettext on the name.
            {'code': 'AC', 'name': gettext_noop('Accepted'), 'count': results['AC']},
            {'code': 'WA', 'name': gettext_noop('Wrong'), 'count': results['WA']},
            {'code': 'CE', 'name': gettext_noop('Compile Error'), 'count': results['CE']},
            {'code': 'TLE', 'name': gettext_noop('Timeout'), 'count': results['TLE']},
            {'code': 'ERR', 'name': gettext_noop('Error'),
             'count': results['MLE'] + results['OLE'] + results['IR'] + results['RTE'] + results['AB'] + results['IE']},
        ],
        'total': sum(results.values()),
    }


def get_result_data(*args, **kwargs):
    if args:
        submissions = args[0]
        if kwargs:
            raise ValueError("Can't pass both queryset and keyword filters")
    else:
        submissions = Submission.objects.filter(**kwargs) if kwargs is not None else Submission.objects
    raw = submissions.values('result').annotate(count=Count('result')).values_list('result', 'count')
    return _get_result_data(defaultdict(int, raw))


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
