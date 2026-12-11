import json
import os
from datetime import datetime
from datetime import timedelta
from operator import attrgetter
from urllib.parse import quote, urlencode

import pytz
from django.conf import settings
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import Permission
from django.contrib.auth.views import LoginView, PasswordChangeView, PasswordResetView, redirect_to_login
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured, PermissionDenied, ValidationError
from django.db.models import Count, F, FilteredRelation, Max, Min, Prefetch, Q
from django.db.models.expressions import Value
from django.db.models.fields import DateField
from django.db.models.functions import Cast, Coalesce
from django.forms import Form
from django.http import Http404, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.formats import date_format
from django.utils.functional import cached_property
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.http import require_POST
from django.views.generic import DetailView, FormView, ListView, TemplateView, View
from reversion import revisions

from judge.forms import CustomAuthenticationForm, ProfileForm, UserBanForm, UserDownloadDataForm, UserForm, \
    newsletter_id
from judge.models import BlogPost, Organization, Profile
from judge.models import Comment
from judge.ratings import rating_class, rating_progress
from judge.tasks import prepare_user_data
from judge.utils.celery import task_status_by_id, task_status_url_by_id
from judge.utils.file_cache import export_filename
from judge.utils.infinite_paginator import InfinitePaginationMixin
from judge.utils.problems import contest_completed_ids, user_completed_ids
from judge.utils.pwned import PwnedPasswordsValidator
from judge.utils.ranker import ranker
from judge.utils.subscription import Subscription
from judge.utils.views import DiggPaginatorMixin, QueryStringSortMixin, SingleObjectFormView, TitleMixin, \
    export_response, generic_message
from judge.views.blog import PostListBase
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
        rating = self.object.ratings.order_by('-contest__end_time')[:1]
        context['rating'] = rating[0] if rating else None

        context['rank'] = Profile.objects.filter(
            is_unlisted=False, performance_points__gt=self.object.performance_points,
        ).exclude(id=self.object.id).count() + 1

        if rating:
            rating_value = self.object.rating if self.object.rating is not None else rating[0].rating
            context['rating_rank'] = Profile.objects.filter(
                is_unlisted=False, rating__gt=rating_value,
            ).count() + 1
        context.update(self.object.ratings.aggregate(min_rating=Min('rating'), max_rating=Max('rating'),
                                                     contests=Count('contest')))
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


EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


class UserAboutPage(UserPage):
    template_name = 'user/user-about.html'

    def get_context_data(self, **kwargs):
        context = super(UserAboutPage, self).get_context_data(**kwargs)
        ratings = context['ratings'] = self.object.ratings.order_by('-contest__end_time').select_related('contest') \
            .defer('contest__description')

        context['rating_data'] = mark_safe(json.dumps([{
            'label': rating.contest.name,
            'rating': rating.rating,
            'ranking': rating.rank,
            'link': '%s#!%s' % (reverse('contest_ranking', args=(rating.contest.key,)), self.object.user.username),
            'timestamp': (rating.contest.end_time - EPOCH).total_seconds() * 1000,
            'date': date_format(timezone.localtime(rating.contest.end_time), _('M j, Y, G:i')),
            'class': rating_class(rating.rating),
            'height': '%.3fem' % rating_progress(rating.rating),
        } for rating in ratings]))

        user_timezone = (
            self.request.profile.timezone
            if self.request is not None and self.request.profile is not None and self.request.profile.timezone
            else settings.DEFAULT_USER_TIME_ZONE
        )
        try:
            tz = pytz.timezone(user_timezone)
        except pytz.UnknownTimeZoneError:
            tz = pytz.timezone(settings.DEFAULT_USER_TIME_ZONE)
        offset = timezone.now().astimezone(tz).utcoffset()
        timezone_offset = int(offset.total_seconds()) if offset is not None else 0

        cache_key = 'user_submissions_graph:%s:%s' % (self.object.id, timezone_offset)
        submission_chart_data = cache.get(cache_key)
        if submission_chart_data is None:
            submissions = (
                self.object.submission_set
                .annotate(date_only=Cast(F('date') + timedelta(seconds=timezone_offset), DateField()))
                .values('date_only').annotate(cnt=Count('id'))
            )
            sub_data = {}
            min_year = None
            for date_counts in submissions:
                date_only = date_counts['date_only']
                if date_only is None:
                    continue
                sub_data[date_only.isoformat()] = date_counts['cnt']
                if min_year is None or date_only.year < min_year:
                    min_year = date_only.year
            submission_chart_data = {
                'data': sub_data,
                'min_year': min_year,
            }
            cache.set(cache_key, submission_chart_data, 900)  # 15 minutes

        context['submission_data'] = mark_safe(json.dumps(submission_chart_data['data']))
        context['submission_metadata'] = mark_safe(json.dumps({
            'min_year': submission_chart_data['min_year'],
        }))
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


class UserPrepareData(LoginRequiredMixin, UserDataMixin, TitleMixin, FormView):
    template_name = 'user/prepare-data.html'
    form_class = UserDownloadDataForm

    @cached_property
    def _now(self):
        return timezone.now()

    @cached_property
    def can_prepare_data(self):
        return (
            self.request.profile.data_last_downloaded is None or
            self.request.profile.data_last_downloaded + settings.DMOJ_USER_DATA_DOWNLOAD_RATELIMIT < self._now or
            not os.path.exists(self.data_path)
        )

    @cached_property
    def data_cache_key(self):
        return 'celery_status_id:user_data_download_%s' % self.request.profile.id

    @cached_property
    def in_progress_url(self):
        status_id = cache.get(self.data_cache_key)
        status = task_status_by_id(status_id).status if status_id else None
        return (
            self.build_task_url(status_id)
            if status in ('PENDING', 'PROGRESS', 'STARTED')
            else None
        )

    def build_task_url(self, status_id):
        return task_status_url_by_id(
            status_id, message=_('Preparing your data...'), redirect=reverse('user_prepare_data'),
        )

    def get_title(self):
        return _('Download your data')

    def form_valid(self, form):
        self.request.profile.data_last_downloaded = self._now
        self.request.profile.save()
        status = prepare_user_data.delay(self.request.profile.id, json.dumps(form.cleaned_data))
        cache.set(self.data_cache_key, status.id)
        return HttpResponseRedirect(self.build_task_url(status.id))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['can_prepare_data'] = self.can_prepare_data
        context['can_download_data'] = os.path.exists(self.data_path)
        context['in_progress_url'] = self.in_progress_url
        context['ratelimit'] = settings.DMOJ_USER_DATA_DOWNLOAD_RATELIMIT

        if not self.can_prepare_data:
            context['time_until_can_prepare'] = (
                settings.DMOJ_USER_DATA_DOWNLOAD_RATELIMIT - (self._now - self.request.profile.data_last_downloaded)
            )
        return context

    def post(self, request, *args, **kwargs):
        if not self.can_prepare_data or self.in_progress_url is not None:
            raise PermissionDenied()
        return super().post(request, *args, **kwargs)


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
        return generic_message(request, _("Can't edit profile"), _('Your part is silent, little toad.'), status=403)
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


class UserList(QueryStringSortMixin, InfinitePaginationMixin, DiggPaginatorMixin, TitleMixin, ListView):
    model = Profile
    title = gettext_lazy('Leaderboard')
    context_object_name = 'users'
    template_name = 'user/list.html'
    paginate_by = 100
    all_sorts = frozenset(('points', 'problem_count', 'rating', 'performance_points'))
    default_desc = all_sorts
    default_sort = '-rating'

    def get_queryset(self):
        return (Profile.objects.filter(is_unlisted=False).order_by(self.order, 'id')
                .select_related('user', 'display_badge')
                .prefetch_related(Prefetch(
                    'organizations',
                    queryset=Organization.objects.filter(is_unlisted=False).only('name', 'id', 'slug'),
                ))
                .only('display_rank', 'points', 'rating', 'performance_points',
                      'problem_count', 'username_display_override',
                      'user__username', 'user__first_name',
                      'display_badge__mini', 'display_badge__name'))

    def get_context_data(self, **kwargs):
        context = super(UserList, self).get_context_data(**kwargs)
        context['users'] = ranker(
            context['users'],
            key=attrgetter(self.order.lstrip('-')),
            rank=self.paginate_by * (context['page_obj'].number - 1),
        )
        context['first_page_href'] = '.'
        context.update(self.get_sort_context())
        context.update(self.get_sort_paginate_context())
        return context


user_list_view = UserList.as_view()


class ContribList(QueryStringSortMixin, DiggPaginatorMixin, TitleMixin, ListView):
    model = Profile
    title = gettext_lazy('Contributors')
    context_object_name = 'users'
    template_name = 'user/contrib-list.html'
    paginate_by = 100
    all_sorts = frozenset(('contribution_points', ))
    default_desc = all_sorts
    default_sort = '-contribution_points'
    extra_context = {'handle_search_route': 'user_contributor_redirect'}

    def get_queryset(self):
        return (Profile.objects.filter(is_unlisted=False).order_by(self.order, 'id')
                .select_related('user', 'display_badge')
                .prefetch_related(Prefetch(
                    'organizations',
                    queryset=Organization.objects.filter(is_unlisted=False).only('name', 'id', 'slug'),
                ))
                .only('display_rank', 'rating', 'contribution_points',
                      'username_display_override',
                      'user__username', 'user__first_name',
                      'display_badge__mini', 'display_badge__name'))

    def get_context_data(self, **kwargs):
        context = super(ContribList, self).get_context_data(**kwargs)
        context['users'] = ranker(
            context['users'],
            key=attrgetter('contribution_points'),
            rank=self.paginate_by * (context['page_obj'].number - 1),
        )
        context['first_page_href'] = '.'
        context.update(self.get_sort_context())
        context.update(self.get_sort_paginate_context())
        return context


contrib_list_view = ContribList.as_view()


class FixedContestRanking(ContestRanking):
    contest = None

    def get_object(self, queryset=None):
        return self.contest


def users(request):
    return user_list_view(request)


def find_ranked_user(request, list_view, list_route):
    username = request.GET.get('handle', '').strip()
    if not username:
        return generic_message(request, _('Find user'), _('Enter a handle...'))

    listed = Profile.objects.filter(is_unlisted=False)
    try:
        profile = listed.select_related('user').get(user__username__iexact=username)
    except Profile.DoesNotExist:
        return generic_message(request, _('No such user'), _('No user handle "%s".') % username, status=404)

    order = list_view.get_sort_order(request)
    descending = order.startswith('-')
    field = order.lstrip('-')
    value = getattr(profile, field)
    preceding = Q(**{field: value}, pk__lt=profile.pk)
    # Match MySQL ordering: null ratings come first ascending and last descending.
    if value is not None:
        comparison = '__gt' if descending else '__lt'
        preceding |= Q(**{field + comparison: value})
    if value is None and descending:
        preceding |= Q(**{field + '__isnull': False})
    elif value is not None and not descending:
        preceding |= Q(**{field + '__isnull': True})

    page = listed.filter(preceding).count() // list_view.paginate_by + 1
    query = {}
    if order != list_view.default_sort:
        query['order'] = order
    if page > 1:
        query['page'] = page
    location = reverse(list_route)
    if query:
        location += '?' + urlencode(query)
    return HttpResponseRedirect(location + '#user-' + quote(profile.user.username, safe=''))


def user_ranking_redirect(request):
    return find_ranked_user(request, UserList(), 'user_list')


def user_contributor_redirect(request):
    return find_ranked_user(request, ContribList(), 'contributors_list')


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
            'logo_url': request.build_absolute_uri(static('icons/apple-touch-icon-180x180.png')),
            'misc_config': request.misc_config,
        }

        return super().post(request, *args, **kwargs)
