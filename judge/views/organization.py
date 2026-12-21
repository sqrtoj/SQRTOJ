from functools import cached_property

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.db import transaction
from django.db.models import Exists, FilteredRelation, OuterRef, Q
from django.db.models.expressions import F, Value
from django.db.models.functions import Coalesce
from django.forms import Form, modelformset_factory
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext as _, gettext_lazy, ngettext
from django.views.generic import CreateView, DetailView, FormView, ListView, View
from django.views.generic.detail import SingleObjectMixin, SingleObjectTemplateResponseMixin
from reversion import revisions

from judge.forms import OrganizationForm
from judge.models import BlogPost, Contest, Language, Organization, OrganizationRequest, \
    Problem, Profile, Submission
from judge.models.profile import OrganizationMonthlyUsage
from judge.tasks import on_new_problem
from judge.utils.infinite_paginator import InfinitePaginationMixin
from judge.utils.organization import organization_access
from judge.utils.views import DraftUpdateView, QueryStringSortMixin, TitleMixin, generic_message
from judge.views.blog import BlogPostCreate, PostListBase
from judge.views.contests import ContestList, CreateContest
from judge.views.problem import ProblemCreate, ProblemList
from judge.views.rankings import ProfileRankingMixin, find_in_ranking
from judge.views.submission import SubmissionsListBase

__all__ = ['OrganizationList', 'OrganizationHome', 'OrganizationUsers', 'OrganizationMemberLookup',
           'OrganizationMembershipChange',
           'JoinOrganization', 'LeaveOrganization', 'EditOrganization', 'RequestJoinOrganization',
           'OrganizationRequestDetail', 'OrganizationRequestView', 'OrganizationRequestLog',
           'KickUserWidgetView']


def get_organization_admin_group():
    group, _ = Group.objects.get_or_create(name=settings.GROUP_PERMISSION_FOR_ORG_ADMIN)
    permission = Permission.objects.get(
        codename='organization_admin',
        content_type=ContentType.objects.get_for_model(Organization),
    )
    group.permissions.add(permission)
    return group


class OrganizationScopeMixin:
    def dispatch(self, request, *args, **kwargs):
        if hasattr(request, 'organization') and request.organization.slug != kwargs['slug']:
            return generic_message(request, _('Cannot view other organizations'),
                                   _('You cannot view other organizations'), status=403)
        return super().dispatch(request, *args, **kwargs)


class OrganizationMixin(OrganizationScopeMixin):
    model = Organization

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['organization'] = self.organization
        context['org_access'] = self.org_access
        context['logo_override_image'] = self.organization.logo_override_image
        context['meta_description'] = self.organization.about[:settings.DESCRIPTION_MAX_LENGTH]
        return context

    @cached_property
    def org_access(self):
        return organization_access(self.request.user, self.organization)

    @cached_property
    def organization(self):
        return get_object_or_404(Organization, slug=self.kwargs['slug'])

    def dispatch(self, request, *args, **kwargs):
        if 'slug' not in kwargs:
            raise ImproperlyConfigured('Must pass a slug')

        try:
            self.object = self.organization

            return super(OrganizationMixin, self).dispatch(request, *args, **kwargs)
        except Http404:
            slug = kwargs.get('slug', None)
            if slug:
                return generic_message(request, _('No such organization'),
                                       _('Could not find an organization with the key "%s".') % slug, status=404)
            else:
                return generic_message(request, _('No such organization'),
                                       _('Could not find such organization.'), status=404)

    def can_edit_organization(self, org=None):
        if org is None:
            org = self.organization
        if not self.request.user.is_authenticated:
            return False
        return org.is_admin(self.request.profile) or self.request.user.has_perm('judge.edit_all_organization')

    def is_in_organization_subdomain(self):
        return hasattr(self.request, 'organization')


# Use this mixin to mark a view is public for all users, including non-members
class PublicOrganizationMixin(OrganizationMixin):
    pass


# Use this mixin to mark a view is private for members only
class PrivateOrganizationMixin(OrganizationMixin):
    section = None

    def can_access_this_view(self):
        return self.org_access[self.section]

    def generate_error_message(self, request):
        return generic_message(request,
                               _("Cannot view organization's private data"),
                               _('You must join the organization to view its private data.'), status=403)

    def dispatch(self, request, *args, **kwargs):
        if not self.can_access_this_view():
            return self.generate_error_message(request)

        return super(PrivateOrganizationMixin, self).dispatch(request, *args, **kwargs)


# Use this mixin to ensure that the user is an admin of the organization
class AdminOrganizationMixin(PrivateOrganizationMixin):
    def can_access_this_view(self):
        return self.can_edit_organization()

    def generate_error_message(self, request):
        return generic_message(request, _("Can't edit organization"),
                               _('You are not allowed to edit this organization.'), status=403)


class BaseOrganizationListView(PublicOrganizationMixin, ListView):
    model = None
    context_object_name = None

    def get_object(self, queryset=None):
        if queryset is None:
            return self.organization
        return super(BaseOrganizationListView, self).get_object(queryset)


class OrganizationList(QueryStringSortMixin, TitleMixin, ListView):
    model = Organization
    context_object_name = 'organizations'
    template_name = 'organization/list.html'
    title = gettext_lazy('Organizations')
    all_sorts = ('name', 'performance_points', 'member_count')
    default_desc = ('performance_points', 'member_count')
    default_sort = '-performance_points'

    @cached_property
    def search(self):
        return self.request.GET.get('search', '').strip()

    def matching_organizations(self, organizations):
        if hasattr(self.request, 'organization'):
            organizations = organizations.filter(pk=self.request.organization.pk)
        if self.search:
            organizations = organizations.filter(
                Q(name__icontains=self.search) | Q(short_name__icontains=self.search) | Q(slug__icontains=self.search),
            )
        return (organizations.order_by(self.order, 'id')
                .only('name', 'slug', 'short_name', 'is_open', 'performance_points', 'member_count'))

    @cached_property
    def memberships(self):
        if not self.request.user.is_authenticated:
            return []
        return list(self.matching_organizations(self.request.profile.organizations.all()))

    def get_queryset(self):
        organizations = self.matching_organizations(Organization.objects.filter(is_unlisted=False))
        if not self.request.user.is_authenticated:
            return organizations
        pending = OrganizationRequest.objects.filter(
            organization_id=OuterRef('pk'), user=self.request.profile, state='P',
        )
        return (organizations.exclude(pk__in=[org.pk for org in self.memberships])
                .annotate(has_pending_request=Exists(pending)))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(self.get_sort_context())
        context['my_organizations'] = self.memberships
        context['search'] = self.search
        context['order'] = self.order if self.order != self.default_sort else ''
        return context


def listed_members(organization):
    return organization.members.filter(is_unlisted=False)


class OrganizationUsers(ProfileRankingMixin, BaseOrganizationListView):
    template_name = 'organization/users.html'
    all_sorts = frozenset(('points', 'problem_count', 'rating', 'performance_points'))
    default_desc = all_sorts
    default_sort = '-performance_points'

    def get_queryset(self):
        return (listed_members(self.organization).order_by(self.order, 'id').select_related('user', 'display_badge')
                .only('display_rank', 'rating', 'username_display_override', 'user__username', 'user__first_name',
                      'display_badge__mini', 'display_badge__name', *self.all_sorts))

    def get_search_links(self):
        if not self.org_access['member'] and not self.can_edit_organization():
            return None, None
        args = [self.organization.slug]
        return reverse('organization_member_find', args=args), reverse('organization_member_suggestions', args=args)

    def show_my_rank(self):
        return self.org_access['member'] and super().show_my_rank()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = _('Members') if self.is_in_organization_subdomain() else self.organization.name
        context['partial'] = True
        context['is_admin'] = self.can_edit_organization()
        if context['is_admin']:
            context['admin_ids'] = {admin.pk for admin in self.organization.admins_list}
            context['kick_url'] = reverse('organization_user_kick', args=[self.organization.slug])
        return context


class OrganizationMemberLookup(PublicOrganizationMixin, View):
    suggestions = False

    def get(self, request, *args, **kwargs):
        if not self.organization.can_search_members(request.user):
            raise PermissionDenied()
        profiles = listed_members(self.organization)
        if not self.suggestions:
            return find_in_ranking(request, self.organization.get_users_url(), OrganizationUsers(), profiles,
                                   roster=True)

        term = request.GET.get('term', '').strip()
        if not term:
            return JsonResponse({'results': []})
        members = (profiles.filter(user__username__icontains=term).order_by('user__username')
                   .values_list('user__username', 'username_display_override')[:20])
        return JsonResponse({'results': [
            {'id': username, 'text': alias or username} for username, alias in members
        ]})


class OrganizationMembershipChange(LoginRequiredMixin, PublicOrganizationMixin, SingleObjectMixin, View):
    def post(self, request, *args, **kwargs):
        org = self.get_object()
        response = self.handle(request, org, request.profile)
        if response is not None:
            return response
        return HttpResponseRedirect(org.get_absolute_url())

    def handle(self, request, org, profile):
        raise NotImplementedError()


class JoinOrganization(OrganizationMembershipChange):
    def handle(self, request, org, profile):
        if profile.organizations.filter(id=org.id).exists():
            return generic_message(request, _('Joining organization'), _('You are already in the organization.'))

        if not org.is_open:
            return generic_message(request, _('Joining organization'), _('This organization is not open.'))

        max_orgs = settings.DMOJ_USER_MAX_ORGANIZATION_COUNT
        if profile.organizations.filter(is_open=True).count() >= max_orgs:
            return generic_message(
                request, _('Joining organization'),
                ngettext('You may not be part of more than {count} public organization.',
                         'You may not be part of more than {count} public organizations.',
                         max_orgs).format(count=max_orgs),
            )

        profile.organizations.add(org)
        profile.save()


class LeaveOrganization(OrganizationMembershipChange):
    def handle(self, request, org, profile):
        if not profile.organizations.filter(id=org.id).exists():
            return generic_message(request, _('Leaving organization'), _('You are not in "%s".') % org.short_name)
        if org.is_admin(profile):
            return generic_message(request, _('Leaving organization'), _('You cannot leave an organization you own.'))
        profile.organizations.remove(org)


class OrganizationRequestForm(Form):
    reason = forms.CharField(widget=forms.Textarea)


class RequestJoinOrganization(LoginRequiredMixin, OrganizationScopeMixin, SingleObjectMixin, FormView):
    model = Organization
    template_name = 'organization/requests/request.html'
    form_class = OrganizationRequestForm

    def check_membership(self):
        if self.object.is_open:
            raise Http404()
        if self.request.profile in self.object:
            return generic_message(self.request, _("Can't request to join %s") % self.object.name,
                                   _('You are already in %s.') % self.object.name)
        pending = self.object.requests.filter(user=self.request.profile, state='P').first()
        if pending:
            return self.show_request(pending)

    def show_request(self, entry):
        return HttpResponseRedirect(reverse('request_organization_detail', args=[self.object.slug, entry.pk]))

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        return self.check_membership() or super().get(request, *args, **kwargs)

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        # Two submits from different tabs must lead to the same pending application.
        self.object = self.get_object(self.get_queryset().select_for_update())
        return self.check_membership() or super().post(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super(RequestJoinOrganization, self).get_context_data(**kwargs)
        context['title'] = _('Request to join %s') % self.object.name
        return context

    def form_valid(self, form):
        entry = self.object.requests.create(user=self.request.profile, reason=form.cleaned_data['reason'], state='P')
        return self.show_request(entry)


class OrganizationRequestDetail(LoginRequiredMixin, OrganizationScopeMixin, TitleMixin, DetailView):
    model = OrganizationRequest
    template_name = 'organization/requests/detail.html'
    title = gettext_lazy('Join request detail')
    pk_url_kwarg = 'rpk'

    def get_queryset(self):
        return super().get_queryset().select_related('organization', 'user__user').filter(
            organization__slug=self.kwargs['slug'],
        )

    def get_object(self, queryset=None):
        object = super(OrganizationRequestDetail, self).get_object(queryset)
        profile = self.request.profile
        if object.user_id != profile.id and not object.organization.is_admin(profile):
            raise PermissionDenied()
        return object


OrganizationRequestFormSet = modelformset_factory(OrganizationRequest, extra=0, fields=('state',), can_delete=True)


class OrganizationRequestBaseView(LoginRequiredMixin, OrganizationScopeMixin, SingleObjectTemplateResponseMixin,
                                  SingleObjectMixin, View):
    model = Organization
    tab = None

    def get_object(self, queryset=None):
        organization = super(OrganizationRequestBaseView, self).get_object(queryset)
        if not organization.is_admin(self.request.profile):
            raise PermissionDenied()
        return organization

    def get_requests(self):
        queryset = self.object.requests.select_related('user__user', 'user__display_badge', 'organization').defer(
            'user__about', 'user__notes', 'user__user_script',
        ).order_by('-id')
        return queryset

    def get_context_data(self, **kwargs):
        context = super(OrganizationRequestBaseView, self).get_context_data(**kwargs)
        context['title'] = _('Managing join requests for %s') % self.object.name
        context['content_title'] = format_html(_('Managing join requests for %s') %
                                               ' <a href="{1}">{0}</a>', self.object.name,
                                               self.object.get_absolute_url())
        context['tab'] = self.tab
        return context


class OrganizationRequestView(OrganizationRequestBaseView):
    template_name = 'organization/requests/pending.html'
    tab = 'pending'

    def get_context_data(self, **kwargs):
        context = super(OrganizationRequestView, self).get_context_data(**kwargs)
        context['formset'] = self.formset
        return context

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        self.formset = OrganizationRequestFormSet(queryset=self.get_requests())
        context = self.get_context_data(object=self.object)
        return self.render_to_response(context)

    def get_requests(self):
        return super().get_requests().filter(state='P')

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        self.object = organization = self.get_object(self.get_queryset().select_for_update())
        self.formset = formset = OrganizationRequestFormSet(request.POST, request.FILES, queryset=self.get_requests())
        if formset.is_valid():
            ids = [form.instance.pk for form in formset.forms]
            if not all(ids) or len(ids) != len(set(ids)):
                messages.error(request, _('These requests have changed. Please review the current list.'))
                self.formset = OrganizationRequestFormSet(queryset=self.get_requests())
                return self.render_to_response(self.get_context_data(object=organization))

            if organization.slots is not None:
                deleted_set = set(formset.deleted_forms)
                to_approve = sum(form.cleaned_data['state'] == 'A' for form in formset.forms if form not in deleted_set)
                can_add = max(0, organization.slots - organization.members.count())
                if to_approve > can_add:
                    msg1 = ngettext('Your organization can only receive %d more member.',
                                    'Your organization can only receive %d more members.', can_add) % can_add
                    msg2 = ngettext('You cannot approve %d user.',
                                    'You cannot approve %d users.', to_approve) % to_approve
                    messages.error(request, msg1 + '\n' + msg2)
                    return self.render_to_response(self.get_context_data(object=organization))

            approved, rejected = 0, 0
            for obj in formset.save():
                if obj.state == 'A':
                    obj.user.organizations.add(obj.organization)
                    approved += 1
                elif obj.state == 'R':
                    rejected += 1
            messages.success(request,
                             ngettext('Approved %d user.', 'Approved %d users.', approved) % approved + '\n' +
                             ngettext('Rejected %d user.', 'Rejected %d users.', rejected) % rejected)
            return HttpResponseRedirect(request.get_full_path())
        return self.render_to_response(self.get_context_data(object=organization))

    put = post


class OrganizationRequestLog(OrganizationRequestBaseView):
    states = ('A', 'R')
    tab = 'log'
    template_name = 'organization/requests/log.html'

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        context = self.get_context_data(object=self.object)
        return self.render_to_response(context)

    def get_context_data(self, **kwargs):
        context = super(OrganizationRequestLog, self).get_context_data(**kwargs)
        context['requests'] = self.get_requests().filter(state__in=self.states)
        return context


class CreateOrganization(PermissionRequiredMixin, TitleMixin, CreateView):
    template_name = 'organization/edit.html'
    model = Organization
    form_class = OrganizationForm
    permission_required = 'judge.add_organization'

    def get_title(self):
        return _('Create new organization')

    def get_form_kwargs(self):
        kwargs = super(CreateOrganization, self).get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        with revisions.create_revision(atomic=True):
            revisions.set_comment(_('Created on site'))
            revisions.set_user(self.request.user)

            self.object = org = form.save()
            # slug is show in url
            # short_name is show in ranking
            org.short_name = org.slug[:20]
            org.save()
            org.admins.add(self.request.profile)
            all_admins = org.admins.all()
            g = get_organization_admin_group()
            for admin in all_admins:
                admin.user.groups.add(g)

            return HttpResponseRedirect(self.get_success_url())

    def dispatch(self, request, *args, **kwargs):
        if self.has_permission():
            if self.request.user.profile.admin_of.count() >= settings.VNOJ_ORGANIZATION_ADMIN_LIMIT and \
               not self.request.user.has_perm('judge.spam_organization'):
                return render(request, 'organization/create-limit-error.html', {
                    'admin_of': self.request.user.profile.admin_of.all(),
                    'admin_limit': settings.VNOJ_ORGANIZATION_ADMIN_LIMIT,
                    'title': _("Can't create organization"),
                }, status=403)
            return super(CreateOrganization, self).dispatch(request, *args, **kwargs)
        else:
            return generic_message(request, _("Can't create organization"),
                                   _('You are not allowed to create new organizations.'), status=403)


class EditOrganization(LoginRequiredMixin, TitleMixin, AdminOrganizationMixin, DraftUpdateView):
    template_name = 'organization/edit.html'
    model = Organization
    form_class = OrganizationForm

    def get_title(self):
        return _('Editing %s') % self.object.name

    def get_form_kwargs(self):
        kwargs = super(EditOrganization, self).get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_object(self, queryset=None):
        object = super(EditOrganization, self).get_object()
        if not self.can_edit_organization(object):
            raise PermissionDenied()
        return object

    def form_valid(self, form):
        with revisions.create_revision(atomic=True):
            old_admins = list(self.object.admins.select_related('user'))
            revisions.set_comment(_('Edited from site'))
            revisions.set_user(self.request.user)
            response = super(EditOrganization, self).form_valid(form)
            group = get_organization_admin_group()
            new_admins = list(self.object.admins.select_related('user'))
            for admin in new_admins:
                admin.user.groups.add(group)
            new_admin_ids = {admin.id for admin in new_admins}
            for old_admin in old_admins:
                if old_admin.id not in new_admin_ids and not old_admin.admin_of.exists():
                    old_admin.user.groups.remove(group)
            return response


class KickUserWidgetView(LoginRequiredMixin, AdminOrganizationMixin, SingleObjectMixin, View):
    def post(self, request, *args, **kwargs):
        organization = self.organization

        try:
            user = Profile.objects.get(id=request.POST.get('user', None))
        except (Profile.DoesNotExist, ValueError, TypeError):
            return generic_message(request, _("Can't kick user"),
                                   _('The user you are trying to kick does not exist!'), status=400)

        if not organization.members.filter(id=user.id).exists():
            return generic_message(request, _("Can't kick user"),
                                   _('The user you are trying to kick is not in organization: %s') %
                                   organization.name, status=400)

        if organization.admins.filter(id=user.id).exists():
            return generic_message(request, _("Can't kick user"),
                                   _('The user you are trying to kick is an admin of organization: %s.') %
                                   organization.name, status=400)

        organization.members.remove(user)
        return HttpResponseRedirect(organization.get_users_url())


# using PublicOrganizationMixin to allow user to view org's public information
# like name, request join org, ...
# However, they cannot see the organization private blog
class OrganizationHome(TitleMixin, PublicOrganizationMixin, PostListBase):
    template_name = 'organization/home.html'

    def get_queryset(self):
        queryset = BlogPost.objects.filter(organization=self.organization)

        if not self.request.user.has_perm('judge.edit_all_post'):
            if not self.can_edit_organization():
                if self.org_access['member']:
                    # Normal user can only view public posts
                    queryset = queryset.filter(publish_on__lte=timezone.now(), visible=True)
                else:
                    # User cannot view organization blog
                    # if they are not in the org
                    # even if the org is public
                    return BlogPost.objects.none()
            else:
                # Org admin can view public posts & their own posts
                queryset = queryset.filter(Q(visible=True) | Q(authors=self.request.profile)).distinct()

        if self.request.user.is_authenticated:
            profile = self.request.profile
            queryset = queryset.annotate(
                my_vote=FilteredRelation('votes', condition=Q(votes__voter_id=profile.id)),
            ).annotate(vote_score=Coalesce(F('my_vote__score'), Value(0)))

        return queryset.order_by('-sticky', '-publish_on').prefetch_related('authors__user')

    def get_context_data(self, **kwargs):
        context = super(OrganizationHome, self).get_context_data(**kwargs)
        context['page_prefix'] = reverse('organization_home', args=[self.object.slug]) + '/'
        context['first_page_href'] = reverse('organization_home', args=[self.object.slug])
        context['title'] = self.object.name
        context['can_edit'] = self.can_edit_organization()
        context['is_owner'] = self.request.user.is_authenticated and self.object.is_admin(self.request.profile)
        if not self.organization.about.strip() and not context['posts']:
            context['member_sample'] = (
                listed_members(self.organization).order_by(OrganizationUsers.default_sort, 'id')
                .select_related('user', 'display_badge')
                .only('display_rank', 'rating', 'username_display_override', 'user__username',
                      'display_badge__name', 'display_badge__mini', 'performance_points', 'problem_count')[:5]
            )

        user = self.request.user
        if not self.object.is_open:
            pending = self.object.requests.filter(state='P')
            if context['is_owner']:
                context['num_requests'] = pending.count()
            elif user.is_authenticated and not self.org_access['member']:
                context['pending_request'] = pending.filter(user=user.profile).first()

        if self.org_access['problems']:
            context['new_problems'] = Problem.objects.filter(
                is_public=True, is_organization_private=True,
                organizations=self.object) \
                .order_by('-date', '-id')[:settings.DMOJ_BLOG_NEW_PROBLEM_COUNT]

        see_private_contest = user.has_perm('judge.see_private_contest') or user.has_perm('judge.edit_all_contest')
        if self.org_access['contests']:
            new_contests = Contest.objects.filter(
                is_visible=True, is_organization_private=True,
                organizations=self.object) \
                .order_by('-end_time', '-id')

            if not see_private_contest:
                _filter = Q(is_private=False)
                if user.is_authenticated:
                    _filter |= Q(private_contestants=user.profile)
                new_contests = new_contests.filter(_filter).distinct()

            context['new_contests'] = new_contests[:settings.DMOJ_BLOG_NEW_PROBLEM_COUNT]

        return context


class ProblemListOrganization(PrivateOrganizationMixin, ProblemList):
    context_object_name = 'problems'
    template_name = 'organization/problem-list.html'
    section = 'problems'

    def get_hot_problems(self):
        return None

    def get_context_data(self, **kwargs):
        context = super(ProblemListOrganization, self).get_context_data(**kwargs)
        if not self.is_in_organization_subdomain():
            context['title'] = self.organization.name
        return context

    def get_filter(self):
        """Get filter for visible problems in an organization

        The logic of this is:
            - If user has perm `see_private_problem`, they
            can view all org's problem (including private problems)
            - Otherwise, they can view all public problems and
            problems that they are authors/curators/testers

        With that logic, Organization admins cannot view private
        problems of other admins unless they are authors/curators/testers
        """
        if self.request.user.has_perm('judge.see_private_problem'):
            return Q(organizations=self.organization)

        _filter = Q(is_public=True)

        # Authors, curators, and testers should always have access, so OR at the very end.
        if self.profile is not None:
            _filter |= Q(authors=self.profile)
            _filter |= Q(curators=self.profile)
            _filter |= Q(testers=self.profile)

        return _filter & Q(organizations=self.organization)


class MonthlyCreditUsageOrganization(TitleMixin, AdminOrganizationMixin, ListView):
    model = OrganizationMonthlyUsage
    template_name = 'organization/usage.html'
    context_object_name = 'usages'

    def get_queryset(self):
        return OrganizationMonthlyUsage.objects.filter(organization=self.organization)\
            .order_by('-time').values('time', 'consumed_credit')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = _('%s · Organization cost') % self.organization.name

        sec_per_hour = 60 * 60
        months = [{'time': None, 'consumed_credit': self.organization.current_consumed_credit}, *context['usages']]
        for month in months:
            credit = month['consumed_credit']
            month['hours'] = round(credit / sec_per_hour, 2)
            month['cost'] = round(
                max(0, credit - settings.VNOJ_MONTHLY_FREE_CREDIT) / sec_per_hour * settings.VNOJ_PRICE_PER_HOUR, 3,
            )
        context['months'] = months
        context['peak_hours'] = max(month['hours'] for month in months)
        context['peak_cost'] = max(month['cost'] for month in months)

        monthly_credit = int(self.organization.monthly_credit)

        context['monthly_credit'] = {
            'hour': monthly_credit // sec_per_hour,
            'minute': (monthly_credit % sec_per_hour) // 60,
            'second': monthly_credit % 60,
        }

        available_credit = int(self.organization.available_credit)

        context['available_credit'] = {
            'hour': available_credit // sec_per_hour,
            'minute': (available_credit % sec_per_hour) // 60,
            'second': available_credit % 60,
        }

        return context


class ContestListOrganization(PrivateOrganizationMixin, ContestList):
    template_name = 'organization/contest-list.html'
    section = 'contests'
    hide_private_contests = None

    def _get_queryset(self):
        query_set = super(ContestListOrganization, self)._get_queryset()
        query_set = query_set.filter(is_organization_private=True, organizations=self.organization)
        return query_set

    def get_context_data(self, **kwargs):
        context = super(ContestListOrganization, self).get_context_data(**kwargs)
        if not self.is_in_organization_subdomain():
            context['title'] = self.organization.name
        return context


class SubmissionListOrganization(InfinitePaginationMixin, PrivateOrganizationMixin, SubmissionsListBase):
    template_name = 'organization/submission-list.html'
    section = 'submissions'

    def _get_base_id_queryset(self):
        query_set = super(SubmissionListOrganization, self)._get_base_id_queryset()
        query_set = query_set.filter(problem__organizations=self.organization)
        return query_set

    def paginate_queryset(self, queryset, page_size):
        paginator, page, object_list, has_other = super().paginate_queryset(queryset, page_size)
        if object_list and not isinstance(object_list[0], Submission):
            ids = list(object_list)
            if ids:
                full_submissions = self._fetch_full_submissions(ids)
                page.object_list = full_submissions
                object_list = full_submissions
        return paginator, page, object_list, has_other

    def get_context_data(self, **kwargs):
        context = super(SubmissionListOrganization, self).get_context_data(**kwargs)
        if not self.is_in_organization_subdomain():
            context['title'] = self.organization.name
            context['content_title'] = self.organization.name
        return context


class ProblemCreateOrganization(AdminOrganizationMixin, ProblemCreate):
    permission_required = 'judge.create_organization_problem'
    tab = 'create_problem'

    def get_context_data(self, **kwargs):
        context = super(ProblemCreateOrganization, self).get_context_data(**kwargs)
        context['tab'] = self.tab
        return context

    def get_initial(self):
        initial = super(ProblemCreateOrganization, self).get_initial()
        initial = initial.copy()
        initial['code'] = ''.join(x for x in self.organization.slug.lower() if x.isalnum()) + '_'
        return initial

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['org_pk'] = self.organization.pk
        return kwargs

    def form_valid(self, form):
        with revisions.create_revision(atomic=True):
            self.object = problem = form.save()
            problem.authors.add(self.request.user.profile)
            problem.allowed_languages.set(Language.objects.filter(include_in_problem=True))

            problem.is_organization_private = True
            problem.organizations.add(self.organization)
            problem.date = timezone.now()
            self.save_statement(form, problem)
            problem.save()

            revisions.set_comment(_('Created on site'))
            revisions.set_user(self.request.user)

        on_new_problem.delay(problem.code)
        return HttpResponseRedirect(self.get_success_url())


class BlogPostCreateOrganization(AdminOrganizationMixin, PermissionRequiredMixin, BlogPostCreate):
    permission_required = 'judge.edit_organization_post'

    def get_initial(self):
        initial = super(BlogPostCreateOrganization, self).get_initial()
        initial = initial.copy()
        initial['publish_on'] = timezone.now()
        return initial

    def form_valid(self, form):
        with revisions.create_revision(atomic=True):
            post = form.save()
            post.authors.add(self.request.user.profile)
            post.slug = ''.join(x for x in self.organization.slug.lower() if x.isalnum())  # Initial post slug
            post.organization = self.organization
            post.save()

            revisions.set_comment(_('Created on site'))
            revisions.set_user(self.request.user)

        return HttpResponseRedirect(post.get_absolute_url())


class ContestCreateOrganization(AdminOrganizationMixin, CreateContest):
    permission_required = 'judge.create_private_contest'
    tab = 'create_contest'

    def get_context_data(self, **kwargs):
        context = super(ContestCreateOrganization, self).get_context_data(**kwargs)
        context['tab'] = self.tab
        return context

    def get_initial(self):
        initial = super(ContestCreateOrganization, self).get_initial()
        initial = initial.copy()
        initial['key'] = ''.join(x for x in self.organization.slug.lower() if x.isalnum()) + '_'
        return initial

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['org_pk'] = self.organization.pk
        return kwargs

    def save_contest_form(self, form):
        self.object = form.save()
        self.object.authors.add(self.request.profile)
        self.object.is_organization_private = True
        self.object.organizations.add(self.organization)
        self.object.save()
