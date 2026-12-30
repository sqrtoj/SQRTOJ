"""Navigation between an applied submission search, reports and source files."""

import re
from urllib.parse import unquote, urlencode

from django.urls import NoReverseMatch, Resolver404, resolve, reverse


LIST_VIEWS = {
    'all_submissions', 'all_user_submissions', 'all_user_submissions_old', 'chronological_submissions',
    'user_submissions', 'ranked_submissions', 'contest_ranked_submissions', 'contest_all_submissions',
    'contest_all_user_submissions', 'contest_user_submissions', 'submission_list_organization',
}
FILTERS = {'username', 'problem', 'organization', 'since', 'date', 'stats_order', 'status', 'language'}


def list_path(match, page):
    kwargs = match.kwargs.copy()
    kwargs.pop('page', None)
    if page > 1:
        kwargs['page'] = page
    return reverse(match.url_name, kwargs=kwargs)


def list_filters(query):
    return [(key, value) for key, values in query.lists() if key in FILTERS for value in values]


def return_id(query):
    values = query.getlist('at')
    if len(values) == 1 and re.fullmatch('[1-9][0-9]{0,15}', values[0]):
        return int(values[0])


def return_url(path, filters, row, paused):
    fields = [*filters, ('at', row)]
    if paused:
        fields.append(('paused', '1'))
    return '%s?%s#submission-%s' % (path, urlencode(fields), row)


def list_origin(query):
    """Rebuild a known list route. Never echo a return URL or forward action parameters."""
    paths = query.getlist('list')
    if len(paths) != 1:
        return
    path = unquote(paths[0])
    if not re.fullmatch(r'/(?:[\w.@+-]+/)*[0-9]*', path) or any(part in ('.', '..') for part in path.split('/')):
        return
    try:
        match = resolve(path)
        page = match.kwargs.get('page', 1)
        if match.url_name in LIST_VIEWS and 1 <= page <= 10 ** 9:
            return list_path(match, page)
    except (Resolver404, NoReverseMatch, ValueError):
        return


def submission_navigation(query, submission_id):
    path = list_origin(query)
    if not path:
        return {'submission_query': '', 'submission_fields': (), 'submission_return': None}
    row = return_id(query) or submission_id
    filters = list_filters(query)
    fields = [('list', path), *filters, ('at', row)]
    paused = query.getlist('paused') == ['1']
    if paused:
        fields.append(('paused', '1'))
    return {
        'submission_return': return_url(path, filters, row, paused),
        'submission_query': '?' + urlencode(fields, safe='/'),
        'submission_fields': fields,
        'return_id': row,
    }
