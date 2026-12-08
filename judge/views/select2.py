from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.db.models import F, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.encoding import smart_str
from django.views.generic.list import BaseListView

from judge.jinja2.gravatar import gravatar
from judge.models import Comment, Contest, Organization, Problem, Profile, Tag, TagGroup


def _get_user_queryset(term):
    qs = Profile.objects
    if term.endswith(' '):
        qs = qs.filter(user__username=term.strip())
    else:
        qs = qs.filter(user__username__icontains=term)
    return qs


class Select2View(BaseListView):
    paginate_by = 20

    def get(self, request, *args, **kwargs):
        self.request = request
        self.term = kwargs.get('term', request.GET.get('term', ''))
        self.object_list = self.get_queryset()
        context = self.get_context_data()

        return JsonResponse({
            'results': [
                {
                    'text': smart_str(self.get_name(obj)),
                    'id': obj.pk,
                } for obj in context['object_list']],
            'more': context['page_obj'].has_next(),
        })

    def get_name(self, obj):
        return str(obj)


class UserSelect2View(Select2View):
    def get(self, request, *args, **kwargs):
        if 'multiple_terms[]' not in request.GET:
            return super().get(request, *args, **kwargs)

        terms = request.GET.getlist('multiple_terms[]')
        qs = Profile.objects.filter(user__username__in=terms).annotate(username=F('user__username')).only('id')

        return JsonResponse({
            'results': [
                {
                    'text': smart_str(self.get_name(obj)),
                    'id': obj.pk,
                } for obj in qs],
        })

    def get_queryset(self):
        return _get_user_queryset(self.term).annotate(username=F('user__username')).only('id')

    def get_name(self, obj):
        return obj.username


class OrganizationUserSelect2View(LoginRequiredMixin, Select2View):
    def get(self, request, *args, **kwargs):
        if 'multiple_terms[]' not in request.GET:
            return super().get(request, *args, **kwargs)

        terms = request.GET.getlist('multiple_terms[]')
        qs = self.organization.members \
            .filter(user__username__in=terms) \
            .annotate(username=F('user__username'), name=F('user__first_name')) \
            .only('id')

        return JsonResponse({
            'results': [
                {
                    'text': smart_str(self.get_name(obj)),
                    'id': obj.pk,
                } for obj in qs],
        })

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if 'pk' not in kwargs:
            raise ImproperlyConfigured('Must pass a pk')
        self.org_pk = kwargs['pk']
        self.organization = get_object_or_404(Organization, pk=self.org_pk)
        if not (
            request.user.has_perm('judge.edit_all_organization') or
            self.organization.is_admin(request.profile) or
            request.profile in self.organization
        ):
            raise PermissionDenied()
        return super(OrganizationUserSelect2View, self).dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return self.organization.members.filter(
            Q(user__username__icontains=self.term.strip()) | Q(user__first_name__icontains=self.term.strip()),
        ).annotate(
            username=F('user__username'),
            name=F('user__first_name'),
        ).only('id')

    def get_name(self, obj):
        return obj.username + (f' | {obj.name}' if obj.name else '')


class TagGroupSelect2View(Select2View):
    def get_queryset(self):
        return TagGroup.objects.filter(Q(code__icontains=self.term) | Q(name__icontains=self.term))


class TagSelect2View(Select2View):
    def get_queryset(self):
        return Tag.objects.filter(
            Q(code__icontains=self.term) | Q(name__icontains=self.term) |
            Q(group__code__icontains=self.term) | Q(group__name__icontains=self.term),
        )


class OrganizationSelect2View(Select2View):
    def get_queryset(self):
        qs = Organization.objects.filter(name__icontains=self.term)
        if not self.request.user.has_perm('judge.edit_all_organization'):
            org_filter = Q(is_unlisted=False)
            if self.request.user.is_authenticated and getattr(self.request, 'profile', None):
                org_filter |= Q(id__in=self.request.profile.organizations.values_list('id', flat=True))
            qs = qs.filter(org_filter)
        return qs


class ProblemSelect2View(Select2View):
    def get_queryset(self):
        return Problem.get_visible_problems(self.request.user) \
                      .filter(Q(code__icontains=self.term) | Q(name__icontains=self.term))


class ContestSelect2View(Select2View):
    def get_queryset(self):
        return Contest.get_visible_contests(self.request.user) \
                      .filter(Q(key__icontains=self.term) | Q(name__icontains=self.term))


class CommentSelect2View(LoginRequiredMixin, Select2View):
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not (request.user.is_staff or request.user.has_perm('judge.change_comment')):
            raise PermissionDenied()
        return super(CommentSelect2View, self).dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return Comment.objects.filter(page__icontains=self.term)


class UserSearchSelect2View(BaseListView):
    paginate_by = 20

    def get_queryset(self):
        return _get_user_queryset(self.term).filter(is_unlisted=False)

    def get(self, request, *args, **kwargs):
        self.request = request
        self.kwargs = kwargs
        self.term = kwargs.get('term', request.GET.get('term', ''))
        self.gravatar_size = request.GET.get('gravatar_size', 128)
        self.gravatar_default = request.GET.get('gravatar_default', None)

        self.object_list = self.get_queryset().values_list('pk', 'user__username', 'user__email', 'display_rank',
                                                           'username_display_override')

        context = self.get_context_data()

        return JsonResponse({
            'results': [
                {
                    'text': username_override or username,
                    'id': username,
                    'gravatar_url': gravatar(email, self.gravatar_size, self.gravatar_default),
                    'display_rank': display_rank,
                } for pk, username, email, display_rank, username_override in context['object_list']],
            'more': context['page_obj'].has_next(),
        })

    def get_name(self, obj):
        return str(obj)


class ContestUserSearchSelect2View(UserSearchSelect2View):
    def get_queryset(self):
        contest = get_object_or_404(Contest, key=self.kwargs['contest'])
        if not contest.is_accessible_by(self.request.user) or not contest.can_see_full_scoreboard(self.request.user):
            raise Http404()

        return Profile.objects.filter(contest_history__contest=contest,
                                      user__username__icontains=self.term).distinct()


class TicketUserSelect2View(LoginRequiredMixin, UserSearchSelect2View):
    def get_queryset(self):
        return Profile.objects.filter(
            tickets__isnull=False,
            is_unlisted=False,
            user__username__icontains=self.term,
        ).distinct()


class AssigneeSelect2View(LoginRequiredMixin, UserSearchSelect2View):
    def get_queryset(self):
        return Profile.objects.filter(
            assigned_tickets__isnull=False,
            is_unlisted=False,
            user__username__icontains=self.term,
        ).distinct()
