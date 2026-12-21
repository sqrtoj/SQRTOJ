from django.contrib import admin
from django.db import transaction
from django.db.models import F
from django.forms import ModelForm
from django.urls import reverse_lazy
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _, ngettext
from reversion.admin import VersionAdmin

from judge.models import Comment, Profile
from judge.widgets import AdminHeavySelect2Widget, AdminMartorWidget


class CommentForm(ModelForm):
    class Meta:
        widgets = {
            'author': AdminHeavySelect2Widget(data_view='profile_select2'),
            'parent': AdminHeavySelect2Widget(data_view='comment_select2'),
            'body': AdminMartorWidget(attrs={'data-markdownfy-url': reverse_lazy('comment_preview')}),
        }


class CommentAdmin(VersionAdmin):
    fieldsets = (
        (None, {'fields': ('author', 'page', 'parent', 'time', 'score', 'hidden')}),
        (_('Content'), {'fields': ('body',)}),
    )
    list_display = ['author', 'linked_page', 'time', 'score', 'hidden']
    search_fields = ['author__user__username', 'page', 'body']
    actions = ['hide_comment', 'unhide_comment']
    list_filter = ['hidden']
    readonly_fields = ['time', 'score']
    actions_on_top = True
    actions_on_bottom = True
    form = CommentForm

    def get_queryset(self, request):
        return Comment.objects.order_by('-time')

    @transaction.atomic
    def _set_visibility(self, queryset, hidden):
        # Capture authors before the update changes the result of a visibility filter.
        rows = queryset.filter(hidden=not hidden).order_by('pk').select_for_update().values_list('pk', 'author_id')
        authors = {author for pk, author in rows}
        if not authors:
            return 0
        count = Comment.objects.filter(pk__in=[pk for pk, author in rows]).update(hidden=hidden)
        for author in Profile.objects.filter(pk__in=authors).order_by('pk').select_for_update():
            author.calculate_contribution_points()
        return count

    @admin.action(permissions=['change'], description=_('Hide comments'))
    def hide_comment(self, request, queryset):
        count = self._set_visibility(queryset, hidden=True)
        self.message_user(request, ngettext('%d comment successfully hidden.',
                                            '%d comments successfully hidden.',
                                            count) % count)

    @admin.action(permissions=['change'], description=_('Unhide comments'))
    def unhide_comment(self, request, queryset):
        count = self._set_visibility(queryset, hidden=False)
        self.message_user(request, ngettext('%d comment successfully unhidden.',
                                            '%d comments successfully unhidden.',
                                            count) % count)

    @admin.display(description=_('associated page'), ordering='page')
    def linked_page(self, obj):
        link = obj.link
        if link is not None:
            return format_html('<a href="{0}">{1}</a>', link, obj.page)
        else:
            return format_html('{0}', obj.page)

    def save_model(self, request, obj, form, change):
        obj.revisions = F('revisions') + 1
        super().save_model(request, obj, form, change)
        if obj.hidden:
            obj.get_descendants().update(hidden=obj.hidden)
