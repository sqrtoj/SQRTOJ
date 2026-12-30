from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, FilteredRelation, Prefetch, Q
from django.db.models.expressions import F, Value
from django.db.models.functions import Coalesce
from django.http import (Http404, HttpResponseBadRequest,
                         HttpResponseForbidden, HttpResponseNotFound,
                         HttpResponseRedirect, JsonResponse)
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.generic import CreateView, ListView, UpdateView
from django.views.generic.detail import SingleObjectMixin, View
from reversion import revisions

from judge.comments import CommentedDetailView
from judge.forms import BlogPostForm
from judge.models import (BlogPost, BlogVote, Comment, Contest, Language,
                          Problem, Profile, Submission, Ticket)
from judge.tasks import on_new_blogpost
from judge.utils.diggpaginator import DiggPaginator
from judge.utils.opengraph import generate_opengraph
from judge.utils.tickets import filter_visible_tickets
from judge.utils.unicode import remove_accents
from judge.utils.views import TitleMixin, generic_message


def _vote_requirement():
    return _('You must solve at least %d problems before you can vote.') % settings.VNOJ_INTERACT_MIN_PROBLEM_COUNT


@login_required
def vote_blog(request, delta):
    if abs(delta) != 1:
        return HttpResponseBadRequest(_('Messing around, are we?'), content_type='text/plain')

    if request.method != 'POST':
        return HttpResponseForbidden()

    if 'id' not in request.POST or len(request.POST['id']) > 10:
        return HttpResponseBadRequest()

    if request.profile.is_new_user:
        return HttpResponseBadRequest(_vote_requirement(), content_type='text/plain')

    if request.profile.mute:
        suffix_msg = '' if request.profile.ban_reason is None else _(' Reason: ') + request.profile.ban_reason
        return HttpResponseBadRequest(_('Your account cannot vote.') + suffix_msg, content_type='text/plain')

    try:
        blog_id = int(request.POST['id'])
    except ValueError:
        return HttpResponseBadRequest()

    try:
        with transaction.atomic():
            # Serializing on the post row keeps both the per-user vote and the
            # aggregate score consistent without using LOCK TABLES, which
            # cannot commit inside Django TestCase's outer atomic block.
            blog = BlogPost.objects.select_for_update().get(id=blog_id)
            if not blog.can_see(request.user):
                return HttpResponseNotFound(_('Blog post not found.'), content_type='text/plain')

            if blog.authors.filter(id=request.profile.id).exists():
                return HttpResponseBadRequest(_('You cannot vote your own blog'), content_type='text/plain')

            vote, created = BlogVote.objects.get_or_create(
                blog_id=blog_id,
                voter=request.profile,
                defaults={'score': delta},
            )
            if created:
                score_delta = delta
            else:
                if vote.score == delta:
                    return HttpResponseBadRequest(_('You cannot vote twice.'), content_type='text/plain')
                score_delta = delta - vote.score
                vote.score = delta
                vote.save(update_fields=['score'])

            blog.vote(score_delta)
    except BlogPost.DoesNotExist:
        return HttpResponseNotFound(_('Blog post not found.'), content_type='text/plain')

    return JsonResponse({'score': blog.score, 'vote_score': vote.score})


def upvote_blog(request):
    return vote_blog(request, 1)


def downvote_blog(request):
    return vote_blog(request, -1)


class BlogPostMixin(object):
    model = BlogPost
    pk_url_kwarg = 'id'
    slug_url_kwarg = 'slug'

    def get_object(self, queryset=None):
        post = super(BlogPostMixin, self).get_object(queryset)
        if not post.is_editable_by(self.request.user):
            raise PermissionDenied()
        return post


class PostListBase(ListView):
    model = BlogPost
    paginate_by = 10
    context_object_name = 'posts'
    title = None

    def get_paginator(self, queryset, per_page, orphans=0,
                      allow_empty_first_page=True, **kwargs):
        return DiggPaginator(queryset, per_page, body=6, padding=2,
                             orphans=orphans, allow_empty_first_page=allow_empty_first_page, **kwargs)

    def get_queryset(self):
        queryset = BlogPost.objects.filter(
            visible=True, publish_on__lte=timezone.now(),
        ).prefetch_related(
            Prefetch('authors', queryset=Profile.objects.select_related('user', 'display_badge')),
        )
        if self.request.user.is_authenticated:
            profile = self.request.profile
            queryset = queryset.annotate(
                my_vote=FilteredRelation('votes', condition=Q(votes__voter_id=profile.id)),
            ).annotate(vote_score=Coalesce(F('my_vote__score'), Value(0)))
        return queryset

    def get_context_data(self, **kwargs):
        context = super(PostListBase, self).get_context_data(**kwargs)
        context['first_page_href'] = None
        context['title'] = self.title or _('Page %d of Posts') % context['page_obj'].number
        if self.request.user.is_authenticated and self.request.profile.is_new_user:
            context['vote_requirement'] = _vote_requirement()
        context['show_comments'] = not self.request.official_contest_mode or self.request.user.is_superuser
        context['post_comment_counts'] = {
            int(page[2:]): count for page, count in
            Comment.objects
                   .filter(page__in=['b:%d' % post.id for post in context['posts']], hidden=False)
                   .values_list('page').annotate(count=Count('page')).order_by()
        } if context['show_comments'] else {}
        return context


HOMEPAGE_CACHE_TTL = 300


def _get_or_set_cache(key, producer, timeout=HOMEPAGE_CACHE_TTL):
    data = cache.get(key)
    if data is None:
        data = producer()
        cache.set(key, data, timeout)
    return data


def _get_cached_homepage_stats():
    return _get_or_set_cache(
        'homepage:counts:v2',
        lambda: {
            'user_count': Profile.objects.count(),
            'contest_count': Contest.get_public_contests().count(),
            'problem_count': Problem.get_public_problems().count(),
            'submission_count': Submission.objects.count(),
        },
    )


def _get_cached_top_rated_users():
    limit = settings.VNOJ_HOMEPAGE_TOP_USERS_COUNT
    return _get_or_set_cache(
        f'homepage:top_rating:{limit}:v3',
        lambda: list(
            Profile.objects.order_by('-rating', 'id')
            .filter(rating__isnull=False, is_unlisted=False)
            .select_related('user', 'display_badge')
            .only('performance_points', 'display_rank', 'rating', 'username_display_override', 'mute',
                  'user__username', 'user__first_name', 'user__email',
                  'display_badge__mini', 'display_badge__name')[:limit],
        ),
    )


def _get_cached_top_contributors():
    limit = settings.VNOJ_HOMEPAGE_TOP_USERS_COUNT
    return _get_or_set_cache(
        f'homepage:top_contrib:{limit}:v2',
        lambda: list(
            Profile.objects.order_by('-contribution_points', 'id')
            .filter(contribution_points__gt=0, is_unlisted=False)
            .select_related('user', 'display_badge')
            .only('contribution_points', 'display_rank', 'rating', 'username_display_override', 'mute',
                  'user__username', 'user__first_name', 'user__email',
                  'display_badge__mini', 'display_badge__name')[:limit],
        ),
    )


def _home_schedule(user):
    now = timezone.now()
    contests = Contest.get_visible_contests(user).filter(is_visible=True, end_time__gt=now).only(
        'key', 'name', 'start_time', 'end_time',
    )
    # Even on a busy day keep the next start in view.
    current = list(contests.filter(start_time__lte=now).order_by('end_time', 'id')[:4])
    upcoming = list(contests.filter(start_time__gt=now).order_by('start_time', 'id')[:max(1, 4 - len(current))])
    return {
        'today': timezone.localdate(now),
        'current_contests': current[:4 - len(upcoming)],
        'future_contests': upcoming,
    }


class PostList(PostListBase):
    template_name = 'blog/list.html'
    show_all_blogs = False
    tab = 'home'

    def get_queryset(self):
        queryset = super(PostList, self).get_queryset()

        queryset = queryset.filter(organization=None)

        if 'show_all_blogs' in self.request.GET:
            self.show_all_blogs = self.request.session['show_all_blogs'] = self.request.GET['show_all_blogs'] == 'true'
        else:
            self.show_all_blogs = self.request.session.get('show_all_blogs', False)

        if self.show_all_blogs:
            self.tab = 'blog_list'
            queryset = queryset.order_by('-publish_on', '-id')
        else:
            queryset = queryset.filter(global_post=True).order_by('-sticky', '-publish_on', '-id')

        return queryset

    def get_context_data(self, **kwargs):
        context = super(PostList, self).get_context_data(**kwargs)
        context['home_feed'] = home_feed = self.template_name == 'home.html'
        feed = reverse('home' if home_feed else 'blog_post_list')
        context['newsfeed_link'] = f'{feed}?show_all_blogs=false'
        context['all_blogs_link'] = f'{feed}?show_all_blogs=true'

        context['show_all_blogs'] = self.show_all_blogs

        context['page_prefix'] = reverse('blog_post_list')
        context['page_suffix'] = '?show_all_blogs=' + str(self.show_all_blogs).lower()
        context['first_page_href'] = context['page_prefix'] + context['page_suffix']
        if context['show_comments']:
            context['comments'] = Comment.most_recent(self.request.user, 10)

        if home_feed:
            has_header = self.request.misc_config['home_page_top']
            if not self.request.in_contest:
                context.update(_home_schedule(self.request.user))
            if has_header or not self.request.in_contest:
                context.update(_get_cached_homepage_stats())
            if has_header:
                context['language_count'] = _get_or_set_cache('homepage:languages', Language.objects.count)

        context['top_rated_users'] = self.get_top_rated_users()
        context['top_contrib'] = self.get_top_contributors()

        if self.request.user.is_authenticated:
            context['own_open_tickets'] = (
                Ticket.objects.filter(user=self.request.profile, is_open=True).order_by('-id')
                              .prefetch_related('linked_item').select_related('user__user', 'user__display_badge')[:10]
            )
        else:
            context['own_open_tickets'] = []

        # Superusers better be staffs, not the spell-casting kind either.
        if self.request.user.is_staff:
            tickets = (Ticket.objects.order_by('-id').filter(is_open=True).prefetch_related('linked_item')
                             .select_related('user__user', 'user__display_badge'))
            context['open_tickets'] = filter_visible_tickets(tickets, self.request.user)[:10]
        else:
            context['open_tickets'] = []

        context['tab'] = self.tab
        context['left_align_tabs'] = True

        return context

    def get_top_rated_users(self):
        return _get_cached_top_rated_users()

    def get_top_contributors(self):
        return _get_cached_top_contributors()


class PostView(TitleMixin, CommentedDetailView):
    model = BlogPost
    pk_url_kwarg = 'id'
    context_object_name = 'post'
    template_name = 'blog/content.html'

    def get_title(self):
        return self.object.title

    def get_comment_page(self):
        return 'b:%s' % self.object.id

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.user.is_authenticated:
            profile = self.request.profile
            queryset = queryset.annotate(
                my_vote=FilteredRelation('votes', condition=Q(votes__voter_id=profile.id)),
            ).annotate(vote_score=Coalesce(F('my_vote__score'), Value(0)))
        return queryset

    def get_context_data(self, **kwargs):
        context = super(PostView, self).get_context_data(**kwargs)

        if self.request.user.is_authenticated and self.request.profile.is_new_user:
            context['vote_requirement'] = _vote_requirement()
        metadata = generate_opengraph('generated-meta-blog:%d' % self.object.id,
                                      self.object.summary or self.object.content, 'blog')
        context['meta_description'] = metadata[0]
        context['og_image'] = self.object.og_image or metadata[1]

        return context

    def get_object(self, queryset=None):
        post = super(PostView, self).get_object(queryset)
        if not post.can_see(self.request.user):
            raise Http404()
        return post


class BlogPostCreate(TitleMixin, CreateView):
    template_name = 'blog/edit.html'
    model = BlogPost
    form_class = BlogPostForm
    context_object_name = 'post'

    def get_title(self):
        return _('Creating new blog post')

    def get_content_title(self):
        return _('Creating new blog post')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        with revisions.create_revision(atomic=True):
            post = form.save()
            post.slug = remove_accents(self.request.user.username.lower())
            if not post.publish_on:
                post.publish_on = timezone.now()
            post.authors.add(self.request.user.profile)
            post.save()

            revisions.set_comment(_('Created on site'))
            revisions.set_user(self.request.user)

        on_new_blogpost.delay(post.id)

        return HttpResponseRedirect(post.get_absolute_url())

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            raise PermissionDenied()
        # hasattr(self, 'organization') -> admin org
        if (request.official_contest_mode or
                request.user.profile.problem_count < settings.VNOJ_BLOG_MIN_PROBLEM_COUNT) and \
                not request.user.is_superuser and not hasattr(self, 'organization'):
            return generic_message(request, _('Permission denied'),
                                   _('You cannot create blog post.\n'
                                     'Note: You need to solve at least %d problems to create new blog post.')
                                   % settings.VNOJ_BLOG_MIN_PROBLEM_COUNT, status=403)
        return super().dispatch(request, *args, **kwargs)


class BlogPostEdit(BlogPostMixin, TitleMixin, UpdateView):
    template_name = 'blog/edit.html'
    model = BlogPost
    form_class = BlogPostForm
    context_object_name = 'post'

    def get_title(self):
        return _('Updating blog post')

    def get_content_title(self):
        return _('Updating blog post')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['edit'] = True
        context['delete'] = self.request.user.has_perm('judge.delete_blogpost')
        return context

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        with revisions.create_revision(atomic=True):
            revisions.set_comment(_('Edited from site'))
            revisions.set_user(self.request.user)
            return super(BlogPostEdit, self).form_valid(form)

    def dispatch(self, request, *args, **kwargs):
        if request.official_contest_mode and not request.user.is_superuser:
            return generic_message(request, _('Permission denied'),
                                   _('You cannot edit blog post.'), status=403)
        return super().dispatch(request, *args, **kwargs)


class BlogPostDelete(BlogPostMixin, SingleObjectMixin, View):
    def dispatch(self, request, *args, **kwargs):
        if request.method != 'POST':
            return HttpResponseForbidden()

        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        if not request.user.has_perm('judge.delete_blogpost'):
            raise PermissionDenied()

        post = self.get_object()
        authors = list(post.authors.all())
        post.delete()
        for author in authors:
            author.calculate_contribution_points()
        return HttpResponseRedirect('/')
