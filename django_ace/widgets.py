"""
Django-ace originally from https://github.com/bradleyayers/django-ace.
"""

from urllib.parse import urljoin

from django import forms
from django.conf import settings
from django.forms.utils import flatatt
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _


class AceWidget(forms.Textarea):
    def __init__(self, mode=None, theme=None, wordwrap=False, width='100%', height='300px',
                 no_ace_media=False, *args, show_exit_hint=True, **kwargs):
        self.mode = mode
        self.theme = theme
        self.wordwrap = wordwrap
        self.width = width
        self.height = height
        self.ace_media = not no_ace_media
        self.show_exit_hint = show_exit_hint
        super(AceWidget, self).__init__(*args, **kwargs)

    @property
    def media(self):
        ace_url = settings.ACE_URL.rstrip('/') + '/'
        js = [urljoin(ace_url, 'ace.js')] if self.ace_media else []
        js.append('django_ace/widget.js')
        css = {
            'screen': ['django_ace/widget.css'],
        }
        return forms.Media(js=js, css=css)

    def render(self, name, value, attrs=None, renderer=None):
        attrs = dict(attrs or {})

        ace_attrs = {
            'class': 'django-ace-widget loading',
            'style': 'width:%s; height:%s' % (self.width, self.height),
            'id': 'ace_%s' % name,
        }
        if self.mode:
            ace_attrs['data-mode'] = self.mode
        if self.show_exit_hint:
            ace_attrs['data-exit-hint'] = _('Esc, then Tab to leave the editor.')
        if self.theme:
            ace_attrs['data-theme'] = self.theme
        ace_attrs['data-default-light-theme'] = settings.ACE_DEFAULT_LIGHT_THEME
        ace_attrs['data-default-dark-theme'] = settings.ACE_DEFAULT_DARK_THEME
        if self.wordwrap:
            ace_attrs['data-wordwrap'] = 'true'

        attrs.update(style='width: 100%; min-width: 100%; max-width: 100%; resize: none')
        textarea = super(AceWidget, self).render(name, value, attrs, renderer=renderer)

        html = '<div%s><div></div></div>%s' % (flatatt(ace_attrs), textarea)

        # add toolbar
        toggle_attrs = flatatt({'aria-label': _('Fullscreen editor'), 'aria-pressed': 'false'})
        html = (
            '<div class="django-ace-editor"><div style="width: 100%%" class="django-ace-toolbar">'
            '<button type="button" class="django-ace-max_min" hidden%s></button></div>%s</div>'
        ) % (toggle_attrs, html)

        return mark_safe(html)
