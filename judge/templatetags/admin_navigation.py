from django import template
from django.contrib.admin.views.main import SEARCH_VAR
from django.forms import Media
from django.utils.translation import gettext_lazy as _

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
SHORTCUTS = ('judge.Problem', 'judge.Submission', 'judge.Contest', 'auth.User')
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


@register.simple_tag
def admin_navigation(apps):
    """Group only the destinations and actions Django already authorised."""
    models = {}
    for app in apps:
        for model in app['models']:
            key = '%s.%s' % (app['app_label'], model['object_name'])
            models[key] = dict(model, label=LABELS.get(key, model['name']))

    shortcuts = [models[key] for key in SHORTCUTS if key in models and models[key].get('admin_url')]
    groups = []
    for title, keys in SECTIONS:
        items = [models.pop(key) for key in keys if key in models]
        if items:
            groups.append((title, items))
    if models:
        groups.append((_('Other sections'), list(models.values())))
    return {'groups': groups, 'shortcuts': shortcuts}


@register.filter
def admin_model_label(opts):
    return LABELS.get(opts.label, str(opts.verbose_name_plural).capitalize())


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
    return media['css'] + Media(js=[path for path in media._js if path not in slug_scripts])


@register.filter
def clear_search(cl):
    return cl.get_query_string({SEARCH_VAR: None})


@register.filter
def with_objects(results, cl):
    """Pair each rendered row with its object for accessible selection labels."""
    return zip(cl.result_list, results)
