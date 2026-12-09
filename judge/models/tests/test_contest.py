from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from lxml import html

from judge.models import CombinedContestRanking, Contest, ContestParticipation, ContestSubmission, ContestTag, \
    Language, Submission
from judge.models.contest import MinValueOrNoneValidator
from judge.models.tests.util import CommonDataMixin, create_contest, create_contest_participation, \
    create_contest_problem, create_problem, create_solution, create_user
from judge.views.api.api_v2 import APIContestDetail
from judge.views.contests import CombinedContestRankingView


class ContestAgendaTests(TestCase):
    def test_month_overlap_visibility_and_view_navigation(self):
        # Midnight in Vietnam falls on the preceding UTC date.
        start = timezone.datetime(2031, 5, 31, 17, tzinfo=timezone.utc)
        for key, first, last, visible in [
            ('spanning', -10, 40, True), ('inside', 5, 8, True), ('previous', -4, 0, True),
            ('july', 30, 31, True), ('hidden', 4, 6, False),
        ]:
            create_contest(key=key, start_time=start + timezone.timedelta(days=first),
                           end_time=start + timezone.timedelta(days=last), is_visible=visible)
        path = reverse('contest_calendar', args=(2031, 6))
        with self.settings(DEFAULT_USER_TIME_ZONE='Asia/Ho_Chi_Minh'):
            response = self.client.get(path)
            self.assertEqual([c['key'] for c in response.context_data['agenda']], ['spanning', 'inside'])
            self.assertContains(response, reverse('contest_view', args=('spanning',)), count=1)
            self.assertNotContains(response, 'id="contest-calendar"')
            grid = self.client.get(path, {'view': 'grid'})
            self.assertContains(grid, 'id="contest-calendar"')
            self.assertContains(grid, reverse('contest_calendar', args=(2031, 7)) + '?view=grid')

    def test_empty_current_month(self):
        today = timezone.now().date()
        with self.settings(DEFAULT_USER_TIME_ZONE='UTC'):
            response = self.client.get(reverse('contest_calendar', args=(today.year, today.month)))
        self.assertEqual(list(response.context_data['agenda']), [])
        self.assertContains(response, 'aria-current="page"')


class ContestTestCase(CommonDataMixin, TestCase):
    @classmethod
    def setUpTestData(self):
        super().setUpTestData()
        self.users.update({
            'staff_contest_edit_own': create_user(
                username='staff_contest_edit_own',
                is_staff=True,
                user_permissions=('edit_own_contest',),
            ),
            'staff_contest_see_all': create_user(
                username='staff_contest_see_all',
                user_permissions=('see_private_contest',),
            ),
            'staff_contest_edit_all': create_user(
                username='staff_contest_edit_all',
                is_staff=True,
                user_permissions=('edit_own_contest', 'edit_all_contest'),
            ),
            'normal_during_window': create_user(
                username='normal_during_window',
            ),
            'normal_after_window': create_user(
                username='normal_after_window',
            ),
            'normal_before_window': create_user(
                username='normal_before_window',
            ),
            'non_staff_author': create_user(
                username='non_staff_author',
                is_staff=False,
            ),
            'non_staff_tester': create_user(
                username='non_staff_tester',
                is_staff=False,
            ),
        })

        _now = timezone.now()

        self.basic_contest = create_contest(
            key='basic',
            start_time=_now - timezone.timedelta(days=1),
            end_time=_now + timezone.timedelta(days=100),
            authors=('superuser', 'staff_contest_edit_own'),
            testers=('non_staff_tester',),
        )

        self.hidden_scoreboard_contest = create_contest(
            key='hidden_scoreboard',
            start_time=_now - timezone.timedelta(days=1),
            end_time=_now + timezone.timedelta(days=100),
            is_visible=True,
            scoreboard_visibility=Contest.SCOREBOARD_AFTER_CONTEST,
            problem_label_script="""
                function(n)
                    return tostring(math.floor(n))
                end
            """,
        )

        self.hidden_scoreboard_non_staff_author = create_contest(
            key='non_staff_author',
            start_time=_now - timezone.timedelta(days=1),
            end_time=_now + timezone.timedelta(days=100),
            is_visible=True,
            scoreboard_visibility=Contest.SCOREBOARD_AFTER_CONTEST,
            authors=('non_staff_author',),
            curators=('staff_contest_edit_own',),
        )

        self.contest_hidden_scoreboard_contest = create_contest(
            key='contest_scoreboard',
            start_time=_now - timezone.timedelta(days=10),
            end_time=_now + timezone.timedelta(days=100),
            time_limit=timezone.timedelta(days=1),
            is_visible=True,
            scoreboard_visibility=Contest.SCOREBOARD_AFTER_CONTEST,
            testers=('non_staff_tester',),
        )

        self.particip_hidden_scoreboard_contest = create_contest(
            key='particip_scoreboard',
            start_time=_now - timezone.timedelta(days=10),
            end_time=_now + timezone.timedelta(days=100),
            time_limit=timezone.timedelta(days=1),
            is_visible=True,
            scoreboard_visibility=Contest.SCOREBOARD_AFTER_PARTICIPATION,
            testers=('non_staff_tester',),
        )

        self.visible_scoreboard_contest = create_contest(
            key='visible_scoreboard',
            start_time=_now - timezone.timedelta(days=10),
            end_time=_now + timezone.timedelta(days=100),
            time_limit=timezone.timedelta(days=1),
            is_visible=True,
            scoreboard_visibility=Contest.SCOREBOARD_VISIBLE,
            testers=('non_staff_tester',),
        )

        for contest_key in ('contest_scoreboard', 'particip_scoreboard', 'visible_scoreboard'):
            create_contest_participation(
                contest=contest_key,
                user='normal_during_window',
                real_start=_now - timezone.timedelta(hours=1),
                virtual=ContestParticipation.LIVE,
            )

            create_contest_participation(
                contest=contest_key,
                user='normal_after_window',
                real_start=_now - timezone.timedelta(days=3),
                virtual=ContestParticipation.LIVE,
            )

        create_contest_participation(
            contest='particip_scoreboard',
            user='normal',
            real_start=_now - timezone.timedelta(days=3),
            virtual=ContestParticipation.LIVE,
        )

        create_contest_participation(
            contest='particip_scoreboard',
            user='normal',
            real_start=_now + timezone.timedelta(days=101),
            virtual=ContestParticipation.SPECTATE,
        )

        self.users['normal'].profile.current_contest = create_contest_participation(
            contest='hidden_scoreboard',
            user='normal',
        )
        self.users['normal'].profile.save()

        self.hidden_scoreboard_contest.update_user_count()

        self.private_contest = create_contest(
            key='private',
            start_time=_now - timezone.timedelta(days=5),
            end_time=_now - timezone.timedelta(days=3),
            is_visible=True,
            is_private=True,
            is_organization_private=True,
            private_contestants=('staff_contest_edit_own',),
            testers=('non_staff_tester',),
        )

        self.organization_private_contest = create_contest(
            key='organization_private',
            start_time=_now - timezone.timedelta(days=5),
            end_time=_now + timezone.timedelta(days=6),
            is_visible=True,
            is_organization_private=True,
            organizations=('open',),
            view_contest_scoreboard=('normal',),
            testers=('non_staff_tester',),
        )

        self.future_organization_private_contest = create_contest(
            key='future_org_private',
            start_time=_now + timezone.timedelta(days=3),
            end_time=_now + timezone.timedelta(days=6),
            is_visible=True,
            is_organization_private=True,
            organizations=('open',),
            view_contest_scoreboard=('normal',),
            testers=('non_staff_tester',),
        )

        self.private_user_contest = create_contest(
            key='private_user',
            start_time=_now - timezone.timedelta(days=3),
            end_time=_now + timezone.timedelta(days=6),
            is_visible=True,
            is_private=True,
            testers=('non_staff_tester',),
        )

        self.non_visible_contest = create_contest(
            key='non_visible_contest',
            start_time=_now - timezone.timedelta(days=3),
            end_time=_now + timezone.timedelta(days=6),
            is_visible=False,
        )

        self.non_visible_contest_with_tester = create_contest(
            key='non_visible_w_tester',
            start_time=_now - timezone.timedelta(days=3),
            end_time=_now + timezone.timedelta(days=6),
            is_visible=False,
            testers=('non_staff_tester',),
        )

    def setUp(self):
        self.users['normal'].profile.refresh_from_db()

    def test_download_contest_event(self):
        from icalendar import Calendar

        contest = self.visible_scoreboard_contest
        url = reverse('contest_event_download', args=(contest.key,))
        self.assertContains(self.client.get(contest.get_absolute_url()), url)
        response = self.client.get(url)
        self.assertEqual(response['Content-Disposition'], f'attachment; filename="contest-{contest.key}.ics"')
        self.assertEqual(response['Content-Type'], 'text/calendar')
        self.assertIn('private', response['Cache-Control'])
        events = Calendar.from_ical(response.content).walk('VEVENT')
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event['summary'], contest.name)
        self.assertEqual(event.decoded('dtstart'), contest.start_time.replace(microsecond=0))
        self.assertEqual(event.decoded('dtend'), contest.end_time.replace(microsecond=0))
        self.assertTrue(event['url'].endswith(contest.get_absolute_url()))
        feed = Calendar.from_ical(self.client.get(reverse('contest_ical')).content)
        self.assertIn(event['uid'], [item['uid'] for item in feed.walk('VEVENT')])

    def test_download_contest_event_access(self):
        contest = self.private_contest
        url = reverse('contest_event_download', args=(contest.key,))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.get(reverse('contest_event_download', args=('missing',))).status_code, 404)
        self.client.force_login(self.users['superuser'])
        self.assertEqual(self.client.get(url)['Content-Type'], 'text/calendar')

    def test_basic_contest(self):
        self.assertTrue(self.basic_contest.show_scoreboard)
        self.assertEqual(self.basic_contest.contest_window_length, timezone.timedelta(days=101))
        self.assertIsInstance(self.basic_contest._now, timezone.datetime)
        self.assertTrue(self.basic_contest.can_join)
        self.assertIsNone(self.basic_contest.time_before_start)
        self.assertIsInstance(self.basic_contest.time_before_end, timezone.timedelta)
        self.assertFalse(self.basic_contest.ended)
        self.assertEqual(str(self.basic_contest), self.basic_contest.name)
        self.assertEqual(self.basic_contest.get_label_for_problem(0), '1')

    def test_hidden_scoreboard_contest(self):
        self.assertFalse(self.hidden_scoreboard_contest.show_scoreboard)
        for i in range(3):
            with self.subTest(contest_problem_index=i):
                self.assertEqual(self.hidden_scoreboard_contest.get_label_for_problem(i), str(i))
        self.assertEqual(self.hidden_scoreboard_contest.user_count, 1)

    def test_private_contest(self):
        self.assertTrue(self.private_contest.can_join)
        self.assertIsNone(self.private_contest.time_before_start)
        self.assertIsNone(self.private_contest.time_before_end)

    def test_organization_private_contest(self):
        self.assertTrue(self.organization_private_contest.can_join)
        self.assertTrue(self.organization_private_contest.show_scoreboard)
        self.assertFalse(self.organization_private_contest.ended)
        self.assertIsNone(self.organization_private_contest.time_before_start)
        self.assertIsInstance(self.organization_private_contest.time_before_end, timezone.timedelta)

    def test_future_organization_private_contest(self):
        self.assertFalse(self.future_organization_private_contest.can_join)
        self.assertFalse(self.future_organization_private_contest.show_scoreboard)
        self.assertFalse(self.future_organization_private_contest.ended)
        self.assertIsInstance(self.future_organization_private_contest.time_before_start, timezone.timedelta)
        self.assertIsInstance(self.future_organization_private_contest.time_before_end, timezone.timedelta)

    def test_basic_contest_methods(self):
        with self.assertRaises(Contest.Inaccessible):
            self.basic_contest.access_check(self.users['normal'])

        data = {
            'superuser': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
                'is_in_contest': self.assertFalse,
            },
            'staff_contest_edit_own': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertTrue,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
                'is_in_contest': self.assertFalse,
            },
            'staff_contest_see_all': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'staff_contest_edit_all': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertTrue,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
                'is_in_contest': self.assertFalse,
            },
            'normal': {
                # scoreboard checks don't do accessibility checks
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'non_staff_tester': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'anonymous': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.basic_contest, data)

    def test_hidden_scoreboard_contest_methods(self):
        data = {
            'staff_contest_edit_own': {
                'can_see_own_scoreboard': self.assertFalse,
                'can_see_full_scoreboard': self.assertFalse,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'staff_contest_see_all': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'staff_contest_edit_all': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertTrue,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
                'is_in_contest': self.assertFalse,
            },
            'normal': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertFalse,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertTrue,
            },
            'anonymous': {
                'can_see_own_scoreboard': self.assertFalse,
                'can_see_full_scoreboard': self.assertFalse,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.hidden_scoreboard_contest, data)

    def test_contest_hidden_scoreboard_non_staff_author_contest_methods(self):
        data = {
            'staff_contest_edit_own': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertTrue,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
                'is_in_contest': self.assertFalse,
            },
            'non_staff_author': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertTrue,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.hidden_scoreboard_non_staff_author, data)

    def test_contest_hidden_scoreboard_contest_methods(self):
        data = {
            'normal_before_window': {
                'can_see_own_scoreboard': self.assertFalse,
                'can_see_full_scoreboard': self.assertFalse,
                'can_see_full_submission_list': self.assertFalse,
                'has_completed_contest': self.assertFalse,
            },
            'normal_during_window': {
                'can_see_own_scoreboard': self.assertFalse,
                'can_see_full_scoreboard': self.assertFalse,
                'can_see_full_submission_list': self.assertFalse,
                'has_completed_contest': self.assertFalse,
            },
            'normal_after_window': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertFalse,
                'can_see_full_submission_list': self.assertFalse,
                'has_completed_contest': self.assertTrue,
            },
            'non_staff_tester': {
                'can_see_own_scoreboard': self.assertFalse,
                'can_see_full_scoreboard': self.assertFalse,
                'can_see_full_submission_list': self.assertFalse,
                'has_completed_contest': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.contest_hidden_scoreboard_contest, data)

    def test_particip_hidden_scoreboard_contest_methods(self):
        data = {
            'normal_before_window': {
                'can_see_own_scoreboard': self.assertFalse,
                'can_see_full_scoreboard': self.assertFalse,
                'can_see_full_submission_list': self.assertFalse,
                'has_completed_contest': self.assertFalse,
            },
            'normal_during_window': {
                'can_see_own_scoreboard': self.assertFalse,
                'can_see_full_scoreboard': self.assertFalse,
                'can_see_full_submission_list': self.assertFalse,
                'has_completed_contest': self.assertFalse,
            },
            'normal_after_window': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'has_completed_contest': self.assertTrue,
            },
            'normal': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'has_completed_contest': self.assertTrue,
            },
            'non_staff_tester': {
                'can_see_own_scoreboard': self.assertFalse,
                'can_see_full_scoreboard': self.assertFalse,
                'can_see_full_submission_list': self.assertFalse,
                'has_completed_contest': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.particip_hidden_scoreboard_contest, data)

    def test_resolver_controls_and_empty_replay(self):
        contest = self.basic_contest
        contest.format_name = 'icpc'
        contest.save(update_fields=['format_name'])
        self.client.force_login(self.users['staff_contest_edit_own'])
        page = self.client.get(reverse('contest_resolver', args=[contest.key]), {'show_virtual': '1'})
        self.assertContains(page, 'aria-keyshortcuts="Enter"')
        for shortcut in ('N', 'A', 'R'):
            self.assertContains(page, 'aria-keyshortcuts="%s"' % shortcut)
        data = self.client.get(page.context_data['resolver_data_url'])
        self.assertEqual(data.status_code, 200)
        self.assertEqual(data.json()['contestants'], [])

    def test_visible_scoreboard_contest_methods(self):
        data = {
            'normal_before_window': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'has_completed_contest': self.assertFalse,
            },
            'normal_during_window': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'has_completed_contest': self.assertFalse,
            },
            'normal_after_window': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'has_completed_contest': self.assertTrue,
            },
            'non_staff_tester': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'has_completed_contest': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.visible_scoreboard_contest, data)

    def test_private_contest_methods(self):
        with self.assertRaises(Contest.PrivateContest):
            self.private_contest.access_check(self.users['normal'])
        self.private_contest.private_contestants.add(self.users['normal'].profile)
        with self.assertRaises(Contest.PrivateContest):
            self.private_contest.access_check(self.users['normal'])
        self.private_contest.organizations.add(self.organizations['open'])
        self.users['normal'].profile.organizations.add(self.organizations['open'])

        data = {
            'normal': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertTrue,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'staff_contest_see_all': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertTrue,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'anonymous': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertTrue,
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'non_staff_tester': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertTrue,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.private_contest, data)

    def test_organization_private_contest_methods(self):
        data = {
            'staff_contest_edit_own': {
                # scoreboard checks don't do accessibility checks
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'staff_contest_see_all': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'staff_contest_edit_all': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertTrue,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
                'is_in_contest': self.assertFalse,
            },
            'normal': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'non_staff_tester': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'anonymous': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.organization_private_contest, data)

    def test_future_organization_private_contest_methods(self):
        data = {
            'staff_contest_edit_own': {
                'can_see_own_scoreboard': self.assertFalse,
                'can_see_full_scoreboard': self.assertFalse,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'staff_contest_see_all': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'staff_contest_edit_all': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertTrue,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
                'is_in_contest': self.assertFalse,
            },
            'normal': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'non_staff_tester': {
                # False because contest has not begun
                'can_see_own_scoreboard': self.assertFalse,
                'can_see_full_scoreboard': self.assertFalse,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'anonymous': {
                # False because contest has not begun
                'can_see_own_scoreboard': self.assertFalse,
                'can_see_full_scoreboard': self.assertFalse,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.future_organization_private_contest, data)

    def test_private_user_contest_methods(self):
        data = {
            'superuser': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertTrue,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
                'is_in_contest': self.assertFalse,
            },
            'normal': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'non_staff_tester': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'anonymous': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.private_user_contest, data)

    def test_non_visible_contest_contest_methods(self):
        data = {
            'superuser': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertTrue,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
                'is_in_contest': self.assertFalse,
            },
            'normal': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            # not set as tester, in case something silly is happening
            'non_staff_tester': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'anonymous': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.non_visible_contest, data)

    def test_non_visible_contest_with_tester_contest_methods(self):
        data = {
            'superuser': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertTrue,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
                'is_in_contest': self.assertFalse,
            },
            'normal': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'non_staff_tester': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
            'anonymous': {
                'can_see_own_scoreboard': self.assertTrue,
                'can_see_full_scoreboard': self.assertTrue,
                'can_see_full_submission_list': self.assertFalse,
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_in_contest': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.non_visible_contest_with_tester, data)

    def test_contests_list(self):
        for name, user in self.users.items():
            with self.subTest(user=name):
                # We only care about consistency between Contest.is_accessible_by and Contest.get_visible_contests
                contest_keys = []
                for contest in Contest.objects.prefetch_related('testers', 'private_contestants', 'organizations'):
                    if contest.is_accessible_by(user):
                        contest_keys.append(contest.key)

                self.assertCountEqual(
                    Contest.get_visible_contests(user).values_list('key', flat=True),
                    contest_keys,
                )

    def test_contest_clean(self):
        _now = timezone.now()
        contest = create_contest(
            key='contest',
            start_time=_now,
            end_time=_now - timezone.timedelta(days=1),
            problem_label_script='invalid',
            format_config={'invalid': 'invalid'},
        )
        with self.assertRaisesRegex(ValidationError, 'ended before it starts'):
            contest.full_clean()
        contest.end_time = _now
        with self.assertRaisesRegex(ValidationError, 'ended before it starts'):
            contest.full_clean()
        contest.end_time = _now + timezone.timedelta(days=1)
        with self.assertRaisesRegex(ValidationError, 'default contest expects'):
            contest.full_clean()
        contest.format_config = {}
        with self.assertRaisesRegex(ValidationError, 'Contest problem label script'):
            contest.full_clean()
        contest.problem_label_script = """
            function(n)
                return n
            end
        """
        # Test for bad problem label script caching
        with self.assertRaisesRegex(ValidationError, 'Contest problem label script'):
            contest.full_clean()
        del contest.get_label_for_problem
        with self.assertRaisesRegex(ValidationError, 'should return a string'):
            contest.full_clean()
        contest.problem_label_script = ''
        del contest.get_label_for_problem
        contest.full_clean()

    def test_normal_user_current_contest(self):
        current_contest = self.users['normal'].profile.current_contest
        self.assertIsNotNone(current_contest)

        current_contest.set_disqualified(True)
        self.users['normal'].profile.refresh_from_db()
        self.assertTrue(current_contest.is_disqualified)
        self.assertIsNone(self.users['normal'].profile.current_contest)
        self.assertEqual(current_contest.score, -9999)

        current_contest.set_disqualified(False)
        self.users['normal'].profile.refresh_from_db()
        self.assertFalse(current_contest.is_disqualified)
        self.assertIsNone(self.users['normal'].profile.current_contest)
        self.assertEqual(current_contest.score, 0)

    def test_live_participation(self):
        participation = ContestParticipation.objects.get(
            contest=self.hidden_scoreboard_contest,
            user=self.users['normal'].profile,
            virtual=ContestParticipation.LIVE,
        )
        self.assertTrue(participation.live)
        self.assertFalse(participation.spectate)
        self.assertEqual(participation.end_time, participation.contest.end_time)
        self.assertFalse(participation.ended)
        self.assertIsInstance(participation.time_remaining, timezone.timedelta)

    def test_spectating_participation(self):
        participation = create_contest_participation(
            contest='hidden_scoreboard',
            user='superuser',
            virtual=ContestParticipation.SPECTATE,
        )

        self.assertFalse(participation.live)
        self.assertTrue(participation.spectate)
        self.assertEqual(participation.start, participation.contest.start_time)
        self.assertEqual(participation.end_time, participation.contest.end_time)

    def test_virtual_participation(self):
        participation = create_contest_participation(
            contest='private',
            user='superuser',
            virtual=1,
        )

        self.assertFalse(participation.live)
        self.assertFalse(participation.spectate)
        self.assertEqual(participation.start, participation.real_start)
        self.assertIsInstance(participation.end_time, timezone.datetime)


class ContestListTagFilterTestCase(TestCase):
    @classmethod
    def setUpTestData(self):
        now = timezone.now()
        self.algorithm_tag = ContestTag.objects.create(name='algorithm', color='#123456')
        self.beginner_tag = ContestTag.objects.create(name='beginner', color='#abcdef')
        self.private_tag = ContestTag.objects.create(name='private-only', color='#654321')

        self.past_contest = create_contest(
            key='tagged_past',
            start_time=now - timezone.timedelta(days=2),
            end_time=now - timezone.timedelta(days=1),
            is_visible=True,
            tags=('algorithm',),
        )
        self.other_past_contest = create_contest(
            key='other_past',
            start_time=now - timezone.timedelta(days=2),
            end_time=now - timezone.timedelta(days=1),
            is_visible=True,
            tags=('beginner',),
        )
        self.current_contest = create_contest(
            key='tagged_current',
            start_time=now - timezone.timedelta(hours=1),
            end_time=now + timezone.timedelta(hours=1),
            is_visible=True,
            tags=('algorithm',),
        )
        self.future_contest = create_contest(
            key='tagged_future',
            start_time=now + timezone.timedelta(days=1),
            end_time=now + timezone.timedelta(days=2),
            is_visible=True,
            tags=('algorithm',),
        )
        create_contest(
            key='private_tagged',
            start_time=now - timezone.timedelta(days=2),
            end_time=now - timezone.timedelta(days=1),
            is_visible=True,
            is_private=True,
            tags=('private-only',),
        )

    def test_filter_applies_to_all_contest_sections(self):
        response = self.client.get(reverse('contest_list'), {'tag': self.algorithm_tag.name})

        self.assertEqual(response.status_code, 200)
        self.assertQuerysetEqual(
            response.context['past_contests'],
            [self.past_contest],
            transform=lambda contest: contest,
        )
        self.assertEqual(response.context['current_contests'], [self.current_contest])
        self.assertEqual(response.context['future_contests'], [self.future_contest])
        self.assertEqual(response.context['tag_filter'], self.algorithm_tag.name)

    def test_filter_options_only_include_tags_from_visible_contests(self):
        response = self.client.get(reverse('contest_list'))

        self.assertQuerysetEqual(
            response.context['tag_filter_options'],
            [self.algorithm_tag, self.beginner_tag],
            transform=lambda tag: tag,
            ordered=False,
        )
        self.assertNotContains(response, self.private_tag.name)

    def test_unknown_tag_returns_no_contests(self):
        response = self.client.get(reverse('contest_list'), {'tag': 'unknown'})

        self.assertFalse(response.context['past_contests'])
        self.assertEqual(response.context['current_contests'], [])
        self.assertEqual(response.context['future_contests'], [])

    def test_virtual_filter_only_limits_the_archive(self):
        Contest.objects.filter(pk__in=[
            self.other_past_contest.pk, self.current_contest.pk, self.future_contest.pk,
        ]).update(disallow_virtual=True)
        response = self.client.get(reverse('contest_list'), {'virtual': '1'})

        self.assertEqual(list(response.context['past_contests']), [self.past_contest])
        self.assertEqual(response.context['current_contests'], [self.current_contest])
        self.assertEqual(response.context['future_contests'], [self.future_contest])
        self.assertContains(response, 'name="virtual" value="1" checked')
        self.assertIn('virtual=1', response.context['sort_links']['user_count'])
        self.assertIn('virtual=1', response.context['page_prefix'])

    def test_clear_archive_filters_keeps_tag_order_and_privacy(self):
        query = {'virtual': '1', 'search': 'absent', 'tag': 'algorithm', 'order': 'name',
                 'hide_private_contests': 'true', 'page': '1'}
        response = self.client.get(reverse('contest_list'), query)
        self.assertEqual(list(response.context['past_contests']), [])
        self.assertContains(response, 'name="virtual" value="1" checked')

        clear_url = response.context['clear_archive_url']
        self.assertURLEqual(clear_url, reverse('contest_list') +
                            '?tag=algorithm&order=name&hide_private_contests=true#past-contests')
        restored = self.client.get(clear_url)
        self.assertEqual(list(restored.context['past_contests']), [self.past_contest])

    def test_virtual_archive_paginates_filtered_rows(self):
        Contest.objects.bulk_create([
            Contest(key='archive%d' % i, name='Archive %d' % i, is_visible=True,
                    start_time=self.past_contest.start_time, end_time=self.past_contest.end_time)
            for i in range(19)
        ])
        create_contest(key='aaa_locked', end_time=self.past_contest.end_time, is_visible=True, disallow_virtual=True)
        create_contest(key='zzz_locked', end_time=self.past_contest.end_time, is_visible=True, disallow_virtual=True)
        response = self.client.get(reverse('contest_list'), {'virtual': '1', 'order': 'name', 'page': '2'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['paginator'].count, 21)
        self.assertEqual(list(response.context['past_contests']), [self.past_contest])
        first = self.client.get(response.context['first_page_href'])
        self.assertEqual(len(first.context['past_contests']), 20)
        self.assertIn(self.other_past_contest, first.context['past_contests'])
        self.assertContains(first, 'name="virtual" value="1" checked')

    def test_legacy_page_uses_canonical_archive_controls(self):
        query = {'virtual': '1', 'tag': 'algorithm'}
        response = self.client.get(reverse('contest_list', args=[2]), query)
        self.assertRedirects(response, reverse('contest_list') + '?virtual=1&tag=algorithm&page=2#past-contests',
                             fetch_redirect_response=False)

    def test_filter_is_preserved_in_search_sort_and_pagination(self):
        response = self.client.get(reverse('contest_list'), {
            'tag': self.algorithm_tag.name,
            'search': 'tagged',
            'order': 'name',
        })

        self.assertContains(response, 'name="tag" value="algorithm"')
        self.assertIn('tag=algorithm', response.context['sort_links']['user_count'])
        self.assertIn('tag=algorithm', response.context['page_prefix'])


class RankingDisclosureTests(CommonDataMixin, TestCase):
    def test_frozen_and_hidden_contests(self):
        now = timezone.now()
        frozen = create_contest(
            key='frozen', is_visible=True, format_name='icpc', show_submission_list=True,
            start_time=now - timezone.timedelta(hours=1), end_time=now + timezone.timedelta(minutes=5),
            frozen_last_minutes=10,
        )
        hidden = create_contest(key='hidden', is_visible=True, scoreboard_visibility=Contest.SCOREBOARD_HIDDEN)
        user = self.users['normal'].profile
        for contest in (frozen, hidden):
            create_contest_participation(contest, user, score=75, frozen_score=20)
        ranking = CombinedContestRanking.objects.create(key='combined', name='Combined', is_visible=True)
        ranking.contests.add(frozen, hidden)
        request = RequestFactory().get('/')
        request.user = self.users['anonymous']
        api = APIContestDetail()
        api.setup(request, contest=frozen.key)
        self.assertEqual(api.get_object_data(frozen)['rankings'][0]['score'], 20)
        self.assertEqual(api.get_object_data(hidden)['rankings'], [])
        view = CombinedContestRankingView()
        view.setup(request)
        view.object = ranking
        contests, _, rows, _ = view.get_ranking_data()
        self.assertEqual(contests, [frozen])
        self.assertEqual(rows[0][1].total_score, 20)
        request.user = self.users['superuser']
        self.assertEqual(api.get_object_data(frozen)['rankings'][0]['score'], 75)


class ContestTagTestCase(TestCase):
    @classmethod
    def setUpTestData(self):
        self.basic_tag = ContestTag.objects.create(
            name='basic',
            color='#fff',
        )
        self.dark_tag = ContestTag.objects.create(
            name='dark',
            color='#010001',
        )

    def test_basic_tag(self):
        self.assertEqual(str(self.basic_tag), self.basic_tag.name)
        self.assertEqual(self.basic_tag.text_color, '#000')

    def test_dark_tag(self):
        self.assertEqual(self.dark_tag.text_color, '#fff')


class VirtualContestJoinTests(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.user = create_user('virtual_runner')
        now = timezone.now()
        cls.contest = create_contest('practice', is_visible=True, start_time=now - timezone.timedelta(days=2),
                                     end_time=now - timezone.timedelta(days=1))

    def setUp(self):
        self.client.force_login(self.user)
        self.join_url = reverse('contest_join', args=[self.contest.key])
        self.history = self.contest.users.filter(user=self.user.profile)

    def test_preview_and_back_link_leave_history_untouched(self):
        archive = self.client.get(reverse('contest_list'))
        detail = self.client.get(self.contest.get_absolute_url())
        for response in (archive, detail):
            self.assertContains(response, 'href="%s"' % self.join_url)
            self.assertNotContains(response, 'action="%s"' % self.join_url)

        self.contest.time_limit = timezone.timedelta(minutes=35, seconds=17)
        self.contest.save(update_fields=['time_limit'])
        preview = self.client.get(self.join_url)
        self.assertTrue(preview.context['virtual'])
        self.assertContains(preview, '35:17')
        self.assertContains(preview, 'href="%s"' % self.contest.get_absolute_url())
        self.assertNotContains(preview, 'name="access_code"')
        self.client.get(self.contest.get_absolute_url())
        self.assertFalse(self.history.exists())
        self.assertIsNone(self.user.profile.current_contest_id)

        self.client.post(self.join_url)
        attempt = self.history.get()
        self.assertEqual(attempt.end_time - attempt.real_start, self.contest.time_limit)
        self.assertRedirects(self.client.get(self.join_url), self.contest.get_absolute_url(),
                             fetch_redirect_response=False)

    def test_preview_keeps_other_contest_until_confirmation(self):
        other = create_contest('another', is_visible=True)
        self.client.post(reverse('contest_join', args=[other.key]))
        preview = self.client.get(self.join_url)
        self.assertContains(preview, 'Joining this contest will leave another.')
        self.assertEqual(preview.context['contest'].virtual_duration, self.contest.contest_window_length)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.current_contest.contest_id, other.pk)
        self.assertFalse(self.history.exists())

    def test_code_errors_keep_the_virtual_preview(self):
        self.contest.access_code = 'example code'
        self.contest.save(update_fields=['access_code'])
        preview = self.client.get(self.join_url)
        self.assertContains(preview, 'name="access_code"')
        for value in ('wrong', ''):
            response = self.client.post(self.join_url, {'access_code': value})
            self.assertTrue(response.context['virtual'])
            self.assertContains(response, 'aria-describedby="code-error"')
            self.assertNotContains(response, 'value="wrong"')
        self.assertFalse(self.history.exists())
        self.client.post(self.join_url, {'access_code': self.contest.access_code})
        self.assertEqual(self.history.count(), 1)

    def test_closed_virtual_and_anonymous_requests_cannot_start_the_clock(self):
        self.contest.disallow_virtual = True
        self.contest.save(update_fields=['disallow_virtual'])
        self.assertRedirects(self.client.get(self.join_url), self.contest.get_absolute_url(),
                             fetch_redirect_response=False)
        self.client.logout()
        self.assertIn('next=', self.client.get(self.join_url).url)
        self.assertFalse(self.history.exists())

    def test_code_protected_registration_uses_registration_action(self):
        now = timezone.now()
        contest = create_contest('registration', is_visible=True, start_time=now + timezone.timedelta(days=1),
                                 end_time=now + timezone.timedelta(days=2), registration_start=now,
                                 registration_end=now + timezone.timedelta(hours=12), access_code='invite')
        register = reverse('contest_register', args=[contest.key])
        form = self.client.get(register)
        self.assertContains(form, '>Register</button>')
        self.assertNotContains(form, 'Start virtual contest')
        self.client.post(register, {'access_code': contest.access_code})
        self.assertTrue(contest.users.get(user=self.user.profile).pre_registered)

    def test_repeated_join_preserves_attempt_score_and_start(self):
        self.assertEqual(self.client.post(self.join_url).status_code, 302)
        first = self.history.get()
        self.history.update(score=27)

        self.assertEqual(self.client.post(self.join_url).status_code, 302)
        self.user.profile.refresh_from_db()
        self.contest.refresh_from_db()
        self.assertEqual(self.history.count(), 1)
        self.assertEqual(self.user.profile.current_contest_id, first.pk)
        self.assertEqual(self.user.profile.current_contest.real_start, first.real_start)
        self.assertEqual(self.user.profile.current_contest.score, 27)
        self.assertEqual(self.contest.virtual_count, 1)

    def test_leaving_and_expiry_each_allow_a_new_attempt(self):
        self.client.post(self.join_url)
        self.client.post(reverse('contest_leave', args=[self.contest.key]))
        self.client.post(self.join_url)
        self.history.filter(virtual=2).update(real_start=self.contest.start_time)
        self.client.post(self.join_url)
        self.user.profile.refresh_from_db()
        self.contest.refresh_from_db()
        self.assertEqual(sorted(self.history.values_list('virtual', flat=True)), [1, 2, 3])
        self.assertEqual(self.user.profile.current_contest.virtual, 3)
        self.assertEqual(self.contest.virtual_count, 3)

    def test_access_code_and_closed_virtual_entry_are_checked_before_start(self):
        self.contest.access_code = 'practice code'
        self.contest.save(update_fields=['access_code'])
        self.assertEqual(self.client.post(self.join_url).url, self.join_url)
        self.assertEqual(self.client.post(self.join_url, {'access_code': 'wrong'}).status_code, 200)
        self.assertFalse(self.history.exists())
        self.assertEqual(self.client.post(self.join_url, {'access_code': self.contest.access_code}).status_code, 302)
        self.client.post(reverse('contest_leave', args=[self.contest.key]))
        self.contest.disallow_virtual = True
        self.contest.save(update_fields=['disallow_virtual'])
        self.assertEqual(self.client.post(self.join_url, {'access_code': self.contest.access_code}).status_code, 200)
        self.assertEqual(self.history.count(), 1)

    def test_old_leave_form_cannot_end_the_new_attempt(self):
        self.client.post(self.join_url)
        first = self.history.get()
        leave_url = reverse('contest_leave', args=[self.contest.key])
        self.assertContains(self.client.get(self.contest.get_absolute_url()),
                            'name="participation" value="%d"' % first.pk)
        self.client.post(leave_url, {'participation': first.pk})
        self.client.post(self.join_url)
        second = self.history.get(virtual=2)
        self.client.post(leave_url, {'participation': first.pk})
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.current_contest_id, second.pk)

    def test_late_cleanup_preserves_a_newer_attempt(self):
        self.client.post(self.join_url)
        profile = self.user.profile
        profile.refresh_from_db()
        old_attempt = profile.current_contest_id
        self.client.post(reverse('contest_leave', args=[self.contest.key]))
        self.client.post(self.join_url)
        profile.remove_contest()
        new_attempt = self.history.get(virtual=2)
        self.assertNotEqual(old_attempt, new_attempt.pk)
        self.assertEqual(profile.current_contest_id, new_attempt.pk)
        profile.refresh_from_db()
        self.assertEqual(profile.current_contest_id, new_attempt.pk)


class MinValueOrNoneValidatorTestCase(SimpleTestCase):
    def test_both_integers(self):
        self.assertIsNone(MinValueOrNoneValidator(-1)(100))
        self.assertIsNone(MinValueOrNoneValidator(0)(0))
        self.assertIsNone(MinValueOrNoneValidator(100)(100))

    def test_integer_bound_none_value(self):
        self.assertIsNone(MinValueOrNoneValidator(-100)(None))
        self.assertIsNone(MinValueOrNoneValidator(0)(None))
        self.assertIsNone(MinValueOrNoneValidator(100)(None))

    def test_none_bound_integer_value(self):
        self.assertIsNone(MinValueOrNoneValidator(None)(-100))
        self.assertIsNone(MinValueOrNoneValidator(None)(0))
        self.assertIsNone(MinValueOrNoneValidator(None)(100))

    def test_both_none(self):
        self.assertIsNone(MinValueOrNoneValidator(None)(None))

    def test_fail(self):
        with self.assertRaises(ValidationError):
            MinValueOrNoneValidator(0)(-1)

        with self.assertRaises(ValidationError):
            MinValueOrNoneValidator(100)(0)


class PracticeReviewTests(TestCase):
    fixtures = ['language_all.json']

    def setUp(self):
        cache.clear()
        self.user = create_user('participant')
        self.client.force_login(self.user)
        yesterday = timezone.now() - timezone.timedelta(days=1)
        self.contest = create_contest('past', is_visible=True, end_time=yesterday)
        self.live = create_contest_participation(self.contest, self.user.profile, score=31)
        self.route = reverse('contest_view', args=[self.contest.key])

    def review(self):
        page = self.client.get(self.route)
        self.assertEqual(page.status_code, 200)
        return html.fromstring(page.content).xpath('//section[@class="contest-practice-review"]')

    def test_available_problems_scores_and_editorials(self):
        for code in ('solved', 'remaining', 'private', 'upcoming'):
            problem = create_problem(code, is_public=code != 'private')
            create_contest_problem(self.contest, problem)
            if code == 'solved':
                Submission.objects.create(user=self.user.profile, problem=problem, result='AC',
                                          case_points=1, case_total=1, language=Language.get_python3())
            if code == 'remaining':
                create_solution(problem)
            elif code == 'upcoming':
                create_solution(problem, publish_on=timezone.now() + timezone.timedelta(days=1))
        ContestParticipation.objects.create(contest=self.contest, user=self.user.profile, virtual=2, score=22,
                                            real_start=self.contest.start_time)
        section, = self.review()
        self.assertIn('1 of 3', section.text_content())
        self.assertEqual(section.xpath('.//dd/text()'), ['31'])
        self.assertEqual(section.xpath('.//ul[@class="virtual-attempts"]//b/text()'), ['22'])
        self.assertEqual(set(section.xpath('.//details//a/@href')), {
            '/problem/remaining', '/problem/remaining/editorial', '/problem/upcoming',
        })
        self.contest.scoreboard_visibility = Contest.SCOREBOARD_HIDDEN
        self.contest.save(update_fields=['scoreboard_visibility'])
        section, = self.review()
        self.assertFalse(section.xpath('.//dd | .//ul[@class="virtual-attempts"]//b'))

    def attempt(self, number, user=None, **kwargs):
        return ContestParticipation.objects.create(contest=self.contest, user=(user or self.user).profile,
                                                   virtual=number, **kwargs)

    def test_personal_history_pages_and_empty_attempt(self):
        for number in range(1, 8):
            self.attempt(number)
        self.attempt(8, is_disqualified=True)
        self.attempt(9, user=create_user('another'))
        self.attempt(ContestParticipation.SPECTATE)
        section, = self.review()
        links = './/ul[@class="virtual-attempts"]/li/a'
        self.assertEqual([item.find('.//strong').text for item in section.xpath(links)],
                         ['Virtual attempt %d' % number for number in range(7, 2, -1)])
        older_url, = section.xpath('.//a[text()="Older attempts"]/@href')
        older = html.fromstring(self.client.get(self.route + older_url).content)
        self.assertEqual(older.xpath(links + '//strong/text()'), ['Virtual attempt 2', 'Virtual attempt 1'])
        self.assertTrue(older.xpath('.//a[text()="Newer attempts"]'))
        page = self.client.get(older.xpath(links)[0].get('href'))
        self.assertContains(page, 'No submissions to display.')
        self.assertContains(page, '?attempt_page=2#virtual-attempt-history')
        self.assertFalse(page.context_data['dynamic_update'])

    def test_early_exit_lists_attempt_but_holds_score_until_window_ends(self):
        self.attempt(1, score=88)
        section, = self.review()
        row, = section.xpath('.//ul[@class="virtual-attempts"]/li')
        self.assertIn('Virtual attempt 1', row.text_content())
        self.assertFalse(row.xpath('.//b'))

    def test_attempt_rows_stats_and_filters_agree(self):
        attempt = self.attempt(1)
        second = self.attempt(2)
        problem = create_contest_problem(self.contest, create_problem('attempts', is_public=True))
        submissions = []
        for participation, result in ((attempt, 'AC'), (second, 'WA'), (self.live, 'TLE')):
            sub = Submission.objects.create(user=self.user.profile, contest_object=self.contest,
                                            problem=problem.problem, result=result, status='D',
                                            language=Language.get_python3())
            ContestSubmission.objects.create(submission=sub, problem=problem, participation=participation)
            submissions.append(sub.pk)
        path = reverse('contest_all_user_submissions', args=(self.contest.key, self.user.username))
        for query, expected in (({}, submissions[::-1]), ({'attempt': 1}, submissions[:1]),
                                ({'attempt': 2}, submissions[1:2]), ({'attempt': 2, 'status': 'AC'}, [])):
            page = self.client.get(path, query)
            self.assertEqual([s.pk for s in page.context_data['submissions']], expected)
            result = self.client.get(path, dict(query, results='')).json()
            self.assertEqual(result['total'], len(expected))
            if 'attempt' in query:
                self.assertContains(page, 'name="attempt" value="%s"' % query['attempt'])

    def test_attempt_drilldown_requires_own_inactive_history(self):
        self.attempt(1)
        self.attempt(2, is_disqualified=True)
        path = reverse('contest_all_user_submissions', args=(self.contest.key, self.user.username))
        for number in ('', 'invalid', -1, 0, 2, 99):
            self.assertEqual(self.client.get(path, {'attempt': number}).status_code, 404)
        self.client.force_login(create_user('reader'))
        self.assertEqual(self.client.get(path, {'attempt': 1}).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(path, {'attempt': 1, 'results': ''}).status_code, 404)
        self.client.force_login(self.user)
        another = create_contest('active', is_visible=True)
        profile = self.user.profile
        profile.current_contest = create_contest_participation(another, profile)
        profile.save(update_fields=['current_contest'])
        self.assertEqual(self.client.get(path, {'attempt': 1}).status_code, 404)

    def test_no_history_or_active_attempt(self):
        self.client.force_login(create_user('observer'))
        self.assertFalse(self.review())
        self.client.force_login(self.user)
        another = create_contest('current', is_visible=True)
        profile = self.user.profile
        profile.current_contest = create_contest_participation(another, profile)
        profile.save(update_fields=['current_contest'])
        self.assertFalse(self.review())
