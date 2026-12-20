import traceback
from types import SimpleNamespace

from django.conf import settings
from django.db import DatabaseError
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.utils.translation import get_language, gettext as _
from django.views.decorators.cache import never_cache

from judge.template_context import site_theme


@never_cache
def error_response(request, code, title, description):
    # Error pages must also work before authentication middleware or during a database outage.
    viewer = SimpleNamespace(is_authenticated=False)
    diagnostics = None
    try:
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated:
            viewer = SimpleNamespace(is_authenticated=True, pk=user.pk)
            if code == 500 and user.is_superuser and not getattr(user, 'is_impersonate', False):
                diagnostics = traceback.format_exc()
        theme = site_theme(SimpleNamespace(profile=getattr(request, 'profile', None)))
    except DatabaseError:
        theme = site_theme(SimpleNamespace())

    # Do not run normal context processors here. They query the site, events and navigation.
    html = render_to_string('error.html', {
        **theme,
        'LANGUAGE_CODE': get_language() or settings.LANGUAGE_CODE,
        'SITE_NAME': settings.SITE_NAME,
        'request': SimpleNamespace(user=viewer),
        'code': code,
        'title': title,
        'description': description,
        'diagnostics': diagnostics,
        'show_login': code == 403 and not viewer.is_authenticated,
    })
    response = HttpResponse(html, status=code)
    response['Referrer-Policy'] = 'no-referrer'
    return response


def error400(request, exception=None):
    return error_response(request, 400, _('Invalid request'),
                          _('Check the link or go back and review the form before trying again.'))


def error404(request, exception=None):
    return error_response(request, 404, _('Page not found'),
                          _('This page may have moved or may no longer be available.'))


def error403(request, exception=None):
    return error_response(request, 403, _('Access denied'), _('You do not have permission to view this page.'))


def error500(request):
    return error_response(request, 500, _('Server error'),
                          _('We could not complete your request. Please try again later.'))
