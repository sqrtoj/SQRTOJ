from django import forms
from django.contrib.admin import widgets
from django.template.loader import get_template

from .settings import (
    MARTOR_ENABLE_CONFIGS,
    MARTOR_MARKDOWNIFY_URL,
    MARTOR_SEARCH_USERS_URL,
    MARTOR_UPLOAD_URL,
)


class MartorWidget(forms.Textarea):
    """Markdown editor widget powered by Ace."""

    UPLOADS_ENABLED = False
    shared_tools = False

    @property
    def mentions_enabled(self):
        return MARTOR_ENABLE_CONFIGS.get('mention') == 'true'

    def __init__(self, attrs=None, *, defer_editor=False):
        super().__init__(attrs)
        self.defer_editor = defer_editor

    def render(self, name, value, attrs=None, renderer=None, **kwargs):
        passed_attrs = attrs.copy() if attrs else {}

        default_attrs = {
            'data-enable-configs': MARTOR_ENABLE_CONFIGS,
            'data-upload-url': MARTOR_UPLOAD_URL,
            'data-markdownfy-url': MARTOR_MARKDOWNIFY_URL,
            'data-markdownify-url': MARTOR_MARKDOWNIFY_URL,
            'data-search-users-url': MARTOR_SEARCH_USERS_URL,
        }

        merged_classes = []
        for source in (self.attrs, passed_attrs):
            for cls in source.get('class', '').split():
                if cls not in merged_classes:
                    merged_classes.append(cls)
        if 'martor' not in merged_classes:
            merged_classes.append('martor')

        attributes_to_pass = {**default_attrs, **self.attrs, **passed_attrs}
        attributes_to_pass['class'] = ' '.join(merged_classes)
        widget_html = super().render(name, value, attributes_to_pass, renderer=renderer, **kwargs)

        template = get_template('martor/editor.html')

        return template.render({
            'martor': widget_html,
            'defer_editor': self.defer_editor,
            'field_name': name,
            'mentions_enabled': self.mentions_enabled,
            'shared_tools': self.shared_tools,
            'uploads_enabled': self.UPLOADS_ENABLED,
        })

    class Media:
        css = {
            'all': (
                'plugins/css/ace.min.css',
                'libs/fontawesome/font-awesome.css',
                'martor-description.css',
                'plugins/css/resizable.min.css',
            ),
        }
        js = (
            'plugins/js/ace.js',
            'plugins/js/mode-markdown.js',
            'plugins/js/ext-language_tools.js',
            'plugins/js/theme-github.js',
            'plugins/js/theme-twilight.js',
            'plugins/js/highlight.min.js',
            'plugins/js/resizable.min.js',
            'martor/js/martor.js',
        )


class AdminMartorWidget(MartorWidget, widgets.AdminTextareaWidget):
    """Admin textarea variant for Martor."""

    pass
