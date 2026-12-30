from datetime import datetime, timedelta
from unittest.mock import patch

import pytz
from django.core.cache import cache
from django.db import connection
from django.db.models.functions import TruncDate
from django.templatetags.static import static
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from lxml.html import fromstring

from judge.jinja2.reference import link_user
from judge.models import Badge, Contest, Language, Profile, Rating, Submission
from judge.models.tests.util import create_contest, create_contest_participation, create_problem, create_user
from judge.utils.local_dates import local_day_bounds


@override_settings(DEFAULT_USER_TIME_ZONE='UTC')
class ProfileActivityTestCase(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.user = create_user('solver')
        cls.viewer = create_user('reader')
        cls.admin = create_user('admin', is_superuser=True, is_staff=True)
        cls.problem = create_problem('visible', is_public=True)
        cls.language = Language.objects.get(key='CPP17')
        cls.url = reverse('user_page', args=[cls.user.username])
        cls.history = reverse('all_user_submissions', args=[cls.user.username])
        cls.day = datetime(2024, 2, 29, 12, tzinfo=timezone.utc)

    def setUp(self):
        cache.clear()

    def test_badges_resolve_only_the_original_site_logo_on_the_current_host(self):
        mini = 'https://sqrtoj.edu.vn/static/icons/logo.svg'
        external = 'https://example.org/static/icons/logo.svg?a=1&b=2'
        badge = Badge.objects.create(name='Admins "<team>"', mini=mini)
        profile = self.user.profile
        profile.badges.add(badge)
        profile.display_badge = badge
        profile.save(update_fields=['display_badge'])
        image, = fromstring(link_user(profile)).xpath('./img')
        self.assertEqual(image.get('src'), static('icons/logo.svg'))
        self.assertEqual(image.get('alt'), badge.name)
        self.assertEqual(image.get('title'), badge.name)
        for url, expected in [('', static('icons/logo.svg')), (external, external)]:
            badge.full_size = url
            badge.save(update_fields=['full_size'])
            page = fromstring(self.client.get(self.url).content)
            self.assertEqual(page.xpath('//figure[@class="profile-badge"]/img/@src'), [expected])
        badge.mini = external
        self.assertEqual(fromstring(link_user(profile)).xpath('./img/@src'), [external])
        badge.mini = ''
        self.assertFalse(fromstring(link_user(profile)).xpath('./img'))

    def attempt(self, problem=None, contest=None, date=None):
        attempt = Submission.objects.create(
            problem=problem or self.problem, user=self.user.profile, language=self.language, contest_object=contest,
        )
        Submission.objects.filter(pk=attempt.pk).update(date=date or self.day)
        return attempt.pk

    def rating(self, key, score=1600, **options):
        defaults = {'is_visible': True, 'end_time': timezone.now() - timedelta(days=1)}
        contest = create_contest(key, **{**defaults, **options})
        entry = create_contest_participation(contest, self.user.profile)
        Rating.objects.create(user=self.user.profile, contest=contest, participation=entry, rank=2,
                              rating=score, mean=score, performance=score, last_rated=contest.end_time)
        return contest

    def check_history(self, date, expected):
        profile = self.client.get(self.url)
        self.assertEqual(profile.status_code, 200)
        data = profile.context_data['submission_data']
        self.assertEqual(data.get(date, 0), len(expected))
        history = self.client.get(self.history, {'date': date})
        self.assertCountEqual([record.pk for record in history.context_data['submissions']], expected)
        self.assertEqual(history.context_data['results']['total'], len(expected))
        return profile

    def test_activity_never_shares_hidden_problems_or_contests_between_viewers(self):
        visible = self.attempt()
        private = self.attempt(problem=create_problem('private', is_public=False))
        contest = create_contest('closed', is_visible=True, scoreboard_visibility=Contest.SCOREBOARD_HIDDEN)
        hidden = self.attempt(contest=contest)
        frozen = self.attempt(contest=create_contest('frozen', is_visible=True, format_name='icpc',
                                                     end_time=timezone.now() - timedelta(days=1),
                                                     frozen_last_minutes=10))
        day = '2024-02-29'
        self.client.force_login(self.admin)
        self.check_history(day, [visible, private, hidden, frozen])
        self.client.logout()
        profile = self.check_history(day, [visible])
        self.assertContains(profile, 'id="activity-lookup" action="%s"' % self.history)
        doc = fromstring(profile.content)
        self.assertIsNone(doc.get_element_by_id('activity-lookup').get('hidden'))
        self.assertEqual(doc.xpath('//*[@data-activity-view]/@data-activity-view'), ['list', 'grid'])
        self.assertEqual(doc.xpath('//*[@id="activity-days"]//a/@href'), [])
        self.assertEqual(profile.context_data['submission_metadata']['min_year'], 2024)
        self.client.force_login(self.user)
        self.check_history(day, [visible, hidden, frozen])
        self.client.force_login(self.viewer)
        self.check_history(day, [visible])
        contest.authors.add(self.viewer.profile)
        self.check_history(day, [visible, hidden])

    def test_participant_activity_is_limited_to_current_contest_and_visibility(self):
        current = create_contest('current', is_visible=True)
        self.viewer.profile.current_contest = create_contest_participation(current, self.viewer.profile)
        self.viewer.profile.save(update_fields=['current_contest'])
        self.client.force_login(self.viewer)
        self.attempt()
        inside = self.attempt(contest=current)
        self.check_history('2024-02-29', [])
        current.show_submission_list = True
        current.save(update_fields=['show_submission_list'])
        self.check_history('2024-02-29', [inside])

    def test_calendar_uses_viewer_time_zone_even_when_mysql_zone_tables_are_missing(self):
        self.viewer.profile.timezone = 'America/Toronto'
        self.viewer.profile.save(update_fields=['timezone'])
        self.client.force_login(self.viewer)
        before = self.attempt(date=datetime(2025, 6, 30, 3, 59, 59, tzinfo=timezone.utc))
        after = self.attempt(date=datetime(2025, 6, 30, 4, 30, tzinfo=timezone.utc))
        for tables in (connection.features.has_zoneinfo_database, False):
            with patch.object(connection.features, 'has_zoneinfo_database', tables):
                self.check_history('2025-06-29', [before])
                self.check_history('2025-06-30', [after])
        self.client.logout()
        self.check_history('2025-06-30', [before, after])

    def test_repeated_midnight_and_missing_midnight_resolve_to_the_first_instant(self):
        with timezone.override(pytz.timezone('America/Havana')):
            spring, following = local_day_bounds('2025-03-09')
            self.assertEqual(spring.astimezone(timezone.utc).hour, 5)
            self.assertEqual(following - spring, timedelta(hours=23))
            autumn, following = local_day_bounds('2025-11-02')
            self.assertEqual(autumn.astimezone(timezone.utc).hour, 4)
            self.assertEqual(following - autumn, timedelta(hours=25))

    def test_missing_database_zone_preserves_days_and_visibility(self):
        self.viewer.profile.timezone = 'America/Toronto'
        self.viewer.profile.save(update_fields=['timezone'])
        self.client.force_login(self.viewer)
        midnight = datetime(2025, 6, 30, 4, tzinfo=timezone.utc)
        previous = self.attempt(date=midnight - timedelta(microseconds=1))
        first = self.attempt(date=midnight)
        self.attempt(problem=create_problem('private', is_public=False), date=midnight)
        with patch.object(connection.features, 'has_zoneinfo_database', True), \
                patch.object(TruncDate, 'get_tzname', return_value='Missing/City'):
            self.check_history('2025-06-29', [previous])
            self.check_history('2025-06-30', [first])

    def test_incorrect_database_day_rebuilds_all_groups_once(self):
        self.viewer.profile.timezone = 'America/Toronto'
        self.viewer.profile.save(update_fields=['timezone'])
        self.client.force_login(self.viewer)
        early = self.attempt(date=datetime(1960, 6, 30, 1, tzinfo=timezone.utc))
        late = self.attempt(date=datetime(1960, 6, 30, 19, tzinfo=timezone.utc))
        today = self.attempt()
        self.check_history('1960-06-29', [early])
        self.check_history('1960-06-30', [late])
        self.check_history('2024-02-29', [today])

    def test_current_rating_and_rank_do_not_depend_on_the_last_visible_event(self):
        Profile.objects.filter(user=self.user).update(rating=1832)
        Profile.objects.filter(user=self.viewer).update(rating=1900)
        Profile.objects.filter(user=self.admin).update(rating=2200, is_unlisted=True)
        self.rating('earlier', 1580, end_time=timezone.now() - timedelta(days=2))
        self.rating('recent', 1600)
        self.rating('secret', 1700, is_private=True)
        response = self.client.get(self.url)
        self.assertEqual(response.context_data['rating_rank'], 2)
        document = fromstring(response.content)
        overview, = document.xpath('//dl[contains(@class, "profile-overview")]')
        self.assertIn('1832', overview.text_content())
        self.assertIn('#2', overview.text_content())
        self.assertNotIn('1600', overview.text_content())
        ranking, = overview.xpath('.//a/@href')
        self.assertRedirects(self.client.get(ranking), reverse('user_list') + '#user-solver',
                             fetch_redirect_response=False)
        self.assertContains(response, '+20')
        self.assertNotContains(response, '/contest/secret/')
        self.assertContains(response, '/contest/recent/ranking/#!solver')

    def test_zero_unrated_and_unlisted_profiles(self):
        Profile.objects.filter(user=self.user).update(rating=0)
        response = self.client.get(self.url)
        self.assertEqual(response.context_data['rating_rank'], 1)
        self.assertEqual(response.context_data['ratings'], [])
        self.assertEqual(response.context_data['submission_data'], {})
        self.assertNotContains(response, 'id="rating-chart"')
        self.assertContains(response, 'class="profile-empty-state"')
        self.assertContains(response, 'No submissions yet')
        self.assertContains(response, reverse('problem_list'))
        Profile.objects.filter(user=self.user).update(is_unlisted=True)
        response = self.client.get(self.url)
        self.assertNotIn('rank', response.context_data)
        self.assertNotIn('rating_rank', response.context_data)
        Profile.objects.filter(user=self.user).update(rating=None, is_unlisted=False)
        self.assertNotIn('rating_rank', self.client.get(self.url).context_data)

    def test_rating_links_match_scoreboard_permissions_including_freeze_and_delegation(self):
        self.rating('public')
        self.rating('private', is_private=True)
        self.rating('hidden', scoreboard_visibility=Contest.SCOREBOARD_HIDDEN)
        self.rating('delegated', scoreboard_visibility=Contest.SCOREBOARD_HIDDEN, view_contest_scoreboard=['reader'])
        self.rating('edited', scoreboard_visibility=Contest.SCOREBOARD_HIDDEN, authors=['reader'])
        self.rating('frozen', format_name='icpc', frozen_last_minutes=10)
        self.rating('frozeneditor', format_name='icpc', frozen_last_minutes=10, curators=['reader'])
        active = self.rating('active', scoreboard_visibility=Contest.SCOREBOARD_AFTER_PARTICIPATION,
                             end_time=timezone.now() + timedelta(days=1), time_limit=timedelta(hours=1))
        create_contest_participation(active, self.viewer.profile, real_start=timezone.now() - timedelta(hours=2))
        self.assertEqual([r.contest.key for r in self.client.get(self.url).context_data['ratings']], ['public'])
        self.client.force_login(self.viewer)
        rows = self.client.get(self.url).context_data['ratings']
        expected = ['public', 'delegated', 'edited', 'frozeneditor', 'active']
        self.assertCountEqual([result.contest.key for result in rows], expected)
        self.client.force_login(self.admin)
        self.assertEqual(len(self.client.get(self.url).context_data['ratings']), 8)

    def test_more_restricted_ratings_and_attempts_do_not_add_queries_per_entry(self):
        self.client.force_login(self.viewer)
        self.attempt(contest=self.rating('first', scoreboard_visibility=Contest.SCOREBOARD_HIDDEN))
        self.client.get(self.url)
        with CaptureQueriesContext(connection) as baseline:
            self.client.get(self.url)
        for index in range(8):
            self.attempt(contest=self.rating('event%d' % index, scoreboard_visibility=Contest.SCOREBOARD_HIDDEN))
        with self.assertNumQueries(len(baseline)):
            response = self.client.get(self.url)
        self.assertEqual(response.context_data['ratings'], [])
        self.assertEqual(response.context_data['submission_data'], {})
