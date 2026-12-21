from django import template
from django.contrib.admin.views.main import SEARCH_VAR
from django.forms import Media
from django.utils.html import format_html
from django.utils.http import urlencode
from django.utils.text import capfirst
from django.utils.translation import gettext, gettext_lazy as _

register = template.Library()

# Keep the section order independent of the translated names and the order of installed apps.
SECTIONS = (
    (_('Problems and judging'), (
        'judge.Problem', 'judge.Submission', 'judge.Judge', 'judge.Language', 'judge.ProblemGroup',
        'judge.ProblemType', 'judge.License',
    )),
    (_('Community'), (
        'auth.User', 'judge.Profile', 'judge.Organization', 'judge.OrganizationRequest', 'auth.Group',
        'judge.Badge', 'registration.RegistrationProfile',
    )),
    (_('Content'), (
        'judge.BlogPost', 'judge.Comment', 'judge.CommentLock', 'judge.Ticket', 'flatpages.FlatPage',
        'judge.Tag', 'judge.TagGroup', 'judge.TagProblem',
    )),
    (_('Contests'), (
        'judge.Contest', 'judge.ContestParticipation', 'judge.CombinedContestRanking', 'judge.ContestTag',
    )),
    (_('Site settings'), (
        'judge.NavigationBar', 'judge.MiscConfig', 'sites.Site', 'redirects.Redirect', 'admin.LogEntry',
        'impersonate.ImpersonationLog',
    )),
    (_('Connected accounts'), (
        'social_django.UserSocialAuth', 'social_django.Association', 'social_django.Nonce',
    )),
)
SHORTCUTS = {
    'judge.Problem': 'code',
    'judge.Submission': 'tasks',
    'judge.Contest': 'trophy',
    'auth.User': 'users',
    'judge.BlogPost': 'newspaper-o',
    'judge.Ticket': 'life-ring',
}
CREATE_LINKS = ('judge.Problem', 'judge.Contest', 'judge.BlogPost', 'auth.User')
LABELS = {
    'judge.Problem': _('Problems'),
    'auth.User': _('Users'),
    'judge.Judge': _('Judges'),
    'judge.Badge': _('Badges'),
    'judge.Ticket': _('Tickets'),
    'judge.Comment': _('Comments'),
    'judge.CommentLock': _('Comment locks'),
    'judge.Tag': _('Tags'),
    'judge.TagGroup': _('Tag groups'),
    'judge.TagProblem': _('Tagged problems'),
    'flatpages.FlatPage': _('Flat pages'),
    'registration.RegistrationProfile': _('Registration profiles'),
    'admin.LogEntry': _('Activity log'),
    'impersonate.ImpersonationLog': _('Impersonation log'),
    'social_django.UserSocialAuth': _('Social accounts'),
    'social_django.Association': _('Associations'),
    'social_django.Nonce': _('Nonces'),
}


# Django derives these names from class names when models omit verbose_name.
ITEM_NAMES = {
    'judge.Badge': _('badge'),
    'judge.CommentLock': _('comment lock'),
    'judge.Tag': _('tag'),
    'judge.TagGroup': _('tag group'),
    'judge.TagProblem': _('tagged problem'),
    'judge.Ticket': _('support ticket'),
    'impersonate.ImpersonationLog': _('impersonation log'),
    'social_django.Association': _('association'),
    'social_django.Nonce': _('nonce'),
    'social_django.UserSocialAuth': _('social account'),
}
COLUMN_LABELS = {
    'Session state': _('Session state'),
    'Session started at': _('Session started at'),
    'Session key': _('Session key'),
    'Duration': _('Duration'),
    'Impersonator': _('Impersonator'),
    'Impersonating': _('Impersonated user'),
    'Activation key expired': _('Activation key expired'),
    'Server url': _('Server URL'),
    'Assoc type': _('Association type'),
    'Timestamp': _('Timestamp'),
    'Salt': _('Salt'),
    'Provider': _('Provider'),
    'User': _('User'),
    'Uid': _('User ID'),
    'Created': _('Created'),
    'Modified': _('Modified'),
}


@register.filter
def admin_caption(text):
    """Translate literal extension headings. Never translate row data or user-defined options."""
    caption = capfirst(text)
    return COLUMN_LABELS.get(caption, caption)


@register.filter
def admin_choice(text, spec):
    # Provider names and other data can coincide with a translated status.
    if getattr(spec, 'parameter_name', None) == 'session':
        return {'Complete': _('Complete'), 'Incomplete': _('Incomplete')}.get(text, text)
    return text


@register.filter
def admin_item_name(opts):
    return ITEM_NAMES.get(opts.label, opts.verbose_name)


@register.filter
def admin_add_title(title, opts):
    if opts.label in ITEM_NAMES:
        return gettext('Add %s') % admin_item_name(opts)
    return title


@register.simple_tag
def admin_navigation(apps):
    """Group only the destinations and actions Django already authorised."""
    models = {}
    for app in apps:
        for model in app['models']:
            key = '%s.%s' % (app['app_label'], model['object_name'])
            models[key] = dict(model, label=LABELS.get(key, model['name']))
            if key in SHORTCUTS:
                models[key]['icon'] = SHORTCUTS[key]

    shortcuts = [models[key] for key in SHORTCUTS if key in models and models[key].get('admin_url')]
    create_links = [models[key] for key in CREATE_LINKS if key in models and models[key].get('add_url')]
    groups = []
    for title, keys in SECTIONS:
        items = [models.pop(key) for key in keys if key in models]
        if items:
            groups.append((title, items))
    if models:
        groups.append((_('Other sections'), list(models.values())))
    return {'groups': groups, 'shortcuts': shortcuts, 'create_links': create_links}


@register.filter
def admin_model_label(opts):
    return LABELS.get(opts.label, str(opts.verbose_name_plural).capitalize())


class StaffMedia(Media):
    def render_js(self):
        # Keep jQuery UI in dependency order and let the form and its styles load first.
        return [
            format_html('<script src="{}"{}></script>', self.absolute_path(path),
                        ' defer' if path.startswith('adminsortable2/js/') or path == 'staff-checklist.js' else '')
            for path in self._js
        ]


@register.simple_tag
def staff_media(media, opts, adminform=None, inlines=()):
    """Keep Django's slug tools for configured forms, inline forms and external apps."""
    if opts.app_label != 'judge' or (adminform and adminform.prepopulated_fields) or \
            any(inline.prepopulated_fields for inline in inlines):
        return media

    # Django 3.2 includes these on every ModelAdmin. Filter the resolved scripts
    # without mutating widget media or changing the order of other dependencies.
    slug_scripts = {
        'admin/js/urlify.js', 'admin/js/prepopulate.js',
        'admin/js/vendor/xregexp/xregexp.js', 'admin/js/vendor/xregexp/xregexp.min.js',
    }
    return StaffMedia(css=media._css, js=[path for path in media._js if path not in slug_scripts])


@register.filter
def has_datetime_shortcuts(media):
    return 'admin/js/admin/DateTimeShortcuts.js' in media._js


@register.simple_tag
def recovery_filters(request):
    """Reversion's recovery list omits the preserved_filters context of a ModelAdmin."""
    filters = request.GET.get('_changelist_filters')
    return urlencode({'_changelist_filters': filters}) if filters else ''


@register.filter
def clear_search(cl):
    return cl.get_query_string({SEARCH_VAR: None})


@register.filter
def with_objects(results, cl):
    """Pair each rendered row with its object for accessible selection labels."""
    return zip(cl.result_list, results)
