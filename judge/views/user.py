import os
from operator import attrgetter
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import Permission
from django.contrib.auth.views import LoginView, PasswordChangeView, PasswordResetView, redirect_to_login
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured, PermissionDenied, ValidationError
from django.db.models import F, FilteredRelation, Prefetch, Q
from django.db.models.expressions import Value
from django.db.models.functions import Coalesce
from django.forms import Form
from django.http import Http404, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.functional import cached_property
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.http import require_POST
from django.views.generic import DetailView, FormView, ListView, TemplateView, View
from reversion import revisions

from judge.forms import CustomAuthenticationForm, ProfileForm, UserBanForm, UserDownloadDataForm, UserForm, \
    newsletter_id
from judge.models import BlogPost, Organization, Profile, Rating
from judge.models import Comment, CommentVote
from judge.tasks import prepare_user_data
from judge.utils.file_cache import export_filename
from judge.utils.infinite_paginator import InfinitePaginationMixin
from judge.utils.local_dates import local_day_counts
from judge.utils.problems import contest_completed_ids, user_completed_ids
from judge.utils.pwned import PwnedPasswordsValidator
from judge.utils.ranker import ranker
from judge.utils.submission_visibility import visible_submission_list
from judge.utils.subscription import Subscription
from judge.utils.views import DiggPaginatorMixin, QueryStringSortMixin, SingleObjectFormView, TitleMixin, \
    export_response, generic_message
from judge.views.blog import PostListBase
from judge.views.exports import PrepareDataMixin
from .contests import ContestRanking

__all__ = ['UserPage', 'UserAboutPage', 'UserCommentPage', 'UserDownloadData', 'UserPrepareData',
           'users', 'edit_profile']


class UserMixin(object):
    model = Profile
    slug_field = 'user__username'
    slug_url_kwarg = 'user'
    context_object_name = 'user'

    def render_to_response(self, context, **response_kwargs):
        return super(UserMixin, self).render_to_response(context, **response_kwargs)


# This is almost the same as UserMixin
# However, I need to write a new class because
# the current mixin is for Profile DetailView.
class CustomUserMixin(object):
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['user'] = self.user
        context['content_title'] = self.user.display_name
        if self.user.display_name != self.user.username:
            context['content_title'] += f' (@{self.user.username})'
        return context

    def dispatch(self, request, *args, **kwargs):
        if 'user' not in kwargs:
            raise ImproperlyConfigured('must pass an username')
        self.user = get_object_or_404(Profile, user__username=kwargs['user'])
        self.object = self.user
        return super(CustomUserMixin, self).dispatch(request, *args, **kwargs)


class UserPage(TitleMixin, UserMixin, DetailView):
    template_name = 'user/user-base.html'

    def get_queryset(self):
        return Profile.objects.select_related('user', 'display_badge').prefetch_related(
            Prefetch(
                'organizations',
                queryset=Organization.objects.filter(is_unlisted=False).only('name', 'id', 'slug'),
            ),
        )

    def get_object(self, queryset=None):
        if self.kwargs.get(self.slug_url_kwarg, None) is None:
            return self.request.profile
        return super(UserPage, self).get_object(queryset)

    def dispatch(self, request, *args, **kwargs):
        if self.kwargs.get(self.slug_url_kwarg, None) is None:
            if not self.request.user.is_authenticated:
                return redirect_to_login(self.request.get_full_path())
        try:
            return super(UserPage, self).dispatch(request, *args, **kwargs)
        except Http404:
            return generic_message(request, _('No such user'), _('No user handle "%s".') %
                                   self.kwargs.get(self.slug_url_kwarg, None), status=404)

    def get_title(self):
        return (_('My account') if self.request.user == self.object.user else
                _('User %s') % self.object.display_name)

    # TODO: the same code exists in problem.py, maybe move to problems.py?
    @cached_property
    def profile(self):
        if not self.request.user.is_authenticated:
            return None
        return self.request.profile

    @cached_property
    def in_contest(self):
        return self.profile is not None and self.profile.current_contest is not None

    def get_completed_problems(self):
        if self.in_contest:
            return contest_completed_ids(self.profile.current_contest)
        else:
            return user_completed_ids(self.profile) if self.profile is not None else ()

    def get_context_data(self, **kwargs):
        context = super(UserPage, self).get_context_data(**kwargs)

        context['hide_solved'] = int(self.hide_solved)
        context['authored'] = self.object.authored_problems.filter(is_public=True, is_organization_private=False) \
                                  .select_related('group').order_by('code')
        if not self.object.is_unlisted:
            listed = Profile.objects.filter(is_unlisted=False)
            context['rank'] = listed.filter(performance_points__gt=self.object.performance_points).count() + 1
            if self.object.rating is not None:
                context['rating_rank'] = listed.filter(rating__gt=self.object.rating).count() + 1
        return context

    def get(self, request, *args, **kwargs):
        self.hide_solved = request.GET.get('hide_solved') == '1' if 'hide_solved' in request.GET else False
        return super(UserPage, self).get(request, *args, **kwargs)


class CustomLoginView(LoginView):
    template_name = 'registration/login.html'
    extra_context = {'title': gettext_lazy('Login')}
    authentication_form = CustomAuthenticationForm
    redirect_authenticated_user = True

    def dispatch(self, request, *args, **kwargs):
        if settings.OAUTH_ONLY and request.method not in ('GET', 'HEAD', 'OPTIONS'):
            return generic_message(
                request,
                _('Login disabled'),
                _('Password login is disabled. Please sign in with an OAuth provider.'),
                status=403,
            )
        return super(CustomLoginView, self).dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super(CustomLoginView, self).get_context_data(**kwargs)
        context['oauth'] = context['form']
        context['oauth_only'] = settings.OAUTH_ONLY
        return context

    def form_valid(self, form):
        password = form.cleaned_data['password']
        validator = PwnedPasswordsValidator()
        try:
            validator.validate(password)
        except ValidationError:
            self.request.session['password_pwned'] = True
        else:
            self.request.session['password_pwned'] = False
        return super().form_valid(form)


class CustomPasswordChangeView(PasswordChangeView):
    template_name = 'registration/password_change_form.html'

    def form_valid(self, form):
        self.request.session['password_pwned'] = False
        return super().form_valid(form)


class UserAboutPage(UserPage):
    template_name = 'user/user-about.html'

    def get_context_data(self, **kwargs):
        context = super(UserAboutPage, self).get_context_data(**kwargs)
        viewer = self.request.user
        context['ratings'] = Rating.visible_history(self.object, viewer)

        # Activity must follow exactly the same scope as the member's history.
        contest = self.request.participation.contest if self.request.in_contest else None
        visible = visible_submission_list(
            self.object.submission_set.all(), viewer, contest=contest, limit_to_batch=True,
        )
        days = dict(local_day_counts(visible, timezone.get_current_timezone()))
        today = timezone.localdate()
        context['submission_data'] = {day.isoformat(): count for day, count in days.items()}
        context['submission_metadata'] = {
            'min_year': min(days, default=today).year,
            'today': [today.year, today.month, today.day],
        }
        return context


class UserBan(UserMixin, TitleMixin, SingleObjectFormView):
    template_name = 'user/ban.html'
    form_class = UserBanForm

    def get_title(self):
        return _('Ban {0}').format(self.object.user.username)

    def form_valid(self, form):
        user = self.object
        with revisions.create_revision(atomic=True):
            user.ban_user(form.cleaned_data['ban_reason'])
            revisions.set_user(self.request.user)
            revisions.set_comment(_('Banned by %s') % self.request.user)

        return HttpResponseRedirect(reverse('user_page', args=(user.user.username,)))

    def dispatch(self, request, *args, **kwargs):
        self.object = self.get_object()
        if not self.object.can_be_banned_by(self.request.user):
            raise PermissionDenied()
        return super().dispatch(request, *args, **kwargs)


class UserUnban(UserBan):
    form_class = Form

    def get_title(self):
        return _('Unban {0}').format(self.object.user.username)

    def form_valid(self, form):
        user = self.object
        with revisions.create_revision(atomic=True):
            user.unban_user()
            revisions.set_user(self.request.user)
            revisions.set_comment(_('Unbanned by %s') % self.request.user)

        return HttpResponseRedirect(reverse('user_page', args=(user.user.username,)))


class UserBlogPage(CustomUserMixin, PostListBase):
    template_name = 'user/blog.html'

    def get_queryset(self):
        queryset = BlogPost.objects.filter(authors=self.user, organization=None)

        if self.request.user != self.user.user and not self.request.user.is_superuser:
            queryset = queryset.filter(visible=True, publish_on__lte=timezone.now())

        if self.request.user.is_authenticated:
            profile = self.request.profile
            queryset = queryset.annotate(
                my_vote=FilteredRelation('votes', condition=Q(votes__voter_id=profile.id)),
            ).annotate(vote_score=Coalesce(F('my_vote__score'), Value(0)))

        return queryset.order_by('-sticky', '-publish_on').prefetch_related('authors__user')


class UserCommentPage(CustomUserMixin, DiggPaginatorMixin, ListView):
    template_name = 'user/comment.html'
    model = Comment
    paginate_by = 10
    context_object_name = 'comments'
    title = None

    def get_queryset(self):
        return Comment.get_newest_visible_comments(viewer=self.request.user,
                                                   author=self.user,
                                                   n=self.paginate_by * 50,
                                                   batch=2 * self.paginate_by)

    def get_context_data(self, **kwargs):
        context = super(UserCommentPage, self).get_context_data(**kwargs)
        context['first_page_href'] = None
        context['title'] = self.title or _('Page %d of Comments') % context['page_obj'].number
        context['vote_hide_threshold'] = settings.DMOJ_COMMENT_VOTE_HIDE_THRESHOLD

        if self.request.user.is_authenticated:
            comments = context['comments']
            votes = dict(CommentVote.objects.filter(voter=self.request.profile, comment__in=comments)
                         .values_list('comment_id', 'score'))
            for comment in comments:
                comment.vote_score = votes.get(comment.pk, 0)
            context['is_new_user'] = self.request.profile.is_new_user
            context['interact_min_problem_count_msg'] = \
                _('You need to have solved at least %d problems before your voice can be heard.') \
                % settings.VNOJ_INTERACT_MIN_PROBLEM_COUNT

        return context

    @method_decorator(require_POST)
    def delete_comments(self, request, *args, **kwargs):
        if not request.user.has_perm('judge.change_comment'):
            raise PermissionDenied()

        user = self.user
        affected_author_ids = set()
        for comment in Comment.get_newest_visible_comments(viewer=request.user, author=user,
                                                           batch=2 * self.paginate_by):
            descendants = comment.get_descendants(include_self=True).filter(hidden=False)
            affected_author_ids.update(descendants.values_list('author_id', flat=True))
            descendants.update(hidden=True)
        for affected_profile in Profile.objects.filter(id__in=affected_author_ids):
            affected_profile.calculate_contribution_points()
        return HttpResponseRedirect(reverse('user_comment', args=(user.user.username,)))

    def dispatch(self, request, *args, **kwargs):
        if not request.user.has_perm('judge.view_all_user_comment'):
            raise PermissionDenied()
        if request.method == 'POST':
            if 'user' not in kwargs:
                raise ImproperlyConfigured('must pass an username')
            self.user = get_object_or_404(Profile, user__username=kwargs['user'])
            return self.delete_comments(request, *args, **kwargs)
        return super().dispatch(request, *args, **kwargs)


class UserDataMixin:
    @cached_property
    def data_path(self):
        return os.path.join(settings.DMOJ_USER_DATA_CACHE, export_filename('user', self.request.profile.id))

    def dispatch(self, request, *args, **kwargs):
        if not settings.DMOJ_USER_DATA_DOWNLOAD or self.request.profile.mute:
            raise Http404()
        return super().dispatch(request, *args, **kwargs)


class UserPrepareData(LoginRequiredMixin, UserDataMixin, TitleMixin, PrepareDataMixin, FormView):
    title = gettext_lazy('Download your data')
    form_class = UserDownloadDataForm
    export_kind = 'user'
    export_task = prepare_user_data

    @property
    def export_owner(self):
        return self.request.profile

    @property
    def rate_limit(self):
        return settings.DMOJ_USER_DATA_DOWNLOAD_RATELIMIT

    def progress_message(self):
        return _('Preparing your data...')


class UserDownloadData(LoginRequiredMixin, UserDataMixin, View):
    def get(self, request, *args, **kwargs):
        if not os.path.exists(self.data_path):
            raise Http404()

        internal = getattr(settings, 'DMOJ_USER_DATA_INTERNAL', None)
        url_path = internal and internal.rstrip('/') + '/' + os.path.basename(self.data_path)
        return export_response(request, url_path, self.data_path, f'{self.request.user.username}-data.zip')


@login_required
def edit_profile(request):
    if request.profile.mute:
        return generic_message(
            request, _("Can't edit profile"), _('Your account cannot edit this profile.'), status=403,
        )
    if request.method == 'POST':
        form = ProfileForm(request.POST, instance=request.profile, user=request.user)
        form_user = UserForm(request.POST, instance=request.user)
        if form.is_valid() and form_user.is_valid():
            with revisions.create_revision(atomic=True):
                form_user.save()
                form.save()
                revisions.set_user(request.user)
                revisions.set_comment(_('Updated on site'))

            if newsletter_id is not None:
                try:
                    subscription = Subscription.objects.get(user=request.user, newsletter_id=newsletter_id)
                except Subscription.DoesNotExist:
                    if form.cleaned_data['newsletter']:
                        Subscription(user=request.user, newsletter_id=newsletter_id, subscribed=True).save()
                else:
                    if subscription.subscribed != form.cleaned_data['newsletter']:
                        subscription.update(('unsubscribe', 'subscribe')[form.cleaned_data['newsletter']])

            perm = Permission.objects.get(codename='test_site', content_type=ContentType.objects.get_for_model(Profile))
            if form.cleaned_data['test_site']:
                request.user.user_permissions.add(perm)
            else:
                request.user.user_permissions.remove(perm)

            messages.success(request, _('Profile updated.'))
            return HttpResponseRedirect(request.path)
    else:
        form = ProfileForm(instance=request.profile, user=request.user)
        form_user = UserForm(instance=request.user)
        if newsletter_id is not None:
            try:
                subscription = Subscription.objects.get(user=request.user, newsletter_id=newsletter_id)
            except Subscription.DoesNotExist:
                form.fields['newsletter'].initial = False
            else:
                form.fields['newsletter'].initial = subscription.subscribed
        form.fields['test_site'].initial = request.user.has_perm('judge.test_site')

    return render(request, 'user/edit-profile.html', {
        'require_staff_2fa': settings.DMOJ_REQUIRE_STAFF_2FA, 'form_user': form_user,
        'form': form, 'title': _('Edit profile'), 'profile': request.profile,
        'can_download_data': bool(settings.DMOJ_USER_DATA_DOWNLOAD),
        'has_math_config': bool(settings.MATHOID_URL),
        'ignore_user_script': True,
        'TIMEZONE_MAP': settings.TIMEZONE_MAP,
    })


@require_POST
@login_required
def generate_api_token(request):
    profile = request.profile
    with revisions.create_revision(atomic=True):
        revisions.set_user(request.user)
        revisions.set_comment(_('Generated API token for user'))
        return JsonResponse({'data': {'token': profile.generate_api_token()}})


@require_POST
@login_required
def remove_api_token(request):
    profile = request.profile
    with revisions.create_revision(atomic=True):
        profile.api_token = None
        profile.save()
        revisions.set_user(request.user)
        revisions.set_comment(_('Removed API token for user'))
    return JsonResponse({})


@require_POST
@login_required
def generate_scratch_codes(request):
    profile = request.profile
    if not (profile.is_totp_enabled or profile.is_webauthn_enabled):
        raise PermissionDenied()
    with revisions.create_revision(atomic=True):
        codes = profile.generate_scratch_codes()
        revisions.set_user(request.user)
        revisions.set_comment(_('Generated scratch codes for user'))
    return JsonResponse({'data': {'codes': codes}})


class ProfileRanking(QueryStringSortMixin, DiggPaginatorMixin, TitleMixin, ListView):
    model = Profile
    context_object_name = 'users'
    paginate_by = 100

    def get_queryset(self):
        return (Profile.objects.filter(is_unlisted=False).order_by(self.order, 'id')
                .select_related('user', 'display_badge')
                .prefetch_related(Prefetch(
                    'organizations',
                    queryset=Organization.objects.filter(is_unlisted=False).only('name', 'id', 'slug'),
                ))
                .only('display_rank', 'rating', 'username_display_override', 'user__username', 'user__first_name',
                      'display_badge__mini', 'display_badge__name', *self.score_fields))

    def rank_page(self, users, page):
        field = self.order.lstrip('-')
        offset = self.paginate_by * (page - 1)
        # Only the first group can share its rank with people on an earlier page.
        earlier_ties = 0
        if offset and users:
            first = users[0]
            earlier_ties = Profile.objects.filter(
                is_unlisted=False, pk__lt=first.pk, **{field: getattr(first, field)},
            ).count()
        for rank, profile in ranker(users, key=attrgetter(field), rank=offset):
            yield (rank - earlier_ties if rank == offset + 1 else rank), profile

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        users = context['users']
        context['users'] = self.rank_page(users, context['page_obj'].number)
        context['rank_search'] = reverse(self.search_route)
        context['rank_order'] = self.order if self.order != self.default_sort else ''
        if self.request.user.is_authenticated and not self.request.profile.is_unlisted:
            username = self.request.user.username
            if any(user.id == self.request.profile.id for user in users):
                context['my_rank_url'] = '#user-' + username
            else:
                query = {'handle': username}
                if context['rank_order']:
                    query['order'] = self.order
                context['my_rank_url'] = context['rank_search'] + '?' + urlencode(query)
        context.update(self.get_sort_context())
        context.update(self.get_sort_paginate_context())
        return context


class UserList(InfinitePaginationMixin, ProfileRanking):
    title = gettext_lazy('Leaderboard')
    template_name = 'user/list.html'
    search_route = 'user_ranking_redirect'
    score_fields = ('points', 'performance_points', 'problem_count')
    all_sorts = frozenset((*score_fields, 'rating'))
    default_desc = all_sorts
    default_sort = '-rating'


class ContribList(ProfileRanking):
    title = gettext_lazy('Contributors')
    template_name = 'user/contrib-list.html'
    search_route = 'user_contributor_redirect'
    score_fields = ('contribution_points',)
    all_sorts = frozenset(score_fields)
    default_desc = all_sorts
    default_sort = '-contribution_points'


user_list_view = UserList.as_view()
contrib_list_view = ContribList.as_view()


class FixedContestRanking(ContestRanking):
    contest = None

    def get_object(self, queryset=None):
        return self.contest


def users(request):
    return user_list_view(request)


def _find_in_ranking(request, route, ranking):
    username = request.GET.get('handle', '').strip()
    base_url = reverse(route)
    listed = Profile.objects.filter(is_unlisted=False)
    user = listed.select_related('user').filter(user__username__iexact=username).first() if username else None
    order = request.GET.get('order', '')
    if order.removeprefix('-') not in ranking.all_sorts:
        order = ranking.default_sort
    query = {'order': order} if order != ranking.default_sort else {}
    if user is None:
        query['missing'] = username
        return HttpResponseRedirect('%s?%s#search-handle' % (base_url, urlencode(query)))

    # Match the table's database sort, including nullable ratings and ascending IDs on ties.
    field = order.lstrip('-')
    score = getattr(user, field)
    descending = order.startswith('-')
    if score is None:
        before = Q(**{field + '__isnull': False}) if descending else Q(pk__in=[])
    elif descending:
        before = Q(**{field + '__gt': score})
    else:
        before = Q(**{field + '__lt': score}) | Q(**{field + '__isnull': True})
    earlier_tie = Q(pk__lt=user.pk, **{field: score})
    page = listed.filter(before | earlier_tie).count() // ranking.paginate_by + 1
    if page > 1:
        query['page'] = page
    suffix = '?' + urlencode(query) if query else ''
    return HttpResponseRedirect('%s%s#user-%s' % (base_url, suffix, user.user.username))


def user_ranking_redirect(request):
    return _find_in_ranking(request, 'user_list', UserList)


def user_contributor_redirect(request):
    return _find_in_ranking(request, 'contributors_list', ContribList)


class UserLogoutView(TitleMixin, TemplateView):
    template_name = 'registration/logout.html'
    title = gettext_lazy('You have been successfully logged out.')

    def post(self, request, *args, **kwargs):
        auth_logout(request)
        return HttpResponseRedirect(request.get_full_path())


class CustomPasswordResetView(PasswordResetView):
    title = gettext_lazy('Password reset')
    from_email = settings.SERVER_EMAIL
    template_name = 'registration/password_reset.html'
    html_email_template_name = 'registration/password_reset_email.html'
    email_template_name = 'registration/password_reset_email.txt'

    def post(self, request, *args, **kwargs):
        key = f'pwreset!{request.META["REMOTE_ADDR"]}'
        cache.add(key, 0, timeout=settings.DMOJ_PASSWORD_RESET_LIMIT_WINDOW)
        if cache.incr(key) > settings.DMOJ_PASSWORD_RESET_LIMIT_COUNT:
            return HttpResponse(_('You have sent too many password reset requests. Please try again later.'),
                                content_type='text/plain', status=429)

        self.extra_email_context = {
            'misc_config': request.misc_config,
        }

        return super().post(request, *args, **kwargs)
