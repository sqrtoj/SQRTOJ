import functools
from functools import partial

from django.conf import settings
from django.contrib.auth.context_processors import PermWrapper
from django.contrib.sites.shortcuts import get_current_site
from django.db.models.signals import post_delete, post_save
from django.utils.functional import SimpleLazyObject, new_method_proxy

from judge import event_poster as event
from judge.utils.caniuse import CanIUse, SUPPORT
from judge.utils.organization import organization_access
from .models import NavigationBar, Profile


class FixedSimpleLazyObject(SimpleLazyObject):
    if not hasattr(SimpleLazyObject, '__iter__'):
        __iter__ = new_method_proxy(iter)


def get_resource(request):
    use_https = settings.DMOJ_SSL
    if use_https == 1:
        scheme = 'https' if request.is_secure() else 'http'
    elif use_https > 1:
        scheme = 'https'
    else:
        scheme = 'http'
    return {
        'INLINE_JQUERY': settings.INLINE_JQUERY,
        'INLINE_FONTAWESOME': settings.INLINE_FONTAWESOME,
        'JQUERY_JS': settings.JQUERY_JS,
        'FONTAWESOME_CSS': settings.FONTAWESOME_CSS,
        'DMOJ_SCHEME': scheme,
        'DMOJ_CANONICAL': settings.DMOJ_CANONICAL,
        'DMOJ_SELECT2_THEME': settings.DMOJ_SELECT2_THEME,
    }


def get_profile(request):
    if request.user.is_authenticated:
        return Profile.objects.get_or_create(user=request.user)[0]
    return None


def comet_location(request):
    if request.is_secure():
        websocket = getattr(settings, 'EVENT_DAEMON_GET_SSL', settings.EVENT_DAEMON_GET)
        poll = getattr(settings, 'EVENT_DAEMON_POLL_SSL', settings.EVENT_DAEMON_POLL)
    else:
        websocket = settings.EVENT_DAEMON_GET
        poll = settings.EVENT_DAEMON_POLL
    return {'EVENT_DAEMON_LOCATION': websocket,
            'EVENT_DAEMON_POLL_LOCATION': poll,
            # Row and pagination fragments do not open a new event stream.
            'EVENT_LAST_MSG': SimpleLazyObject(event.last)}


@functools.lru_cache(maxsize=512)
def __nav_tab(path):
    result = list(NavigationBar.objects.extra(where=['%s REGEXP BINARY regex'], params=[path])[:1])
    return list(result[0].get_ancestors(include_self=True).values_list('key', flat=True)) if result else []


@functools.lru_cache(maxsize=1)
def _get_cached_nav_bar():
    return list(NavigationBar.objects.all())


def clear_nav_bar_cache(**kwargs):
    _get_cached_nav_bar.cache_clear()
    __nav_tab.cache_clear()


post_save.connect(clear_nav_bar_cache, sender=NavigationBar)
post_delete.connect(clear_nav_bar_cache, sender=NavigationBar)


def general_info(request):
    path = request.get_full_path()
    return {
        'nav_tab': FixedSimpleLazyObject(partial(__nav_tab, request.path)),
        'nav_bar': FixedSimpleLazyObject(_get_cached_nav_bar),
        'organization_access': partial(organization_access, request.user),
        'LOGIN_RETURN_PATH': '' if path.startswith('/accounts/') else path,
        'perms': PermWrapper(request.user),
        'HAS_WEBAUTHN': bool(settings.WEBAUTHN_RP_ID),
    }


def site(request):
    return {'site': get_current_site(request)}


def _get_request_profile(request):
    profile = getattr(request, 'profile', None)
    if profile is not None:
        return profile
    user = getattr(request, 'user', None)
    return getattr(user, 'profile', None) if user is not None else None


def misc_config(request):
    return {'misc_config': getattr(request, 'misc_config', None)}


def site_name(request):
    return {'SITE_NAME': settings.SITE_NAME,
            'SITE_LONG_NAME': settings.SITE_LONG_NAME,
            'SITE_ADMIN_EMAIL': settings.SITE_ADMIN_EMAIL}


def site_theme(request):
    # Middleware populating `profile` may not have loaded at this point if we're called from an error context.
    # `site_palette` selects the color palette (warm/summer); `site_theme` selects light/dark/auto within it.
    profile = _get_request_profile(request)
    palette = getattr(profile, 'site_palette', None)
    if palette not in settings.DMOJ_THEME_PALETTE_CSS:
        palette = settings.DMOJ_DEFAULT_SITE_PALETTE
    theme_css = settings.DMOJ_THEME_PALETTE_CSS.get(palette, settings.DMOJ_THEME_CSS)
    mode = getattr(profile, 'site_theme', 'auto')
    if mode not in ('light', 'dark'):
        mode = 'auto'
    return {
        'DARK_STYLE_CSS': theme_css['dark'],
        'LIGHT_STYLE_CSS': theme_css['light'],
        'PREFERRED_STYLE_CSS': theme_css.get(mode),
        'SITE_THEME': mode,
        'SITE_PALETTE': palette,
    }


@functools.lru_cache(maxsize=256)
def get_caniuse(user_agent):
    return CanIUse(user_agent)


def math_setting(request):
    caniuse = get_caniuse(request.META.get('HTTP_USER_AGENT', ''))

    # Middleware populating `profile` may not have loaded at this point if we're called from an error context.
    profile = _get_request_profile(request)
    if profile is not None:
        engine = profile.math_engine
    else:
        engine = settings.MATHOID_DEFAULT_TYPE
    if engine == 'auto':
        engine = 'mml' if bool(settings.MATHOID_URL) and caniuse.mathml == SUPPORT else 'jax'
    return {'MATH_ENGINE': engine, 'REQUIRE_JAX': engine == 'jax', 'caniuse': caniuse}
