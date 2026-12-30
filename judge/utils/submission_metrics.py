from decimal import Decimal, ROUND_HALF_UP

from django.utils.formats import number_format
from django.utils.html import format_html


def _format_decimal(value, precision=None):
    if precision is not None:
        value = value.quantize(precision, rounding=ROUND_HALF_UP)
    return number_format(format(value.normalize(), 'f'))


def submission_points(value):
    if value is None:
        return '—'
    return _format_decimal(Decimal(str(value)), Decimal('0.001'))


def _measurement(value, precision):
    if precision is not None and 0 < value < precision:
        return '< ' + number_format(precision)
    return _format_decimal(value, precision)


def time_limit_s(seconds):
    # A limit is a constraint. Preserve its precision even below a millisecond.
    return _format_decimal(Decimal(str(seconds))) + ' s'


def _milliseconds(seconds, precision):
    if seconds is None:
        return '—'
    value = _measurement(Decimal(str(seconds)) * 1000, precision)
    return format_html('<span>{}<span class="metric-unit"> ms</span></span>', value)


def time_limit_ms(seconds):
    return _milliseconds(seconds, precision=None)


def execution_time_ms(seconds):
    return _milliseconds(seconds, precision=Decimal('1'))


def _memory(kib, precision, plain=False):
    if kib is None:
        return '—'
    # Use the same binary conversion as problem memory limits.
    value = _measurement(Decimal(str(kib)) / 1024, precision)
    if plain:
        return value + ' MB'
    original = number_format(int(kib) if kib == int(kib) else kib)
    return format_html('<span title="{} KiB">{}<span class="metric-unit"> MB</span></span>', original, value)


def memory_mb(kib):
    return _memory(kib, precision=Decimal('0.1'))


def memory_limit_mb(kib, plain=False):
    return _memory(kib, precision=None, plain=plain)
