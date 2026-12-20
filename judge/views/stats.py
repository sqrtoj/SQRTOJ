import datetime
from collections import Counter

import pytz
from django.conf import settings
from django.db.models import BooleanField, Case, Count, F, FloatField, IntegerField, Q, Value, When
from django.db.models.functions import Cast
from django.http import HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext_lazy as _

from judge.models import Problem, Submission
from judge.utils.local_dates import local_day_counts
from judge.utils.problems import ERROR_RESULTS, submission_outcome
from judge.utils.stats import get_bar_chart, get_pie_chart, get_stacked_bar_chart

MAX_STATS_SPAN = datetime.timedelta(days=366 * 5)
DAILY_GROUPS = ('AC', 'PA', 'WA', 'TLE', 'CE', 'ERR', 'OTHER', 'PENDING')
GROUP_NAMES = {'PA': _('Partial score'), 'OTHER': _('Other'), 'PENDING': _('Pending')}


def generate_day_labels(start_date, end_date, zone):
    def local_day(instant):
        if isinstance(zone, datetime.timedelta):
            return (instant + zone).date()
        return instant.astimezone(zone).date()

    start_day, end_day = local_day(start_date), local_day(end_date)
    return [(start_day + datetime.timedelta(days=i)).isoformat() for i in range((end_day - start_day).days + 1)]


def result_group(code):
    if code in ERROR_RESULTS:
        return 'ERR'
    return code if code in DAILY_GROUPS else 'OTHER'


def daily_chart(labels, series):
    chart = get_stacked_bar_chart(labels, series, settings.DMOJ_STATS_SUBMISSION_RESULT_COLORS)
    for dataset in chart['datasets']:
        code = dataset['code'] = dataset['label']
        if code in ('PENDING', 'OTHER'):
            dataset['label'] = GROUP_NAMES[code]
    return chart


def queue_times(queryset):
    # Count intervals in SQL instead of sending every attempt's duration to Python.
    limits = (1, 2, 5, 10, 30, 60, 120, 300, 600)
    labels = ('0s - 1s', '1s - 2s', '2s - 5s', '5s - 10s', '10s - 30s',
              '30s - 1min', '1min - 2min', '2min - 5min', '5min - 10min', '> 10min')
    bucket = Case(
        *(When(seconds__lte=limit, then=Value(index)) for index, limit in enumerate(limits)),
        default=Value(len(limits)), output_field=IntegerField(),
    )
    counts = dict(
        queryset.filter(judged_date__gte=F('date'), rejudged_date__isnull=True).order_by()
        .annotate(seconds=Cast(F('judged_date') - F('date'), FloatField()) / 1000000.0)
        .values(bucket=bucket).annotate(count=Count('pk')).values_list('bucket', 'count'),
    )
    return get_bar_chart([(label, counts.get(index, 0)) for index, label in enumerate(labels)])


def report_data(start_date, end_date, zone, labels):
    queryset = Submission.objects.filter(date__gte=start_date, date__lte=end_date)
    private = Q(problem__is_organization_private=True) | Q(contest_object__is_organization_private=True)
    submissions = queryset.annotate(
        outcome=submission_outcome(),
        organization_only=Case(When(private, then=Value(True)), default=Value(False), output_field=BooleanField()),
    )
    positions = {label: index for index, label in enumerate(labels)}
    daily = {code: [0] * len(labels) for code in DAILY_GROUPS}
    organization = {code: [0] * len(labels) for code in DAILY_GROUPS}
    languages = Counter()
    totals = Counter()

    # One snapshot for all breakdowns, even when the judge finishes an attempt mid-request.
    rows = local_day_counts(submissions, zone, 'outcome', 'organization_only', 'language__name')
    for day, outcome, organization_only, language, count in rows:
        index = positions[day.isoformat()]
        code = outcome or 'D'
        group = result_group(code)
        daily[group][index] += count
        if organization_only:
            organization[group][index] += count
        languages[language] += count
        totals[code] += count

    verdicts = totals.most_common()
    names = {**Submission.USER_DISPLAY_CODES, **GROUP_NAMES}
    result = get_pie_chart([(names.get(code, code), count) for code, count in verdicts])
    result['groups'] = [result_group(code) for code, count in verdicts]

    org_chart = daily_chart(labels, organization)
    problems = Problem.objects.filter(date__gte=start_date, date__lte=end_date, is_organization_private=True)
    created = [0] * len(labels)
    for day, count in local_day_counts(problems, zone):
        created[positions[day.isoformat()]] = count
    org_chart['datasets'].insert(0, {'code': 'PROBLEMS', 'label': _('New Problems'), 'data': created})
    return {
        'by_day': daily_chart(labels, daily),
        'org_by_day': org_chart,
        'by_language': get_pie_chart(languages.most_common()),
        'result': result,
        'queue_time': queue_times(queryset),
    }


def report_zone(params):
    # Keep offset-only clients working. A named zone uses each instant's historical offset.
    if 'timezone' in params:
        return pytz.timezone(params['timezone'])
    minutes = int(params.get('utc_offset', ''))
    if not -840 <= minutes <= 840:
        raise ValueError('Invalid offset')
    return datetime.timedelta(minutes=minutes)


def all_data(request):
    if request.method != 'POST' or not request.user.is_superuser:
        return HttpResponseForbidden()

    if any(len(request.POST.getlist(key)) > 1 for key in ('start_date', 'end_date', 'timezone', 'utc_offset')):
        return HttpResponseBadRequest()
    try:
        start_date = parse_datetime(request.POST.get('start_date', ''))
        end_date = parse_datetime(request.POST.get('end_date', ''))
        if start_date is None or end_date is None or (start_date.tzinfo is None) != (end_date.tzinfo is None):
            return HttpResponseBadRequest()
        if start_date.tzinfo is None:
            start_date = start_date.replace(tzinfo=datetime.timezone.utc)
            end_date = end_date.replace(tzinfo=datetime.timezone.utc)
        else:
            start_date = start_date.astimezone(datetime.timezone.utc)
            end_date = end_date.astimezone(datetime.timezone.utc)
        if not datetime.timedelta(0) <= end_date - start_date <= MAX_STATS_SPAN or start_date.year < 1000:
            return HttpResponseBadRequest()
        zone = report_zone(request.POST)
        labels = generate_day_labels(start_date, end_date, zone)
    except (ValueError, OverflowError, pytz.UnknownTimeZoneError):
        return HttpResponseBadRequest()

    return JsonResponse(report_data(start_date, end_date, zone, labels))
