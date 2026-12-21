from datetime import datetime, timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from lxml.html import fromstring

from judge.forms import ContestForm
from judge.models import Contest, ContestTag, Language, Submission
from judge.models.tests.util import (create_contest, create_contest_problem, create_organization, create_problem,
                                     create_user)


@override_settings(DEFAULT_USER_TIME_ZONE='Asia/Ho_Chi_Minh')
class ContestCalendarTestCase(TestCase):
    def test_local_midnight_ends_on_the_new_day(self):
        start = datetime(2025, 1, 12, 16, tzinfo=timezone.utc)
        create_contest('overnight', is_visible=True, start_time=start, end_time=start + timedelta(hours=1))
        create_contest('hidden', is_visible=False, start_time=start, end_time=start + timedelta(hours=1))
        response = self.client.get(reverse('contest_calendar', args=[2025, 1]), HTTP_ACCEPT_LANGUAGE='vi')
        self.assertContains(response, 'Lịch thi tháng 01/2025')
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
        nav = fromstring(response.content).xpath('//nav[@class="calendar-nav"]')[0]
        for relation, month, label in (('prev', 3, 'Previous month'), ('next', 5, 'Next month')):
            link = nav.xpath('a[@rel=$rel]', rel=relation)[0]
            self.assertEqual(link.get('href'), reverse('contest_calendar', args=[2025, month]))
            self.assertEqual(link.get('aria-label'), label)
        self.assertEqual(nav.xpath('.//a[normalize-space(.)="Export calendar"]/@href'), [reverse('contest_ical')])
        self.assertEqual(self.client.get(reverse('contest_calendar', args=[2025, 13])).status_code, 404)


class ContestDiscoveryTests(TestCase):
    def test_tag_detail_links_back_to_an_accessible_contest_list(self):
        club = create_organization('club')
        member = create_user('member', user_permissions=['change_contesttag'])
        member.profile.organizations.add(club)
        tag = ContestTag.objects.create(name='local', color='#123456')
        create_contest('localround', is_visible=True, is_organization_private=True, organizations=[club.name],
                       tags=[tag.name])
        club_path = reverse('contest_list_organization', args=[club.slug])
        public_path = reverse('contest_list')
        link = tag.get_absolute_url() + '?organization=' + club.slug
        edit = reverse('admin:judge_contesttag_change', args=[tag.pk])
        self.assertContains(self.client.get(link), 'href="%s?tag=local"' % public_path)
        self.client.force_login(member)
        self.assertContains(self.client.get(club_path), 'href="%s"' % link)
        for path in (link, reverse('contest_tag_ajax', args=[tag.name]) + '?organization=' + club.slug):
            response = self.client.get(path)
            self.assertContains(response, 'href="%s?tag=local"' % club_path)
            self.assertNotContains(response, edit)
        self.assertContains(self.client.get(club_path + '?tag=local'), 'localround')
        self.client.force_login(create_user('staff', is_staff=True, user_permissions=['change_contesttag']))
        page = self.client.get(link)
        self.assertContains(page, edit)
        self.assertContains(page, 'href="%s?tag=local"' % public_path)

    def test_privacy_preference_covers_invitations_calendar_and_export(self):
        member = create_user('invitee')
        club = create_organization('team')
        member.profile.organizations.add(club)
        self.client.force_login(member)
        for name in ('public', 'invited', 'club'):
            ContestTag.objects.create(name=name, color='#123456')
        start = timezone.now()
        dates = {'start_time': start, 'end_time': start + timedelta(hours=2), 'is_visible': True}
        create_contest('openround', tags=['public'], **dates)
        create_contest('byinvite', is_private=True, private_contestants=[member.username], tags=['invited'], **dates)
        create_contest('clubround', is_organization_private=True, organizations=[club.name], tags=['club'], **dates)
        create_contest('unrelated', is_private=True, **dates)
        path = reverse('contest_list')
        today = timezone.localdate()
        calendar = reverse('contest_calendar', args=[today.year, today.month])
        export = reverse('contest_ical')
        response = self.client.get(path, {'hide_private_contests': 'true'})
        self.assertEqual([tag.name for tag in response.context_data['tag_filter_options']], ['public'])
        month = self.client.get(calendar)
        for page in (response, month, self.client.get(export)):
            self.assertContains(page, 'openround')
            for name in ('byinvite', 'clubround', 'unrelated'):
                self.assertNotContains(page, name)
        reset, = fromstring(month.content).xpath('//a[normalize-space(.)="Include private contests"]/@href')
        self.assertEqual(reset, calendar + '?hide_private_contests=false')
        for page in (self.client.get(reset), self.client.get(path), self.client.get(export)):
            self.assertContains(page, 'byinvite')
            self.assertContains(page, 'clubround')
            self.assertNotContains(page, 'unrelated')
            self.assertNotContains(page, 'Include private contests')

    def test_past_contest_paging_keeps_filters_and_returns_to_the_same_heading(self):
        end = timezone.now() - timedelta(days=1)
        Contest.objects.bulk_create([
            Contest(key='cup%d' % i, name='Cup %02d' % i, start_time=end - timedelta(hours=2), end_time=end,
                    is_visible=True) for i in range(21)
        ])
        path = reverse('contest_list')
        query = '?search=Cup&order=name'
        for page in (path + query + '&page=2', reverse('contest_list', args=[2]) + query):
            with self.subTest(page=page):
                response = self.client.get(page, follow=True)
                self.assertContains(response, 'Cup 20')
                doc = fromstring(response.content)
                links = doc.xpath('//ul[@class="pagination"]//a/@href')
                self.assertEqual(links[:2], [path + query + '#past-contests'] * 2)
                first = self.client.get(links[0])
                self.assertContains(first, 'Cup 00')
                self.assertNotContains(first, 'Cup 20')
                active, = doc.xpath('//div[@class="contest-sort"]/a[@aria-current="true"]')
                self.assertIn('Ascending', active.text_content())
                self.assertTrue(active.get('href').endswith('order=-name#past-contests'))
                descending = self.client.get(active.get('href'))
                self.assertContains(descending, 'Descending')

    def test_duration_and_personal_window_use_local_units(self):
        start = timezone.now() + timedelta(days=1)
        end = start + timedelta(hours=4)
        create_contest('fixed', is_visible=True, start_time=start, end_time=end)
        create_contest('flexible', is_visible=True, start_time=start, end_time=end, time_limit=timedelta(minutes=90))
        path = reverse('contest_list')
        page = self.client.get(path, HTTP_ACCEPT_LANGUAGE='vi')
        self.assertContains(page, 'Thời lượng 4 giờ')
        self.assertContains(page, '1 giờ, 30 phút kể từ khi tham gia')
        page = self.client.get(path, HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(page, '4 hours long')
        self.assertContains(page, '1 hour, 30 minutes to solve after joining')

    def test_organization_filters_and_reset_stay_in_scope_even_when_empty(self):
        club = create_organization('club')
        member = create_user('member')
        member.profile.organizations.add(club)
        self.client.force_login(member)
        for tag in ('club-only', 'open'):
            ContestTag.objects.create(name=tag, color='#123456')
        create_contest('outside', is_visible=True, tags=['open'])
        create_contest('inside', is_visible=True, is_organization_private=True, organizations=[club.name],
                       tags=['club-only'])
        path = reverse('contest_list_organization', args=[club.slug])
        response = self.client.get(path, {'search': 'absent', 'order': 'name', 'tag': 'club-only'})
        self.assertContains(response, 'No matching contests.', count=1)
        form = fromstring(response.content).xpath('//form[@class="contest-filter-bar"]')[0]
        self.assertEqual(form.get('action'), path)
        self.assertEqual(form.xpath('select/option/@value'), ['', 'club-only'])
        self.assertEqual(form.xpath('select/option[@selected]/@value'), ['club-only'])
        self.assertEqual(form.xpath('input[@name="order"]/@value'), ['name'])
        self.assertFalse(form.xpath('.//input[@name="hide_private_contests"]'))
        self.assertEqual(form.xpath('.//a/@href'), [path])

    def test_stale_tag_remains_visible_and_can_be_cleared_with_privacy_filter(self):
        path = reverse('contest_list')
        response = self.client.get(path, {'tag': 'retired', 'hide_private_contests': 'true'})
        form = fromstring(response.content).xpath('//form[@class="contest-filter-bar"]')[0]
        self.assertEqual(form.xpath('select/option[@selected]/@value'), ['retired'])
        self.assertEqual(form.xpath('.//input[@name="hide_private_contests"]/@value'), ['false', 'true'])
        reset, = form.xpath('.//a/@href')
        self.assertEqual(reset, path + '?hide_private_contests=false')
        page = self.client.get(reset)
        self.assertNotContains(page, 'retired')
        self.assertFalse(page.context_data['hide_private_contests'])


class ContestEntryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.solver = create_user('participant')
        cls.contest = create_contest('locked', is_visible=True, access_code='Practice-42',
                                     registration_end=timezone.now() + timedelta(days=1))
        cls.detail = reverse('contest_view', args=[cls.contest.key])
        cls.register = reverse('contest_register', args=[cls.contest.key])
        cls.join = reverse('contest_join', args=[cls.contest.key])

    def setUp(self):
        self.client.force_login(self.solver)

    def test_join_and_register_keep_their_own_labels_and_validate_the_code_inline(self):
        for path, label in ((self.register, 'Register'), (self.join, 'Join contest')):
            with self.subTest(path=path):
                self.assertRedirects(self.client.post(path), path, fetch_redirect_response=False)
                doc = fromstring(self.client.get(path).content)
                form, = doc.xpath('//form[@id="access-code-form"]')
                self.assertEqual(form.xpath('string(.//button[@type="submit"])'), label)
                self.assertTrue(form.xpath('.//a[@href=$url]', url=self.detail))
                self.assertTrue(form.xpath('.//label[@for="id_access_code"]'))
                self.assertNotIn(self.contest.access_code, doc.text_content())
                for code in ('', '  ', 'not-the-code', 'x' * 256):
                    response = self.client.post(path, {'access_code': code})
                    self.assertEqual(response.status_code, 200)
                    self.assertNotContains(response, 'data-unsaved')
                    doc = fromstring(response.content)
                    field, = doc.xpath('//input[@name="access_code" and @aria-invalid="true"]')
                    self.assertTrue(doc.xpath('//*[@id=$ref and @role="alert"]', ref=field.get('aria-describedby')))
                    if code == 'not-the-code':
                        self.assertContains(response, 'Invalid access code.')
                self.assertFalse(self.solver.profile.contest_history.exists())

    def test_registration_does_not_start_the_clock_and_join_reuses_the_same_entry(self):
        data = {'access_code': self.contest.access_code}
        self.assertRedirects(self.client.post(self.register, data), self.detail, fetch_redirect_response=False)
        entry = self.solver.profile.contest_history.get()
        self.assertTrue(entry.pre_registered)
        self.solver.profile.refresh_from_db()
        self.assertIsNone(self.solver.profile.current_contest_id)
        self.assertRedirects(self.client.post(self.join), self.detail, fetch_redirect_response=False)
        self.solver.profile.refresh_from_db()
        self.assertEqual(self.solver.profile.current_contest_id, entry.pk)
        self.assertFalse(self.solver.profile.current_contest.pre_registered)
        self.assertEqual(self.solver.profile.contest_history.count(), 1)

    def test_join_with_code_and_public_redirect_without_a_code(self):
        self.assertRedirects(self.client.post(self.join, {'access_code': self.contest.access_code}), self.detail,
                             fetch_redirect_response=False)
        self.solver.profile.refresh_from_db()
        self.assertEqual(self.solver.profile.current_contest.contest, self.contest)
        self.contest.access_code = ''
        self.contest.save(update_fields=['access_code'])
        for path in (self.register, self.join):
            self.assertRedirects(self.client.get(path), self.detail, fetch_redirect_response=False)

    def test_private_contest_keeps_a_route_out_without_showing_the_code_prompt(self):
        club = create_organization('training')
        self.contest.organizations.add(club)
        self.contest.is_organization_private = True
        self.contest.save(update_fields=['is_organization_private'])
        for path in (self.detail, self.join, self.register):
            response = self.client.get(path)
            self.assertContains(response, 'href="%s"' % club.get_absolute_url(), status_code=403)
            self.assertContains(response, 'All contests', status_code=403)
            self.assertNotContains(response, 'id="access-code-form"', status_code=403)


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
