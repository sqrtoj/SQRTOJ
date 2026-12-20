from collections import Counter
from datetime import datetime, time, timedelta

import pytz
from django.db import connection
from django.db.models import Count, DateField, F, Max, Min
from django.db.models.functions import Cast, TruncDate
from django.utils import timezone


def local_day_bounds(value):
    """Return the two local midnights as an indexable, half-open interval."""
    day = datetime.strptime(value, '%Y-%m-%d').date()
    if day.isoformat() != value or day.year < 1000:
        raise ValueError('Invalid submission date')

    def midnight(date):
        start = datetime.combine(date, time.min)
        try:
            return timezone.make_aware(start)
        except pytz.AmbiguousTimeError:
            # Include both copies of a repeated midnight.
            return min(timezone.make_aware(start, is_dst=dst) for dst in (True, False))
        except pytz.NonExistentTimeError:
            return max(timezone.make_aware(start, is_dst=dst) for dst in (True, False))

    return midnight(day), midnight(day + timedelta(days=1))


def _count_in_python(queryset, zone, fields):
    rows = queryset.values_list('date', *fields).iterator()
    counts = Counter((date.astimezone(zone).date(), *keys) for date, *keys in rows)
    for key, count in counts.items():
        yield (*key, count)


def local_day_counts(queryset, zone, *fields):
    """Group submissions or problems by local date, with optional breakdowns."""
    queryset = queryset.order_by()
    check_zone = False
    if isinstance(zone, timedelta):
        # Older statistics clients send only an offset in minutes.
        day = Cast(F('date') + zone, DateField())
    else:
        check_zone = connection.vendor == 'mysql' and str(zone) != connection.timezone_name
        if check_zone and not connection.features.has_zoneinfo_database:
            yield from _count_in_python(queryset, zone, fields)
            return
        day = TruncDate('date', tzinfo=zone)

    groups = queryset.annotate(local_day=day).values('local_day', *fields).annotate(count=Count('id'))
    if not check_zone:
        yield from groups.values_list('local_day', *fields, 'count').iterator()
        return

    # MySQL can return NULL for one missing zone or silently leave an out-of-range
    # instant in UTC. Check both ends before publishing any part of the report.
    groups = groups.annotate(first=Min('date'), last=Max('date'))
    verified = []
    rows = groups.values_list('local_day', *fields, 'count', 'first', 'last').iterator()
    for date, *keys, count, first, last in rows:
        if date != first.astimezone(zone).date() or date != last.astimezone(zone).date():
            yield from _count_in_python(queryset, zone, fields)
            return
        verified.append((date, *keys, count))
    yield from verified
