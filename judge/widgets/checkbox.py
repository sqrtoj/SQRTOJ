from django import forms
from django.template.loader import get_template
from django.utils.safestring import mark_safe


class OrganizationPicker(forms.SelectMultiple):
    """Keep selected options in profile order, including on validation errors."""

    class Media:
        css = {'all': ('pages/organization-picker.css',)}
        js = ('organization-picker.js',)

    def optgroups(self, name, value, attrs=None):
        groups = super().optgroups(name, value, attrs)
        order = {pk: index for index, pk in enumerate(value)}
        return sorted(groups, key=lambda group: order.get(str(group[1][0]['value']), len(value)))

    def value_from_datadict(self, data, files, name):
        # Pages open before the update post one comma-separated sortedm2m value.
        values = super().value_from_datadict(data, files, name)
        if isinstance(values, str):
            values = [values]
        if values and len(values) == 1 and isinstance(values[0], str):
            return [pk for pk in values[0].split(',') if pk]
        return values

    def render(self, name, value, attrs=None, renderer=None):
        select = super().render(name, value, attrs, renderer)
        return mark_safe(get_template('widgets/organization-picker.html').render({'select': select}))


class CheckboxSelectMultipleWithSelectAll(forms.CheckboxSelectMultiple):
    class Media:
        js = ('staff-checklist.js',)

    def __init__(self, *args, group_label=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.group_label = group_label

    def render(self, name, value, attrs=None, renderer=None):
        # RelatedFieldWidgetWrapper adds required even though the field requires
        # one selection, not every individual checkbox.
        attrs = dict(attrs or {})
        attrs.pop('required', None)
        context = self.get_context(name, value, attrs)
        return mark_safe(get_template('widgets/select_all.html').render({
            'group_label': self.group_label,
            'field_name': name,
            'original_widget': self._render(self.template_name, context, renderer),
            'empty': not context['widget']['optgroups'],
        }))
