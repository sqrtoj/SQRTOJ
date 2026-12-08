import json

from django.contrib.auth.models import User
from django.http import HttpRequest, HttpResponse
from django.utils.translation import gettext_lazy as _

from .utils import LazyEncoder


def _json_response(payload: dict, status: int = 200) -> HttpResponse:
    return HttpResponse(
        json.dumps(payload, cls=LazyEncoder),
        content_type='application/json',
        status=status,
    )


def markdown_search_user(request: HttpRequest) -> HttpResponse:
    """Return active usernames matching query for @mention."""
    if not request.user.is_authenticated:
        return _json_response({
            'status': 403,
            'error': _('Authentication required.'),
        }, status=403)

    query = (request.GET.get('username') or '').strip()

    if len(query) < 2 or ' ' in query:
        return _json_response({
            'status': 204,
            'error': _('Validation Failed for field `username`'),
        })

    matching_usernames = list(
        User.objects
        .filter(username__icontains=query, is_active=True)
        .order_by('username')
        .values_list('username', flat=True)[:20],
    )

    if not matching_usernames:
        return _json_response({
            'status': 204,
            'error': _('No users registered as `%(username)s` or user is inactive.') % {'username': query},
        })

    return _json_response({
        'status': 200,
        'data': [{'username': username} for username in matching_usernames],
    })
