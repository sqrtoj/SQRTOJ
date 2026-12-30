from django.contrib import admin
from django.utils.translation import gettext_lazy as _


class ProblemGroupAdmin(admin.ModelAdmin):
    fields = ('name', 'full_name')
    list_display = ('title', 'identifier')
    search_fields = ('name', 'full_name')

    @admin.display(description=_('Name'), ordering='full_name')
    def title(self, obj):
        return obj.full_name

    @admin.display(description=_('ID'), ordering='name')
    def identifier(self, obj):
        return obj.name


class ProblemTypeAdmin(ProblemGroupAdmin):
    pass
