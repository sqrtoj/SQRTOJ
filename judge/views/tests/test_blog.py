from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from judge.jinja2.gravatar import gravatar
from judge.models import Language, Submission
from judge.models.tests.util import create_contest, create_contest_participation, create_problem, create_user
from judge.utils.problems import last_unfinished_problem
from judge.views.blog import _get_cached_top_contributors, _get_cached_top_rated_users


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


class HomepagePracticeTestCase(TestCase):
    fixtures = ['language_all.json']

    def setUp(self):
        self.user = create_user('learner')
        self.client.force_login(self.user)

    def attempt(self, problem, user=None, points=0, result='WA'):
        Submission.objects.create(user=(user or self.user).profile, problem=problem, language=Language.get_python3(),
                                  result=result, case_points=points, case_total=2)

    def test_resume_latest_visible_unfinished_problem(self):
        self.attempt(create_problem('older', is_public=True))
        partial = create_problem('partial', is_public=True)
        self.attempt(partial, result='AC', points=1)
        self.attempt(create_problem('done', is_public=True), result='AC', points=2)
        self.attempt(create_problem('withdrawn', is_public=False))
        self.attempt(create_problem('other', is_public=True), user=create_user('classmate'))

        self.user.get_all_permissions()
        with self.assertNumQueries(1):
            self.assertEqual(last_unfinished_problem(self.user, 'en')['code'], partial.code)
        self.assertContains(self.client.get(reverse('home')), 'href="/problem/partial"')
        self.assertNotContains(self.client.get(reverse('blog_post_list')), 'Continue solving')

    def test_active_contest_takes_precedence(self):
        self.attempt(create_problem('practice', is_public=True))
        contest = create_contest('active', is_visible=True)
        profile = self.user.profile
        profile.current_contest = create_contest_participation(contest, profile)
        profile.save(update_fields=['current_contest'])
        page = self.client.get(reverse('home'))
        self.assertContains(page, 'Return to contest')
        self.assertNotContains(page, 'Continue solving')

    def test_empty_history_and_guest(self):
        for signed_in in (True, False):
            if not signed_in:
                self.client.logout()
            page = self.client.get(reverse('home'))
            self.assertContains(page, 'Solve problems')
            self.assertNotContains(page, 'Continue solving')
