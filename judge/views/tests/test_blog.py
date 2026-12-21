from datetime import timedelta
from unittest.mock import call, patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.jinja2.gravatar import gravatar
from judge.models import Comment, ContestParticipation, Language, MiscConfig, Submission
from judge.models.tests.util import (create_blogpost, create_contest, create_contest_participation, create_problem,
                                     create_user)
from judge.views.blog import _get_cached_homepage_stats, _get_cached_top_contributors, _get_cached_top_rated_users


@override_settings(
    CACHES={
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'homepage-leaderboard-tests',
        },
    },
    VNOJ_HOMEPAGE_TOP_USERS_COUNT=5,
)
class HomepageLeaderboardTestCase(TestCase):
    fixtures = ['language_all.json']

    def setUp(self):
        cache.clear()
        for index in range(5):
            user = create_user(
                username='leaderboard%d' % index,
                email='leaderboard%d@example.com' % index,
            )
            profile = user.profile
            profile.rating = 2000 - index
            profile.contribution_points = 100 - index
            profile.mute = index % 2 == 0
            profile.save(update_fields=['rating', 'contribution_points', 'mute'])

    def assert_gravatars_do_not_fetch_deferred_fields(self, producer):
        with self.assertNumQueries(1):
            profiles = producer()

        with self.assertNumQueries(0):
            for profile in profiles:
                gravatar(profile, 40)

        with self.assertNumQueries(0):
            producer()

    def test_top_rated_users_include_gravatar_fields(self):
        self.assert_gravatars_do_not_fetch_deferred_fields(_get_cached_top_rated_users)

    def test_top_contributors_include_gravatar_fields(self):
        self.assert_gravatars_do_not_fetch_deferred_fields(_get_cached_top_contributors)


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class HomepageFeedTestCase(TestCase):
    fixtures = ['language_all.json']

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    @patch('judge.views.blog.Problem.get_public_problems')
    def test_home_counts_public_tasks_once_without_fetching_a_practice_list(self, problems):
        problems.return_value.count.return_value = 0
        for username in (None, 'member'):
            if username:
                self.client.force_login(create_user(username))
            page = self.client.get('/')
            self.assertContains(page, 'class="home-search"', count=1)
            self.assertContains(page, 'action="%s"' % reverse('problem_list'))
            self.assertContains(page, 'action="%s"' % reverse('user_ranking_redirect'))
            self.assertContains(page, 'id="handle"', count=1)
            self.assertContains(page, 'aria-describedby="search-feedback"', count=1)
            self.assertContains(page, 'role="status" id="search-feedback"', count=1)
            self.assertNotContains(page, 'practice-table')
            self.assertNotIn('recent_problems', page.context_data)
            self.assertContains(page, 'id="community-title"', count=1)
            self.assertContains(page, 'id="schedule-title"', count=1)
        self.assertEqual(problems.mock_calls, [call(), call().count()])

    def test_totals_count_rows_with_gaps_and_only_public_problems(self):
        task = create_problem('public', is_public=True)
        create_problem('hidden', is_public=False)
        create_problem('orgonly', is_public=True, is_organization_private=True)
        solver = create_user('solver')
        for number in (8, 14):
            Submission.objects.create(pk=number, problem=task, user=solver.profile, language=Language.objects.first())
        page = self.client.get('/', HTTP_ACCEPT_LANGUAGE='en')
        for route, total in [('user_list', 1), ('problem_list', 1), ('all_submissions', 2)]:
            self.assertContains(page, 'href="%s"><strong>%d</strong>' % (reverse(route), total))
        with self.assertNumQueries(0):
            self.assertEqual(_get_cached_homepage_stats()['submission_count'], 2)

    def test_one_navigation_and_only_personal_links_the_user_can_open(self):
        guest = self.client.get('/')
        self.assertContains(guest, '<details id="nav-directory">', count=1)
        self.assertNotContains(guest, 'class="home-profile"')
        self.assertNotContains(guest, 'id="user-menu"')
        for name, permissions in [('solver', []), ('setter', ['add_problem']), ('author', ['suggest_new_problem'])]:
            user = create_user(name, user_permissions=permissions)
            self.client.force_login(user)
            home = self.client.get('/', HTTP_ACCEPT_LANGUAGE='en')
            self.assertContains(home, 'class="home-profile"', count=1)
            self.assertContains(home, 'Unrated')
            self.assertContains(home, 'href="%s?progress=solved"' % reverse('problem_list'))
            self.assertContains(home, 'href="%s?progress=attempted"' % reverse('problem_list'))
            self.assertContains(home, 'href="%s"' % reverse('user_blog', args=[name]))
            self.assertContains(home, 'href="%s"' % reverse('all_user_submissions', args=[name]))
            for page in (home, self.client.get(reverse('user_list'))):
                self.assertContains(page, 'id="navigation"', count=1)
                self.assertContains(page, '<details id="nav-directory">', count=1)
                self.assertContains(page, 'id="nav-list"', count=1)
                self.assertContains(page, 'class="site-brand"', count=1)
                self.assertContains(page, 'id="user-links"', count=1)
                self.assertContains(page, 'aria-controls="nav-more"', count=1)
                self.assertContains(page, 'href="%s"' % reverse('problem_create'), count=int(name == 'setter'))
                self.assertContains(page, 'href="%s"' % reverse('problem_suggest'), count=int(name == 'author'))
                self.assertNotContains(page, 'href="%s"' % reverse('admin:index'))

    def test_zero_rating_and_zero_site_totals_are_not_missing(self):
        page = self.client.get('/')
        self.assertContains(page, '<strong>0</strong>', count=3)
        user = create_user('newcomer')
        user.profile.rating = 0
        user.profile.save(update_fields=['rating'])
        self.client.force_login(user)
        page = self.client.get('/', HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(page, 'href="%s?progress=solved"><strong>0</strong>' % reverse('problem_list'))
        self.assertNotContains(page, 'Unrated')
        for name in ('user_ranking_redirect', 'user_contributor_redirect'):
            self.assertContains(page, 'href="%s?handle=newcomer"><strong>0</strong>' % reverse(name))
        user.profile.is_unlisted = True
        user.profile.save(update_fields=['is_unlisted'])
        self.assertNotContains(self.client.get('/'), '?handle=newcomer')

    def test_configured_header_keeps_counts(self):
        create_problem('public', is_public=True)
        create_problem('hidden', is_public=False)
        create_problem('orgonly', is_public=True, is_organization_private=True)
        MiscConfig.objects.create(key='home_page_top', value='Public tasks {{ problem_count }}')
        page = self.client.get('/')
        self.assertContains(page, 'Public tasks 1')
        self.assertNotContains(page, 'class="home-masthead"')
        self.assertContains(page, 'id="navigation"', count=1)

    def test_full_feed_and_paging_keep_selected_tab(self):
        published = timezone.now() - timedelta(days=1)
        posts = [create_blogpost('story%d' % number, visible=True, publish_on=published, content='Body %d' % number)
                 for number in range(11)]
        personal = create_blogpost('personal', visible=True, global_post=False, publish_on=published)
        for tab, order in [('false', posts[::-1]), ('true', [personal] + posts[::-1])]:
            with self.subTest(tab=tab):
                page = self.client.get('/', {'show_all_blogs': tab})
                self.assertEqual(list(page.context_data['posts']), order[:10])
                self.assertContains(page, 'class="post-preview"', count=10)
                self.assertNotContains(page, 'class="post-preview" hidden')
                self.assertContains(page, 'Body 5')
                next_page = reverse('blog_post_list', args=[2]) + '?show_all_blogs=' + tab
                self.assertContains(page, 'href="%s"' % next_page)
                self.client.get('/', {'show_all_blogs': 'false' if tab == 'true' else 'true'})
                archive = self.client.get(next_page)
                self.assertEqual(list(archive.context_data['posts']), order[10:])
                self.assertContains(archive, 'href="/posts/?show_all_blogs=%s"' % tab)

    def test_localized_spoiler_caches_refresh_on_save(self):
        post = create_blogpost('hint', visible=True, content='>! Original')
        for hint in ('Original', 'Revised'):
            if hint == 'Revised':
                post.content = '>! Revised'
                post.save(update_fields=['content'])
            for language, title in [('vi', 'Nội dung ẩn'), ('en', 'Hidden content')]:
                for url in ('/', post.get_absolute_url()):
                    with self.subTest(hint=hint, language=language, url=url):
                        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE=language)
                        self.assertContains(response, '<summary>%s</summary>' % title)
                        self.assertContains(response, hint)
                        if hint == 'Revised':
                            self.assertNotContains(response, '>Original<')

    def test_schedule_keeps_next_start_and_respects_visibility(self):
        now = timezone.now()
        for hours in (7, 4, 5, 2, 3):
            create_contest('round%d' % hours, is_visible=True, end_time=now + timedelta(hours=hours))
        for days in (4, 2):
            create_contest('next%d' % days, is_visible=True, start_time=now + timedelta(days=days))
        create_contest('secret', is_private=True, is_visible=True, end_time=now + timedelta(hours=1))
        create_contest('hidden', is_visible=False, end_time=now + timedelta(minutes=20))
        response = self.client.get('/')
        self.assertEqual([c.key for c in response.context_data['current_contests']], ['round2', 'round3', 'round4'])
        self.assertEqual([c.key for c in response.context_data['future_contests']], ['next2'])
        self.assertNotContains(response, '/contest/secret')
        self.assertNotContains(response, '/contest/hidden')
        self.assertContains(response, reverse('contest_ical'))

    def test_empty_and_single_item_lists(self):
        empty = self.client.get('/', HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(empty, 'No upcoming contests.')
        self.assertContains(empty, 'No posts here yet.')
        self.assertContains(empty, 'class="home-masthead"', count=1)
        story = create_blogpost('first', visible=True, content='A complete article')
        page = self.client.get('/')
        self.assertContains(page, story.get_absolute_url())
        self.assertContains(page, 'A complete article')
        self.assertNotContains(page, 'class="pagination"')

    @patch('judge.views.blog._home_schedule')
    def test_participant_and_archive_do_not_fetch_schedule(self, schedule):
        user = create_user('member')
        contest = create_contest('round', is_visible=True)
        participation = create_contest_participation(contest, user.profile)
        user.profile.current_contest = participation
        user.profile.save(update_fields=['current_contest'])
        self.client.force_login(user)
        own = reverse('contest_all_user_submissions', args=[contest.key, user.username])
        for kind in (ContestParticipation.LIVE, ContestParticipation.SPECTATE, 1):
            participation.virtual = kind
            participation.save(update_fields=['virtual'])
            response = self.client.get('/')
            self.assertNotContains(response, 'class="home-search"')
            self.assertNotContains(response, 'class="home-profile"')
            self.assertNotContains(response, 'home-masthead')
            self.assertContains(response, reverse('contest_view', args=[contest.key]))
            if kind == ContestParticipation.SPECTATE:
                self.assertNotContains(response, own)
            else:
                self.assertContains(response, own)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('blog_post_list')).status_code, 200)
        schedule.assert_not_called()

    def test_featured_news_excludes_drafts_and_private_posts(self):
        create_blogpost('featured', visible=True, sticky=True, summary='Read **this**', content='Full article')
        create_blogpost('unpublished', visible=True, publish_on=timezone.now() + timedelta(days=1))
        draft = create_blogpost('draft', visible=False)
        create_blogpost('personal', visible=True, global_post=False)
        response = self.client.get('/')
        self.assertContains(response, 'Read <strong>this</strong>')
        self.assertContains(response, 'class="home-masthead"', count=1)
        self.assertNotContains(response, 'masthead-480.webp')
        self.assertContains(response, 'class="site-totals"', count=1)
        self.assertNotContains(response, 'Full article')
        self.assertNotContains(response, 'unpublished')
        self.assertNotContains(response, draft.get_absolute_url())
        self.assertNotContains(response, 'personal')
        blogs = self.client.get('/', {'show_all_blogs': 'true'})
        self.assertContains(blogs, 'personal')
        self.assertContains(blogs, 'class="home-masthead"', count=1)
        self.assertNotContains(self.client.get(reverse('blog_post_list')), 'home-masthead')

    @patch('judge.signals.on_new_comment.delay')
    def test_post_actions_stay_in_the_heading_across_short_and_full_feeds(self, notify):
        author = create_user('writer', is_staff=True)
        post = create_blogpost('notice', visible=True, authors=['writer'], content='Article', summary='Summary')
        path = post.get_absolute_url()
        page = 'b:%d' % post.pk
        for hidden in (False, True):
            Comment.objects.create(author=author.profile, page=page, hidden=hidden, body='Response')
        for url in ('/', '/?show_all_blogs=true', reverse('blog_post_list'),
                    reverse('user_blog', args=[author.username]), path):
            with self.subTest(url=url):
                response = self.client.get(url, HTTP_ACCEPT_LANGUAGE='en')
                self.assertEqual(response.status_code, 200)
                article = response.content.decode().split('id="post-%d"' % post.pk, 1)[1]
                heading, body = article.split('</header>', 1)
                self.assertIn('class="blog-vote"', heading)
                self.assertNotIn('class="blog-vote"', body)
                self.assertIn('<span class="comment-label">Comments</span> <span data-count>1</span>', heading)
                self.assertEqual(heading.count('data-count'), 1)
                self.assertIn('href="%s#comments"' % ('' if url == path else path), heading)
                self.assertEqual(heading.count('title="Please log in to vote"'), 2)
                self.assertEqual(heading.count('%%23post-%d' % post.pk), 2)
        self.client.force_login(author)
        response = self.client.get('/', HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(response, 'class="home-profile"', count=1)
        self.assertContains(response, 'disabled title="You cannot vote your own blog"', count=2)
        self.assertContains(response, 'class="post-comments"', count=1)

    @override_settings(VNOJ_OFFICIAL_CONTEST_MODE=True)
    @patch('judge.views.blog.Comment.most_recent')
    def test_official_contest_does_not_link_to_hidden_discussions(self, recent):
        post = create_blogpost('official', visible=True, content='Contest')
        for url in ('/', post.get_absolute_url()):
            response = self.client.get(url)
            self.assertNotContains(response, 'class="post-comments"')
            self.assertNotContains(response, 'id="comments"')
        recent.assert_not_called()

    @override_settings(VNOJ_INTERACT_MIN_PROBLEM_COUNT=2)
    def test_voting_controls_match_permissions_on_feed_and_article(self):
        author = create_user('author', is_staff=True)
        reader = create_user('reader', is_staff=True)
        beginner = create_user('beginner')
        post = create_blogpost('announcement', visible=True, authors=['author'], content='Details')
        muted = create_user('muted', is_staff=True)
        muted.profile.mute = True
        muted.profile.save(update_fields=['mute'])
        for user in (None, author, reader, beginner, muted):
            if user:
                self.client.force_login(user)
            for path in ('/', post.get_absolute_url()):
                with self.subTest(user=user, path=path):
                    page = self.client.get(path)
                    self.assertContains(page, 'class="blog-vote"', count=1)
                    self.assertContains(page, 'class="post-score"', count=1)
                    self.assertContains(page, 'class="post-comments"', count=1)
                    self.assertContains(page, 'data-vote="%s"' % reverse('blog_upvote'), count=int(user == reader))
                    self.assertContains(page, 'data-vote="%s"' % reverse('blog_downvote'), count=int(user == reader))
            if user:
                allowed = user == reader
                vote = self.client.post(reverse('blog_upvote'), {'id': post.id})
                self.assertEqual(vote.status_code, 200 if allowed else 400)
                if allowed:
                    self.assertEqual(vote.json(), {'vote_score': 1, 'score': 1})
                    other = self.client.post(reverse('blog_downvote'), {'id': post.id})
                    self.assertEqual(other.json(), {'vote_score': -1, 'score': -1})
                    self.assertEqual(self.client.post(reverse('blog_downvote'), {'id': post.id}).status_code, 400)
        post.refresh_from_db()
        self.assertEqual(post.score, -1)
