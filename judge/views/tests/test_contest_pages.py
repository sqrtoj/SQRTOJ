from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit

from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from lxml.html import fromstring

from judge.forms import ContestForm
from judge.models import Contest, ContestSubmission, ContestTag, Language, ProblemClarification, Submission
from judge.models.tests.util import (create_contest, create_contest_participation, create_contest_problem,
                                     create_organization, create_problem, create_solution, create_user)


@override_settings(DEFAULT_USER_TIME_ZONE='Asia/Ho_Chi_Minh')
class ContestCalendarTestCase(TestCase):
    def test_detail_shows_both_local_days_clock_precision_and_single_event_export(self):
        start = datetime(2030, 1, 12, 16, tzinfo=timezone.utc)
        for key, length in [('evening', timedelta(minutes=30)), ('overnight', timedelta(hours=2, seconds=5))]:
            contest = create_contest(key, is_visible=True, start_time=start, end_time=start + length)
            for locale in ('en', 'vi'):
                doc = fromstring(self.client.get(contest.get_absolute_url(), HTTP_ACCEPT_LANGUAGE=locale).content)
                first, last = doc.xpath('//span[@class="round-dates"]/time')
                self.assertEqual(datetime.fromisoformat(first.get('datetime')), start)
                self.assertEqual(datetime.fromisoformat(last.get('datetime')), start + length)
                self.assertIn('2030', first.text_content())
                self.assertEqual('2030' in last.text_content(), key == 'overnight')
                self.assertIn('23:00', first.text_content())
                self.assertIn('01:00:05' if key == 'overnight' else '23:30', last.text_content())
                self.assertIn('+07', last.text_content())
                self.assertEqual(doc.xpath('//a[@class="calendar-add"]/@href'),
                                 [reverse('contest_ical') + '?contest=' + key])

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
        doc = fromstring(response.content)
        self.assertEqual(doc.xpath('//table[@id="contest-calendar"]//a/@href'), ['#day-2025-01-12', '#day-2025-01-13'])
        for label in ('12', '13'):
            day = doc.get_element_by_id('day-2025-01-' + label)
            self.assertEqual(len(day.xpath('.//a[@class="calendar-entry"]')), 1)
            self.assertEqual(day.get('tabindex'), '-1')

    def test_single_event_export_keeps_access_scope_and_utc_instants(self):
        start = datetime(2028, 1, 12, 16, tzinfo=timezone.utc)
        dates = {'start_time': start, 'end_time': start + timedelta(hours=2)}
        create_contest('first', is_visible=True, **dates)
        create_contest('second', is_visible=True, **dates)
        create_contest('secret', is_visible=False, **dates)
        create_contest('private', is_visible=True, is_private=True, **dates)
        export = reverse('contest_ical')
        for page in (reverse('contest_list'), reverse('contest_calendar', args=[2028, 1])):
            doc = fromstring(self.client.get(page).content)
            self.assertTrue(doc.xpath('//a[@href=$path]', path=export + '?contest=first'))
        one = self.client.get(export, {'contest': 'first'})
        self.assertIn('attachment', one['Content-Disposition'])
        self.assertContains(one, 'BEGIN:VEVENT', count=1)
        self.assertContains(one, 'UID:contest-first@')
        self.assertContains(one, 'DTSTART:20280112T160000Z')
        self.assertContains(one, 'DTEND:20280112T180000Z')
        self.assertNotContains(one, 'second')
        self.assertContains(self.client.get(export), 'BEGIN:VEVENT', count=2)
        for key in ('', 'missing', 'secret', 'private', ['first', 'second']):
            self.assertEqual(self.client.get(export, {'contest': key}).status_code, 404)

    def test_calendar_index_never_links_to_a_padding_day(self):
        start = datetime(2025, 1, 31, 12, tzinfo=timezone.utc)
        create_contest('overnight', is_visible=True, start_time=start, end_time=start + timedelta(days=1))
        for month, day in ((1, '2025-01-31'), (2, '2025-02-01')):
            page = self.client.get(reverse('contest_calendar', args=[2025, month]))
            doc = fromstring(page.content)
            self.assertEqual(doc.xpath('//table[@id="contest-calendar"]//a/@href'), ['#day-' + day])
            self.assertEqual(len(doc.xpath('//a[@class="calendar-entry"]')), 1)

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
    def test_participation_actions_name_their_contest(self):
        end = timezone.now() - timedelta(days=1)
        contests = [
            create_contest('past-alpha', name='Past Alpha', is_visible=True,
                           start_time=end - timedelta(hours=2), end_time=end),
            create_contest('past-beta', name='Past Beta', is_visible=True,
                           start_time=end - timedelta(hours=4), end_time=end),
        ]
        page = fromstring(self.client.get(reverse('contest_list')).content)
        login_labels = page.xpath('//a[contains(@class, "contest-login")]/@aria-label')
        self.assertEqual(login_labels, [
            'Log in to compete virtually · ' + contest.name for contest in contests
        ])

        self.client.force_login(create_user('participant'))
        page = fromstring(self.client.get(reverse('contest_list')).content)
        join_labels = page.xpath('//button[contains(@class, "participate-button")]/@aria-label')
        self.assertEqual(join_labels, ['Virtual join · ' + contest.name for contest in contests])

    def test_club_download_does_not_change_listing_preference_or_expose_other_events(self):
        club = create_organization('club')
        member = create_user('member')
        member.profile.organizations.add(club)
        create_contest('clubround', is_visible=True, is_organization_private=True, organizations=[club.name])
        create_contest('invite', is_visible=True, is_organization_private=True, is_private=True,
                       organizations=[club.name])
        export = reverse('contest_ical') + '?contest=clubround&organization=' + club.slug
        self.client.force_login(member)
        self.client.get(reverse('contest_list'), {'hide_private_contests': 'true'})
        page = self.client.get(reverse('contest_list_organization', args=[club.slug]))
        self.assertTrue(fromstring(page.content).xpath('//a[@href=$path]', path=export))
        self.assertContains(self.client.get(export), 'UID:contest-clubround@')
        self.assertNotContains(self.client.get(reverse('contest_ical')), 'UID:contest-clubround@')
        self.assertEqual(self.client.get(export.replace('clubround', 'invite')).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(export).status_code, 404)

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
        self.assertEqual(self.client.get(export, {'contest': 'byinvite'}).status_code, 404)
        detail = reverse('contest_view', args=['byinvite'])
        self.assertNotContains(self.client.get(detail), 'class="calendar-add"')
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
        self.assertContains(self.client.get(export, {'contest': 'byinvite'}), 'UID:contest-byinvite@')
        self.assertContains(self.client.get(detail), 'href="%s?contest=byinvite"' % export)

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


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class ContestProgressTests(TestCase):
    fixtures = ['language_all.json']

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.solver = create_user('practice')
        self.profile = self.solver.profile
        self.contest = create_contest('round', is_visible=True)
        self.public = create_problem('before', is_public=True)
        self.hidden = create_problem('during', is_public=False)
        create_contest_problem(self.contest, self.public, order=1)
        self.task = create_contest_problem(self.contest, self.hidden, order=2)
        self.url = self.contest.get_absolute_url()
        self.client.force_login(self.solver)

    def accepted(self, problem, contest=None):
        return Submission.objects.create(
            user=self.profile, problem=problem, language=Language.objects.first(), contest_object=contest,
            result='AC', status='D', case_points=100, case_total=100, points=100,
        )

    def test_round_navigation_only_groups_permitted_reports_and_marks_the_current_one(self):
        ranking = reverse('contest_ranking', args=['round'])
        stats = reverse('contest_stats', args=['round'])
        official = reverse('contest_official_ranking', args=['round'])
        contest = Contest.objects.filter(pk=self.contest.pk)
        contest.update(end_time=timezone.now() - timedelta(days=1))

        def tabs(url):
            doc = fromstring(self.client.get(url).content)
            self.assertFalse(doc.xpath('//a[@class="calendar-add"]'))
            return doc.xpath('//div[contains(@class, "round-nav")]/ul')[0]

        base = tabs(self.url)
        self.assertFalse(base.xpath('.//details'))
        self.assertIn(stats, base.xpath('.//a/@href'))
        contest.update(csv_ranking='name,score')
        expanded = tabs(stats)
        self.assertEqual(expanded.xpath('.//details//a/@href'), [official, stats])
        self.assertEqual(expanded.xpath('.//a[@aria-current="page"]/@href'), [stats])
        self.assertEqual(expanded.xpath('.//details/summary/text()'), ['Statistics'])
        contest.update(scoreboard_visibility=Contest.SCOREBOARD_HIDDEN)
        hidden = tabs(self.url)
        self.assertFalse(hidden.xpath('.//details'))
        self.assertFalse({official, ranking, stats}.intersection(hidden.xpath('.//a/@href')))

    def test_active_contest_ignores_previous_practice_and_uses_contest_links(self):
        self.accepted(self.public)
        self.assertNotContains(self.client.get(self.url), 'class="round-progress"')
        entry = create_contest_participation(self.contest, self.profile)
        self.profile.current_contest = entry
        self.profile.save(update_fields=['current_contest'])
        ContestSubmission.objects.create(participation=entry, problem=self.task, points=100,
                                         submission=self.accepted(self.hidden, self.contest))
        history = reverse('contest_user_submissions', args=['round', self.solver.username, 'during'])
        for path in (self.url, reverse('contest_all_problems', args=['round'])):
            page = self.client.get(path)
            self.assertEqual(page.context_data['completed_problem_ids'], {self.hidden.pk})
            self.assertEqual(page.context_data['progress_total'], 2)
            self.assertContains(page, history)
        page = self.client.get(self.url)
        self.assertContains(page, reverse('contest_all_user_submissions', args=['round', self.solver.username]))
        self.assertContains(page, 'class="round-progress"')
        self.assertContains(page, '1 / 2')
        self.assertContains(page, 'class="contest-limits"')

    def test_closed_round_progress_only_counts_accessible_practice(self):
        Contest.objects.filter(pk=self.contest.pk).update(end_time=timezone.now() - timedelta(days=1))
        self.accepted(self.public)
        self.accepted(self.hidden)
        page = self.client.get(self.url)
        self.assertEqual(page.context_data['completed_problem_ids'], {self.public.pk})
        self.assertEqual(page.context_data['progress_total'], 1)
        self.assertContains(page, '1 / 1')
        self.assertNotContains(page, reverse('user_submissions', args=['during', self.solver.username]))
        self.client.logout()
        self.assertNotContains(self.client.get(self.url), 'class="round-progress"')

    def test_closed_round_only_links_organization_problems_for_members(self):
        Contest.objects.filter(pk=self.contest.pk).update(end_time=timezone.now() - timedelta(days=1))
        school = create_organization('school', is_unlisted=False)
        restricted = create_problem('clubtask', is_public=True, is_organization_private=True, organizations=['school'])
        create_contest_problem(self.contest, restricted, order=3)
        editorial = create_solution(restricted).get_absolute_url()
        ProblemClarification.objects.create(problem=restricted, description='Club notice')
        self.accepted(restricted)
        path = reverse('problem_detail', args=[restricted.code])
        history = reverse('user_submissions', args=[restricted.code, self.solver.username])
        booklet = reverse('contest_all_problems', args=['round'])
        page = self.client.get(self.url)
        self.assertNotContains(page, path)
        self.assertNotContains(page, history)
        self.assertNotContains(page, editorial)
        self.assertNotContains(page, 'Club notice')
        self.assertNotContains(page, booklet)
        self.assertEqual(self.client.get(booklet).status_code, 404)
        self.assertEqual(page.context_data['progress_total'], 1)
        self.assertEqual(page.context_data['completed_problem_ids'], set())
        self.profile.organizations.add(school)
        page = self.client.get(self.url)
        self.assertContains(page, path)
        self.assertContains(page, history)
        self.assertContains(page, editorial)
        self.assertContains(page, 'Club notice')
        self.assertNotContains(page, booklet)
        self.assertEqual(page.context_data['progress_total'], 2)
        self.assertEqual(page.context_data['completed_problem_ids'], {restricted.pk})
        self.hidden.testers.add(self.profile)
        self.assertContains(self.client.get(self.url), booklet)
        self.assertContains(self.client.get(booklet), path)
        self.client.logout()
        self.assertNotContains(self.client.get(self.url), path)
        self.assertEqual(self.client.get(booklet).status_code, 404)

    def test_editor_can_read_booklet_without_dead_links_to_private_problems(self):
        self.contest.authors.add(self.profile)
        booklet = reverse('contest_all_problems', args=['round'])
        page = self.client.get(self.url)
        self.assertContains(page, booklet + '#task-during')
        self.assertNotContains(page, self.hidden.get_absolute_url())
        self.assertContains(page, self.public.get_absolute_url())
        statements = self.client.get(booklet)
        self.assertContains(statements, 'id="task-during"')
        self.assertNotContains(statements, self.hidden.get_absolute_url())
        self.assertContains(statements, reverse('problem_submit', args=[self.public.code]))
        self.assertNotContains(statements, reverse('problem_submit', args=[self.hidden.code]))

    def test_booklet_example_links_stay_in_each_task_and_follow_edits(self):
        self.contest.authors.add(self.profile)
        for problem in (self.public, self.hidden):
            problem.description = '## Test\n\n### Input\n\n    2\n\n### Output\n\n    4'
            problem.save()
        url = reverse('contest_all_problems', args=['round'])

        def booklet():
            return fromstring(self.client.get(url, HTTP_ACCEPT_LANGUAGE='en').content.decode())

        for _ in range(2):
            doc = booklet()
            self.assertEqual(len(doc.xpath('//a[@data-jump-samples]')), 2)
            for code in ('before', 'during'):
                article = doc.get_element_by_id('task-' + code)
                link, = article.xpath('.//a[@data-jump-samples]/@href')
                self.assertEqual(len(doc.xpath('//*[@id=$target]', target=link[1:])), 1)
                self.assertEqual(article.xpath('.//*[@id=$target]/text()', target=link[1:]), ['Input'])
            self.assertFalse(doc.xpath('//a[@data-return-solution]'))
            self.assertFalse(doc.xpath('//*[@class="sample-navigation"]'))
        self.hidden.description = '# Notes'
        self.hidden.save()
        self.assertEqual(len(booklet().xpath('//a[@data-jump-samples]')), 1)
        self.contest.authors.remove(self.profile)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_booklet_rewrites_only_local_links_to_repeated_author_ids(self):
        self.contest.authors.add(self.profile)
        for problem in (self.public, self.hidden):
            problem.description = (
                '[Read](#case) [Other](/other#case)\n\n'
                '<h2 id="case">Sample input</h2>\n\n    2\n\n<h2>Sample output</h2>\n\n    4\n\n'
                '<h2 id="case">Notes</h2>'
            )
            problem.save()
        response = self.client.get(reverse('contest_all_problems', args=['round']), HTTP_ACCEPT_LANGUAGE='en')
        doc = fromstring(response.content.decode())
        ids = doc.xpath('//article//*[@id]/@id')
        self.assertEqual(len(ids), len(set(ids)))
        for code in ('before', 'during'):
            article = doc.get_element_by_id('task-' + code)
            link, = article.xpath('.//a[@data-jump-samples]/@href')
            self.assertEqual(article.xpath('.//a[text()="Read"]/@href'), [link])
            self.assertEqual(article.xpath('.//a[text()="Other"]/@href'), ['/other#case'])
            self.assertEqual(article.get_element_by_id(link[1:]).text, 'Sample input')

    def test_virtual_participation_shows_all_problems_but_no_editorial_links(self):
        Contest.objects.filter(pk=self.contest.pk).update(end_time=timezone.now() - timedelta(days=1))
        editorial = create_solution(self.public).get_absolute_url()
        self.assertContains(self.client.get(self.url), editorial)
        self.profile.current_contest = create_contest_participation(self.contest, self.profile, virtual=1)
        self.profile.save(update_fields=['current_contest'])
        page = self.client.get(self.url)
        self.assertNotContains(page, editorial)
        self.assertContains(page, self.hidden.get_absolute_url())
        self.assertContains(page, reverse('problem_submit', args=[self.hidden.code]))
        self.assertEqual(page.context_data['progress_total'], 2)
        self.assertTrue(page.context_data['progress_in_contest'])

    def test_empty_round_has_no_false_progress_or_link_to_empty_booklet(self):
        self.contest.contest_problems.all().delete()
        Contest.objects.filter(pk=self.contest.pk).update(end_time=timezone.now() - timedelta(days=1))
        page = self.client.get(self.url, HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(page, 'No problems available.')
        self.assertNotContains(page, 'id="contest-problems-table"')
        self.assertNotContains(page, 'class="round-progress"')
        self.assertNotContains(page, reverse('contest_all_problems', args=['round']))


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

    def submit(self, result, *, status=None, score=100, language=None, problem=None):
        return Submission.objects.create(
            user=self.solver.profile, problem=problem or self.problem, language=language or self.language,
            contest_object=self.contest, result=result, status=status or ('D' if result else 'QU'),
            case_points=score, case_total=100,
        )

    def test_each_nonzero_link_opens_its_actual_runs(self):
        create_contest_problem(self.contest, self.problem)
        first = {
            'AC': [self.submit('AC')], 'PA': [self.submit('AC', score=60)], 'WA': [self.submit('WA', score=50)],
            'CE': [self.submit(None, status='CE')], 'PENDING': [self.submit('AC', status='G')],
        }
        other = create_contest_problem(self.contest, 'second', order=2).problem
        python = Language.objects.get(key='PY3')

        def submit(result, status='D'):
            return self.submit(result, status=status, language=python, problem=other)

        second = {
            'ERR': [submit(code) for code in ('IR', 'RTE', 'OLE', 'MLE')] + [submit('AC', 'IE'), submit(None, 'AB')],
            'SC': [submit('SC')], 'TLE': [submit('TLE')], 'PENDING': [submit(None, 'QU'), submit('WA', 'P')],
            # Invalid stored codes must not masquerade as a current verdict or a synthetic filter.
            'OTHER': [submit(None), submit(''), submit('PA'), submit('QU'), submit('AC', 'WA')],
        }
        overall = {key: first.get(key, []) + second.get(key, []) for key in first.keys() | second.keys()}
        response = self.client.get(self.url, HTTP_ACCEPT_LANGUAGE='en')
        self.assertEqual(response.context_data['problem_stats'][0]['rate'], 20)
        self.assertEqual(response.context_data['summary']['pending'], 3)
        expected = [overall, first, second, second, first]
        doc = fromstring(response.content)
        rows = doc.xpath('//table[contains(@class, "contest-breakdown")]/tbody/tr')
        self.assertEqual(len(rows), len(expected))
        for row, groups in zip(rows, expected):
            links = {cell.get('data-verdict'): cell.find('a') for cell in row.xpath('./td[a]')}
            self.assertEqual(set(links), set(groups) | {'total'})
            all_runs = [run for runs in groups.values() for run in runs]
            for code, runs in dict(groups, total=all_runs).items():
                link = links[code]
                href = link.get('href')
                with self.subTest(url=href):
                    self.assertEqual(urlsplit(href).path, reverse('contest_all_submissions', args=['round']))
                    self.assertEqual(parse_qs(urlsplit(href).query)['since'], ['start'])
                    self.assertIn(str(len(runs)), link.get('aria-label'))
                    self.assertIn(str(len(runs)), link.text_content())
                    feed = self.client.get(href, HTTP_ACCEPT_LANGUAGE='en')
                    self.assertEqual(feed.status_code, 200)
                    self.assertCountEqual([item.pk for item in feed.context_data['submissions']],
                                          [item.pk for item in runs])
                    self.assertEqual(feed.context_data['results']['total'], len(runs))
                    self.assertFalse(any(feed.context_data['unavailable_filters'].values()))
                    if code == 'OTHER':
                        self.assertContains(feed, 'data-verdict="Unclassified result"', count=len(runs))
                        self.assertNotContains(feed, '--score:')

    def test_sorted_rows_preserve_contest_labels_and_translations(self):
        self.contest.format_name = 'icpc'
        self.contest.save(update_fields=['format_name'])
        create_contest_problem(self.contest, self.problem, order=2)
        other = create_contest_problem(self.contest, 'second', order=5).problem
        create_contest_problem(self.contest, 'empty', order=6)
        self.problem.translations.create(language='vi', name='Tổng đoạn', description='Test')
        self.submit('AC')
        self.submit('WA', problem=other)
        self.submit(None, problem=other)
        for order, labels in [('invalid', 'ABC'), ('-problem', 'CBA'), ('rate', 'BAC'), ('-rate', 'ABC'),
                              ('-total', 'BAC'), ('total', 'CAB'), ('-pending', 'BAC'), ('pending', 'ACB')]:
            with self.subTest(order=order):
                page = self.client.get(self.url, {'order': order}, HTTP_ACCEPT_LANGUAGE='vi')
                rows = page.context_data['problem_stats']
                self.assertEqual(''.join(row['label'] for row in rows), labels)
                self.assertEqual(rows[labels.index('A')]['name'], 'Tổng đoạn')
                self.assertIsNone(rows[labels.index('C')]['rate'])
                self.assertEqual(rows[labels.index('B')]['rate'], 0)
                doc = fromstring(page.content)
                self.assertFalse(doc.xpath('//tbody/th/a | //tbody/tr/th//a'))
                self.assertEqual(len(doc.xpath('//thead//th[@aria-sort]')), 1)
                self.assertEqual(len(doc.xpath('//thead//a[contains(@href,"#problem-stats")]')), 4)

    def test_return_to_sorted_statistics_after_filtering(self):
        create_contest_problem(self.contest, self.problem)
        self.submit('WA')
        self.client.force_login(self.solver)
        stats = self.client.get(self.url, {'order': '-rate'}, HTTP_ACCEPT_LANGUAGE='en')
        for table, anchor in [('problem_stats', 'problem-stats'), ('language_stats', 'language-stats')]:
            with self.subTest(table=table):
                link = stats.context_data[table][0]['categories']['WA']['href']
                page = self.client.get(link, HTTP_ACCEPT_LANGUAGE='en')
                doc = fromstring(page.content)
                self.assertEqual(doc.xpath('//h1/text()')[0].strip(), 'Submissions')
                self.assertEqual(doc.xpath('//form//input[@name="stats_order"]/@value'), ['-rate'])
                target = self.url + '?order=-rate#' + anchor
                self.assertEqual(doc.xpath('//nav[contains(@class,"submission-trail")]/a/@href'),
                                 [reverse('contest_view', args=[self.contest.key]), target])
                self.assertFalse(doc.xpath('//a[@class="submission-contest"]'))
                mine = self.client.get(page.context_data['my_submissions_link'])
                self.assertEqual(mine.context_data['contest_stats_url'], target)
                clear_start, clear_status = doc.xpath('//a[@data-remove-filter]/@href')[:2]
                self.assertNotIn('stats_order=', clear_start)
                self.assertIn('stats_order=-rate', clear_status)

        feed = reverse('contest_all_submissions', args=[self.contest.key])
        for params in [{'stats_order': '-rate'}, {'since': 'start', 'stats_order': 'invalid'}]:
            page = self.client.get(feed, params)
            self.assertEqual(page.context_data['contest_stats_url'], self.url)
            self.assertNotContains(page, 'name="stats_order"')

    def test_only_available_statements_link_without_per_row_queries(self):
        self.contest.end_time = timezone.now() - timedelta(days=1)
        self.contest.save(update_fields=['end_time'])
        self.problem.is_public = True
        self.problem.save(update_fields=['is_public'])
        create_contest_problem(self.contest, self.problem)
        self.submit('AC')
        self.client.get(self.url)
        with CaptureQueriesContext(connection) as one_problem:
            self.client.get(self.url)
        for index in range(2, 9):
            problem = create_problem('task%d' % index, is_public=index % 2 == 0)
            create_contest_problem(self.contest, problem, order=index)
            self.submit('WA', problem=problem)
        with CaptureQueriesContext(connection) as many_problems:
            page = self.client.get(self.url)
        self.assertEqual(len(many_problems), len(one_problem))
        self.assertEqual(fromstring(page.content).xpath('//tbody/tr/th//a/@href'),
                         [reverse('problem_detail', args=[code]) for code in ('ranges', 'task2', 'task4', 'task6',
                                                                              'task8')])

    def test_counts_include_pending_and_zero_ac(self):
        create_contest_problem(self.contest, self.problem)
        create_contest_problem(self.contest, 'unattempted', order=2)
        self.submit('WA')
        self.submit(None)
        response = self.client.get(self.url, HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(response, '0.0%')
        self.assertContains(response, 'Pending')
        self.assertNotContains(response, 'Awaiting verdict')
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
