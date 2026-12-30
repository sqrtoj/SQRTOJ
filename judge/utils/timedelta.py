import datetime

from django.utils.translation import ngettext, npgettext, pgettext


def nice_repr(timedelta, display='long', sep=', '):
    """
    Turns a datetime.timedelta object into a nice string repr.

    display can be 'minimal', 'short' or 'long' [default].

    >>> from datetime import timedelta as td
    >>> nice_repr(td(days=1, hours=2, minutes=3, seconds=4))
    '1 day, 2 hours, 3 minutes, 4 seconds'
    >>> nice_repr(td(days=1, seconds=1), 'minimal')
    '1d, 1s'
    """

    assert isinstance(timedelta, datetime.timedelta), 'First argument must be a timedelta.'

    negative = timedelta < datetime.timedelta(0)
    prefix = '-' if negative else ''
    abs_td = -timedelta if negative else timedelta

    result = []

    weeks = abs_td.days // 7
    days = abs_td.days % 7
    hours = abs_td.seconds // 3600
    minutes = (abs_td.seconds % 3600) // 60
    seconds = abs_td.seconds % 60

    if display == 'simple-no-seconds':
        days += weeks * 7
        if days:
            if hours or minutes:
                return prefix + '%d day%s %d:%02d' % (days, 's'[days == 1:], hours, minutes)
            return prefix + '%d day%s' % (days, 's'[days == 1:])
        else:
            return prefix + '%d:%02d' % (hours, minutes)
    elif display == 'sql':
        days += weeks * 7
        return prefix + '%d %02d:%02d:%02d' % (days, hours, minutes, seconds)
    elif display == 'simple':
        days += weeks * 7
        if days:
            return prefix + '%d day%s %02d:%02d:%02d' % (days, 's'[days == 1:], hours, minutes, seconds)
        else:
            return prefix + '%02d:%02d:%02d' % (hours, minutes, seconds)
    elif display == 'localized':
        days += weeks * 7
        if days:
            return prefix + npgettext('time format with day', '%d day %h:%m:%s', '%d days %h:%m:%s', days) \
                .replace('%d', str(days)).replace('%h', '%02d' % hours).replace('%m', '%02d' % minutes) \
                .replace('%s', '%02d' % seconds)
        else:
            return prefix + pgettext('time format without day', '%h:%m:%s') \
                .replace('%h', '%02d' % hours).replace('%m', '%02d' % minutes).replace('%s', '%02d' % seconds)
    elif display in ('localized-countdown', 'localized-duration'):
        days += weeks * 7
        countdown = display == 'localized-countdown'
        result = []
        if days:
            result.append(ngettext('%d day', '%d days', days) % days)
        if hours or countdown:
            result.append(ngettext('%d hour', '%d hours', hours) % hours)
        if minutes or countdown:
            result.append(ngettext('%d minute', '%d minutes', minutes) % minutes)
        if seconds or countdown or not result:
            result.append(ngettext('%d second', '%d seconds', seconds) % seconds)
        return prefix + sep.join(result)
    elif display == 'localized-no-seconds':
        days += weeks * 7
        if days:
            if hours or minutes:
                return prefix + npgettext('time format no seconds with day', '%d day %h:%m', '%d days %h:%m', days) \
                    .replace('%d', str(days)).replace('%h', '%02d' % hours).replace('%m', '%02d' % minutes)
            return prefix + ngettext('%d day', '%d days', days) % days
        else:
            return prefix + pgettext('hours and minutes', '%h:%m') \
                .replace('%h', '%02d' % hours).replace('%m', '%02d' % minutes)
    elif display == 'concise':
        days += weeks * 7
        if days:
            return prefix + '%dd %02d:%02d:%02d' % (days, hours, minutes, seconds)
        else:
            return prefix + '%02d:%02d:%02d' % (hours, minutes, seconds)
    elif display == 'noday':
        days += weeks * 7
        hours += days * 24
        return prefix + '%02d:%02d:%02d' % (hours, minutes, seconds)
    elif display == 'minimal':
        words = ['w', 'd', 'h', 'm', 's']
    elif display == 'short':
        words = [' wks', ' days', ' hrs', ' min', ' sec']
    else:
        words = [' weeks', ' days', ' hours', ' minutes', ' seconds']

    values = [weeks, days, hours, minutes, seconds]

    for i in range(len(values)):
        if values[i]:
            if values[i] == 1 and len(words[i]) > 1:
                result.append('%i%s' % (values[i], words[i].rstrip('s')))
            else:
                result.append('%i%s' % (values[i], words[i]))

    if not result:
        result.append('0%s' % words[-1])

    return prefix + sep.join(result)
