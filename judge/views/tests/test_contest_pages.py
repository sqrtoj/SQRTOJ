from datetime import datetime, timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.forms import ContestForm
from judge.models import Contest, Language, Submission
from judge.models.tests.util import (create_contest, create_contest_problem, create_organization, create_problem,
                                     create_user)


@override_settings(DEFAULT_USER_TIME_ZONE='Asia/Ho_Chi_Minh')
class ContestCalendarTestCase(TestCase):
    def test_local_midnight_ends_on_the_new_day(self):
        start = datetime(2025, 1, 12, 16, tzinfo=timezone.utc)
        create_contest('overnight', is_visible=True, start_time=start, end_time=start + timedelta(hours=1))
        create_contest('hidden', is_visible=False, start_time=start, end_time=start + timedelta(hours=1))
        response = self.client.get(reverse('contest_calendar', args=[2025, 1]), HTTP_ACCEPT_LANGUAGE='vi')
        self.assertContains(response, 'Chủ nhật, 12/01')
        self.assertContains(response, 'Thứ hai, 13/01')
        self.assertContains(response, '23:00')
        self.assertContains(response, '00:00')
        self.assertNotContains(response, reverse('contest_view', args=['hidden']))
        days = {day.date.day: day for week in response.context_data['calendar'] for day in week if not day.is_pad}
        self.assertEqual([event.kind for event in days[12].events], ['start'])
        self.assertEqual([event.kind for event in days[13].events], ['end'])

    def test_agenda_shows_contest_spanning_month_and_empty_recovery(self):
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        create_contest('series', is_visible=True, start_time=start, end_time=start + timedelta(days=80))
        create_contest('later', is_visible=True, start_time=start + timedelta(days=160),
                       end_time=start + timedelta(days=161))
        response = self.client.get(reverse('contest_calendar', args=[2025, 2]), HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(response, 'Ongoing')
        self.assertContains(response, reverse('contest_view', args=['series']))
        response = self.client.get(reverse('contest_calendar', args=[2025, 4]), HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(response, 'No contests this month.')
        self.assertContains(response, reverse('contest_calendar', args=[2025, 5]))
        self.assertEqual(self.client.get(reverse('contest_calendar', args=[2025, 13])).status_code, 404)


class ContestStatisticsTestCase(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.contest = create_contest('round', is_visible=True, show_submission_list=True)
        cls.url = reverse('contest_stats', args=[cls.contest.key])
        cls.solver = create_user('solver')
        cls.language = Language.objects.get(key='CPP17')
        cls.problem = create_problem('ranges')

    def submit(self, result):
        return Submission.objects.create(
            user=self.solver.profile, problem=self.problem, language=self.language,
            contest_object=self.contest, result=result, status='D' if result else 'QU',
        )

    def test_counts_include_pending_and_zero_ac(self):
        create_contest_problem(self.contest, self.problem)
        create_contest_problem(self.contest, 'unattempted', order=2)
        self.submit('WA')
        self.submit(None)
        response = self.client.get(self.url, HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(response, '0.0%')
        self.assertContains(response, 'Pending')
        self.assertNotContains(response, 'chart.js')
        row, empty = response.context_data['problem_stats']
        self.assertEqual((row['total'], row['pending'], row['accepted'], empty['total']), (2, 1, 0, 0))
        language = response.context_data['language_stats'][0]
        self.assertEqual((language['total'], language['pending'], language['accepted']), (2, 1, 0))
        self.submit('AC')
        self.assertContains(self.client.get(self.url, HTTP_ACCEPT_LANGUAGE='en'), '33.3%')

    def test_empty_contest_and_historical_submission_without_problem(self):
        response = self.client.get(self.url, HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(response, 'No submissions')
        self.assertContains(response, reverse('contest_view', args=[self.contest.key]))
        self.submit('AC')
        response = self.client.get(self.url)
        self.assertNotContains(response, 'id="problem-stats"')
        self.assertContains(response, 'id="language-stats"')
        self.assertNotContains(response, self.problem.name)

    def test_hidden_or_frozen_statistics_are_restricted(self):
        self.contest.scoreboard_visibility = Contest.SCOREBOARD_HIDDEN
        self.contest.save(update_fields=['scoreboard_visibility'])
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.contest.scoreboard_visibility = Contest.SCOREBOARD_VISIBLE
        self.contest.end_time = timezone.now() + timedelta(minutes=5)
        self.contest.frozen_last_minutes = 15
        self.contest.format_name = 'icpc'
        self.contest.save()
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.contest.authors.add(self.solver.profile)
        self.client.force_login(self.solver)
        self.assertEqual(self.client.get(self.url).status_code, 200)


class ContestVisibilityTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = create_user('author', user_permissions=('create_private_contest',))
        cls.publisher = create_user('publisher', user_permissions=('change_contest_visibility',))

    def form(self, contest, *, user=None, private=False, organization=None):
        data = {
            'key': contest.key, 'name': 'Edited', 'start_time': '2026-12-01T09:00:00',
            'end_time': '2026-12-01T12:00:00', 'is_visible': True, 'is_private': private,
            'scoreboard_visibility': Contest.SCOREBOARD_VISIBLE, 'format_name': 'default',
        }
        return ContestForm(data=data, instance=contest, user=user or self.author, org_pk=organization)

    def test_editing_public_contest_does_not_require_republication(self):
        form = self.form(create_contest('public', is_visible=True))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(form.save().is_visible)

    def test_private_creator_cannot_publish_or_convert_to_public(self):
        for contest in (Contest(key='new'), create_contest('draft', is_visible=False),
                        create_contest('private', is_private=True, is_visible=True)):
            with self.subTest(key=contest.key):
                form = self.form(contest)
                self.assertTrue(form.has_error('__all__', 'contest_visibility_permission_denied'), form.errors)

    def test_private_or_organization_visibility_is_allowed(self):
        org = create_organization('club')
        forms = [
            self.form(Contest(key='private'), private=True),
            self.form(Contest(key='club_new'), organization=org.pk),
            self.form(create_contest('club_old', is_organization_private=True)),
        ]
        for form in forms:
            self.assertTrue(form.is_valid(), form.errors)

    def test_authorized_user_can_publish(self):
        form = self.form(create_contest('draft', is_visible=False), user=self.publisher)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(form.save().is_visible)

    def test_hidden_checkbox_does_not_accept_a_forged_value(self):
        form = self.form(create_contest('hidden', is_visible=False), user=create_user('editor'))
        self.assertNotIn('is_visible', form.fields)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(form.save().is_visible)
