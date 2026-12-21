from django.contrib.admin import ModelAdmin, SimpleListFilter, display
from django.contrib.admin.options import StackedInline
from django.forms import ModelForm, Textarea
from django.urls import reverse_lazy
from django.utils import formats, timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from judge.models import TicketMessage
from judge.widgets import AdminHeavySelect2MultipleWidget, AdminHeavySelect2Widget, MartorWidget


class TicketStatusFilter(SimpleListFilter):
    title = _('Status')
    parameter_name = 'status'

    def lookups(self, request, model_admin):
        return (('open', _('Open')), ('closed', _('Closed')))

    def queryset(self, request, queryset):
        if self.value() in ('open', 'closed'):
            return queryset.filter(is_open=self.value() == 'open')


class TicketAssignmentFilter(SimpleListFilter):
    title = _('Assignment')
    parameter_name = 'assignment'

    def lookups(self, request, model_admin):
        return (('mine', _('Assigned to me')), ('unassigned', _('Unassigned')))

    def queryset(self, request, queryset):
        if self.value() == 'mine':
            return queryset.filter(assignees=request.profile)
        if self.value() == 'unassigned':
            return queryset.filter(assignees__isnull=True)


class MessageWidget(MartorWidget):
    # The ticket form supplies the editor assets and a single inert toolbar for all its messages.
    shared_tools = True

    class Media:
        extend = False


class TicketMessageForm(ModelForm):
    required_css_class = 'required'

    class Meta:
        labels = {'user': _('Author')}
        widgets = {
            'user': AdminHeavySelect2Widget(data_view='profile_select2', attrs={'style': 'width: 100%'}),
            'body': MessageWidget(attrs={'data-markdownfy-url': reverse_lazy('ticket_preview'), 'rows': 4},
                                  defer_editor=True),
        }

    def __init__(self, *args, operator, **kwargs):
        super().__init__(*args, **kwargs)
        self.author = self.instance.user if self.instance.pk else operator
        if not self.instance.pk:
            # Match the submitted default, too. An untouched extra form must stay empty.
            self.initial['user'] = operator.pk
        if not self.is_bound or str(self['user'].value()) == str(self.author.pk):
            # Reuse the joined profile instead of fetching the selected label per row.
            self.fields['user'].widget.choices = [(self.author.pk, str(self.author))]


class TicketMessageInline(StackedInline):
    model = TicketMessage
    verbose_name = _('message')
    verbose_name_plural = _('Messages')
    form = TicketMessageForm
    fields = ('user', 'body')
    template = 'admin/judge/ticket/messages.html'
    ordering = ('time', 'pk')
    extra = 1

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('user__user')

    def get_formset(self, request, obj=None, **kwargs):
        base_formset = super().get_formset(request, obj, **kwargs)

        class MessageFormSet(base_formset):
            def get_form_kwargs(self, index):
                return {**super().get_form_kwargs(index), 'operator': request.profile}

            def add_fields(self, form, index):
                super().add_fields(form, index)
                # A second operator may have removed the message while this form was open.
                identity = form.fields['id']
                identity.queryset = self.get_queryset()
                identity.error_messages['invalid_choice'] = _(
                    'This message is no longer available. Copy your changes before reloading.',
                )

        return MessageFormSet


class TicketForm(ModelForm):
    class Meta:
        widgets = {
            'user': AdminHeavySelect2Widget(data_view='profile_select2', attrs={'style': 'width: 100%'}),
            'assignees': AdminHeavySelect2MultipleWidget(data_view='profile_select2', attrs={'style': 'width: 100%'}),
            'notes': Textarea(attrs={'rows': 4}),
        }


class TicketAdmin(ModelAdmin):
    fieldsets = (
        (_('Ticket details'), {'fields': ('title', 'time', 'user', 'assignees', 'content_type', 'object_id')}),
        (_('Staff notes'), {'fields': ('notes',)}),
    )
    readonly_fields = ('time',)
    list_display = ('subject', 'user', 'created', 'related_record')
    list_select_related = ('user__user',)
    list_filter = (TicketStatusFilter, TicketAssignmentFilter)
    search_fields = ('title', 'user__user__username')
    ordering = ('-is_open', '-time', '-pk')
    inlines = [TicketMessageInline]
    form = TicketForm

    class Media:
        css = {'all': ('pages/staff-ticket.css',)}

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('linked_item')

    def get_search_results(self, request, queryset, search_term):
        term = search_term.strip()
        digits = term.removeprefix('#')
        if digits.isascii() and digits.isdecimal():
            # Exact references must not match mentions of the number in unrelated titles.
            number = int(digits) if len(digits) <= 10 else 0
            by_id = queryset.filter(pk=number) if 0 < number <= 2147483647 else queryset.none()
            if term.startswith('#'):
                return by_id, False
            matches, distinct = super().get_search_results(request, queryset, term)
            return matches | by_id, distinct
        return super().get_search_results(request, queryset, term)

    @display(description=_('Title'), ordering='title')
    def subject(self, obj):
        return format_html(
            '<span class="ticket-subject"><small>#{0} · <span class="{1}">{2}</span></small>{3}</span>',
            obj.pk, 'open' if obj.is_open else 'closed', _('Open') if obj.is_open else _('Closed'), obj.title,
        )

    @display(description=_('Created'), ordering='time')
    def created(self, obj):
        local = timezone.localtime(obj.time)
        return format_html('<time datetime="{}">{}</time>', local.isoformat(),
                           formats.date_format(local, 'SHORT_DATETIME_FORMAT'))

    @display(description=_('Linked item'))
    def related_record(self, obj):
        return obj.linked_item

    def render_change_form(self, request, context, **kwargs):
        if any(group.has_change_permission or group.has_add_permission for group in context['inline_admin_formsets']):
            context['ticket_editor'] = MartorWidget(defer_editor=True)
        return super().render_change_form(request, context, **kwargs)
