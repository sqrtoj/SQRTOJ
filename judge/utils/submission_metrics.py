from decimal import Decimal, ROUND_HALF_UP

from django.utils.formats import number_format
from django.utils.html import format_html


def _format_decimal(value, precision):
    rounded = value.quantize(precision, rounding=ROUND_HALF_UP)
    return number_format(format(rounded, 'f').rstrip('0').rstrip('.'))


def submission_points(value):
    if value is None:
        return '—'
    return _format_decimal(Decimal(str(value)), Decimal('0.001'))


def _measurement(value):
    precision = Decimal('0.01')
    if 0 < value < precision:
        return '< ' + number_format(precision)
    return _format_decimal(value, precision)


def time_limit_s(seconds):
    # A limit is a constraint. Preserve its precision even below a millisecond.
    return number_format(format(Decimal(str(seconds)).normalize(), 'f')) + ' s'


def execution_time_ms(seconds):
    if seconds is None:
        return '—'
    value = _measurement(Decimal(str(seconds)) * 1000)
    return format_html('<span>{}<span class="metric-unit"> ms</span></span>', value)


def memory_mb(kib, plain=False):
    if kib is None:
        return '—'
    # Use the same binary conversion as problem memory limits.
    value = _measurement(Decimal(str(kib)) / 1024)
    if plain:
        return value + ' MB'
    original = number_format(int(kib) if kib == int(kib) else kib)
    return format_html('<span title="{} KiB">{}<span class="metric-unit"> MB</span></span>', original, value)
