import datetime

from django.conf import settings
from django.db.models import Case, Count, DateField, F, Q, Value, When
from django.db.models.functions import Cast
from django.http import HttpResponseForbidden, JsonResponse
from django.http.response import HttpResponseBadRequest
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext_lazy as _

from judge.models import Language, Problem, Submission
from judge.utils.stats import get_bar_chart, get_pie_chart, get_stacked_bar_chart


MAX_STATS_SPAN = datetime.timedelta(days=366 * 5)


def generate_day_labels(start_date, end_date, utc_offset):
    start_day = (start_date + utc_offset).date()
    end_day = (end_date + utc_offset).date()
    num_days = (end_day - start_day).days + 1

    return [(start_day + datetime.timedelta(days=i)).isoformat() for i in range(num_days)]


def queue_time_chart(submissions):
    bounds = (1, 2, 5, 10, 30, 60, 120, 300, 600)
    labels = ('0s - 1s', '1s - 2s', '2s - 5s', '5s - 10s', '10s - 30s',
              '30s - 1min', '1min - 2min', '2min - 5min', '5min - 10min', '> 10min')
    bucket = Case(*(
        When(elapsed__lte=datetime.timedelta(seconds=limit), then=Value(index))
        for index, limit in enumerate(bounds)
    ), default=Value(len(bounds)))
    counts = dict(
        submissions.filter(judged_date__gte=F('date'), rejudged_date__isnull=True)
        .annotate(elapsed=F('judged_date') - F('date'), bucket=bucket)
        .values('bucket').annotate(total=Count('pk')).order_by().values_list('bucket', 'total'),
    )
    return get_bar_chart([(label, counts.get(index, 0)) for index, label in enumerate(labels)])


def submission_data(start_date, end_date, utc_offset, days_labels):
    queryset = Submission.objects.filter(date__gte=start_date, date__lte=end_date)

    submissions = (
        queryset.annotate(date_only=Cast(F('date') + utc_offset, DateField()))
        .values('date_only', 'result').annotate(count=Count('result')).values_list('date_only', 'result', 'count')
    )

    language_id_to_name = {id: name for id, name in Language.objects.values_list('id', 'name')}
    languages = (
        queryset.values('language_id').annotate(count=Count('language_id'))
        .filter(count__gt=0).order_by('-count').values_list('language_id', 'count')
    )
    languages = [(language_id_to_name[id], count) for id, count in languages]

    results = (
        queryset.values('result').annotate(count=Count('result'))
        .filter(count__gt=0).order_by('-count').values_list('result', 'count')
    )
    results = [(str(Submission.USER_DISPLAY_CODES[res]), count) for (res, count) in results]

    day_index = {label: i for i, label in enumerate(days_labels)}
    num_days = len(days_labels)
    result_order = ['AC', 'WA', 'TLE', 'CE', 'ERR']
    result_data = {result: [0] * num_days for result in result_order}

    for date, result, count in submissions:
        idx = day_index.get(date.isoformat())
        if idx is not None:
            result_data[result if result in result_order else 'ERR'][idx] += count

    return {
        'by_day': get_stacked_bar_chart(days_labels, result_data, settings.DMOJ_STATS_SUBMISSION_RESULT_COLORS),
        'by_language': get_pie_chart(languages),
        'result': get_pie_chart(results),
        'queue_time': queue_time_chart(queryset),
    }


def organization_data(start_date, end_date, utc_offset, days_labels):
    submissions = (
        Submission.objects.filter(date__gte=start_date, date__lte=end_date)
        .filter(Q(problem__is_organization_private=True) | Q(contest_object__is_organization_private=True))
        .annotate(date_only=Cast(F('date') + utc_offset, DateField()))
        .values('date_only', 'result').annotate(count=Count('result')).values_list('date_only', 'result', 'count')
    )

    day_index = {label: i for i, label in enumerate(days_labels)}
    num_days = len(days_labels)
    result_order = ['AC', 'WA', 'TLE', 'CE', 'ERR']
    result_data = {result: [0] * num_days for result in result_order}

    for date, result, count in submissions:
        idx = day_index.get(date.isoformat())
        if idx is not None:
            result_data[result if result in result_order else 'ERR'][idx] += count

    org_data = get_stacked_bar_chart(days_labels, result_data, settings.DMOJ_STATS_SUBMISSION_RESULT_COLORS)

    problems = (
        Problem.objects.filter(date__gte=start_date, date__lte=end_date, is_organization_private=True)
        .annotate(date_only=Cast(F('date') + utc_offset, DateField()))
        .values('date_only').annotate(count=Count('date_only')).values_list('date_only', 'count')
    )

    problems_dataset = {
        'label': _('New Problems'),
        'type': 'line',
        'fill': False,
        'data': [0] * num_days,
        'backgroundColor': '#023e8a',
        'borderColor': '#03045e',
        'yAxisID': 'yRightAxis',
    }

    for date_only, count in problems:
        idx = day_index.get(date_only.isoformat())
        if idx is not None:
            problems_dataset['data'][idx] += count

    org_data['datasets'].insert(0, problems_dataset)

    return {
        'org_by_day': org_data,
    }


def all_data(request):
    if request.method != 'POST' or not request.user.is_superuser:
        return HttpResponseForbidden()

    # start_date and end_date are in UTC timezone
    # utc_offset is required for properly converting the dates to user's local timezone
    start_date = request.POST.get('start_date')
    end_date = request.POST.get('end_date')
    utc_offset = request.POST.get('utc_offset')
    if not start_date or not end_date or not utc_offset:
        return HttpResponseBadRequest()

    try:
        start_date = parse_datetime(start_date)
        end_date = parse_datetime(end_date)
        if start_date is None or end_date is None or (start_date.tzinfo is None) != (end_date.tzinfo is None):
            return HttpResponseBadRequest()
        if start_date.tzinfo is None:
            start_date = start_date.replace(tzinfo=datetime.timezone.utc)
            end_date = end_date.replace(tzinfo=datetime.timezone.utc)
        else:
            start_date = start_date.astimezone(datetime.timezone.utc)
            end_date = end_date.astimezone(datetime.timezone.utc)
        if not datetime.timedelta(0) <= end_date - start_date <= MAX_STATS_SPAN:
            return HttpResponseBadRequest()
        offset_minutes = int(utc_offset)
        if not -840 <= offset_minutes <= 840:
            return HttpResponseBadRequest()
        utc_offset = datetime.timedelta(minutes=offset_minutes)
        days_labels = generate_day_labels(start_date, end_date, utc_offset)
    except (ValueError, OverflowError):
        return HttpResponseBadRequest()

    return JsonResponse({
        **submission_data(start_date, end_date, utc_offset, days_labels),
        **organization_data(start_date, end_date, utc_offset, days_labels),
    })
