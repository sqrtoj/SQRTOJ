from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from lxml.html import fromstring

from judge.models import Contest, Judge, Language, ProblemBookmark, Submission, SubmissionSource
from judge.models.tests.util import create_contest, create_contest_participation, create_contest_problem, \
    create_organization, create_problem, create_problem_type, create_user
from judge.utils.practice import PracticeHistory, practice_attempts
from judge.views.problem import ProblemCatalogue


class PersonalPracticeTests(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.solver = create_user('solver')
        cls.other = create_user('other')
        cls.profile = cls.solver.profile
        cls.language = Language.objects.get(key='CPP17')
        cls.topic = create_problem_type('arrays')
        cls.first = create_problem('range1', is_public=True, types=['arrays'], points=10, allowed_languages=['CPP17'])
        cls.second = create_problem('range2', is_public=True, points=20)
        cls.private = create_problem('private', is_public=False, authors=['solver'])
        cls.judge = Judge.objects.create(name='test', online=True)
        cls.judge.problems.add(cls.first)
        cls.judge.runtimes.add(cls.language)
        cls.index = reverse('problem_list')
        cls.random = reverse('problem_random')
        cls.bookmark = reverse('problem_bookmark')
        cls.statement = cls.first.get_absolute_url()
        cls.saved = cls.index + '?saved=1'

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.client.force_login(self.solver)

    def attempt(self, problem=None, source=None, **kwargs):
        fields = {
            'problem': problem or self.first, 'user': self.profile, 'language': self.language,
            'result': 'WA', 'status': 'D', 'case_points': 50, 'case_total': 100,
        }
        submission = Submission.objects.create(**{**fields, **kwargs})
        if source is not None:
            SubmissionSource.objects.create(submission=submission, source=source)
        return submission

    def change(self, **fields):
        return self.client.post(self.bookmark, {'owner': self.profile.pk, **fields},
                                HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def codes(self, **filters):
        response = self.client.get(self.index, filters)
        self.assertEqual(response.status_code, 200)
        return [problem.code for problem in response.context_data['problems']]

    def test_guest_routes_require_login_and_mutations_require_csrf(self):
        self.client.logout()
        for path in (self.index, self.statement):
            self.assertNotContains(self.client.get(path), 'bookmark-form')
        for url in (self.saved, self.random + '?saved=1&search=range'):
            self.assertEqual(parse_qs(urlparse(self.client.get(url).url).query), {'next': [url]})
        self.assertEqual(self.change(save='range1').status_code, 401)
        self.assertEqual(self.client.post(self.bookmark, {'save': 'range1'}).status_code, 302)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.solver)
        data = {'owner': self.profile.pk, 'save': 'range1'}
        self.assertEqual(client.get(self.bookmark).status_code, 405)
        self.assertEqual(client.post(self.bookmark, data).status_code, 403)
        self.assertFalse(ProblemBookmark.objects.exists())
        form = fromstring(client.get(self.index).content).get_element_by_id('bookmark-form')
        data['csrfmiddlewaretoken'] = form.xpath('./input[@name="csrfmiddlewaretoken"]/@value')[0]
        self.assertEqual(client.post(form.get('action'), data).status_code, 302)
        self.assertTrue(ProblemBookmark.objects.filter(profile=self.profile, problem=self.first).exists())

    def test_only_one_explicit_action_and_current_owner_are_accepted(self):
        for invalid in ({}, {'save': 'range1', 'remove': 'range2'}, {'save': ['range1', 'range2']}):
            self.assertEqual(self.change(**invalid).status_code, 400)
        self.assertEqual(self.change(owner='', save='range1').status_code, 403)
        for _ in range(2):
            self.assertEqual(self.change(save='range1').json(), {'saved': True, 'code': 'range1'})
        self.assertEqual(ProblemBookmark.objects.count(), 1)
        self.assertContains(self.client.get(self.statement), 'name="remove" value="range1"')
        self.client.force_login(self.other)
        self.assertEqual(self.change(remove='range1').status_code, 403)
        self.assertEqual(self.change(save='range2').status_code, 403)
        self.assertEqual(self.codes(saved=1), [])
        self.assertNotContains(self.client.get(self.statement), 'name="remove" value="range1"')
        self.assertEqual(self.change(owner=self.other.profile.pk, save='range1').status_code, 200)
        self.client.force_login(self.solver)
        for _ in range(2):
            self.assertEqual(self.change(remove='range1').json(), {'saved': False, 'code': 'range1'})
        self.assertEqual(ProblemBookmark.objects.get().profile, self.other.profile)

    def test_access_is_checked_again_on_each_page_and_write(self):
        self.change(save='range1')
        self.change(save='range2')
        self.first.is_public = False
        self.first.save(update_fields=['is_public'])
        self.second.is_organization_private = True
        self.second.save(update_fields=['is_organization_private'])
        self.assertEqual(self.codes(saved=1), [])
        for code in ('private', 'range1', 'range2', 'missing'):
            self.assertEqual(self.change(save=code).status_code, 404)
            self.assertEqual(self.change(remove=code).status_code, 404)
        self.assertNotContains(self.client.get(self.index), 'id="bookmark-private"')
        self.assertNotContains(self.client.get(self.private.get_absolute_url()), 'bookmark-form')

    def assert_practice_hidden(self, **headers):
        for url in (self.index, self.statement):
            page = self.client.get(url, **headers)
            self.assertNotContains(page, 'bookmark-form')
            self.assertNotContains(page, 'href="%s"' % self.saved)
            self.assertNotContains(page, 'class="attempt-count')
        self.assertNotContains(self.client.get(self.index, **headers), '?list=')
        self.assertNotContains(self.client.get(self.statement + '?list=1', **headers), 'class="problem-navigation"')
        request = {'owner': self.profile.pk, 'save': self.first.code}
        self.assertEqual(self.client.post(self.bookmark, request, **headers).status_code, 403)
        self.assertFalse(ProblemBookmark.objects.exists())

    def test_contest_does_not_show_practice_controls(self):
        self.attempt()
        contest = create_contest('contest', is_visible=True)
        create_contest_problem(contest, self.first)
        self.profile.current_contest = create_contest_participation(contest, self.profile)
        self.profile.save(update_fields=['current_contest'])
        self.assert_practice_hidden()

    @override_settings(VNOJ_OFFICIAL_CONTEST_MODE=True)
    def test_official_mode(self):
        self.assert_practice_hidden()

    @override_settings(ALLOWED_HOSTS=['school.test'], VNOJ_IGNORED_ORGANIZATION_SUBDOMAINS=(),
                       MIDDLEWARE=[*settings.MIDDLEWARE, 'judge.middleware.OrganizationSubdomainMiddleware'])
    def test_organization_subdomain(self):
        create_organization('school')
        self.assert_practice_hidden(HTTP_HOST='school.test')

    @patch.object(ProblemCatalogue, 'paginate_by', 1)
    def test_no_script_returns_only_to_local_pages_and_recovers_empty_last_page(self):
        data = {'owner': self.profile.pk, 'save': 'range1', 'origin': 'statement', 'next': '//example.test/'}
        self.assertEqual(self.client.post(self.bookmark, data).url, self.statement + '#bookmark-range1')
        data.update(save='range2', origin='list')
        query = '?saved=1&order=code&page=2'
        response = self.client.post(self.bookmark + query, data)
        self.assertEqual(response.url, self.index + query + '#bookmark-range2')
        result = self.client.get(response.url)
        self.assertEqual(result.context_data['problems'][0], self.second)
        self.assertIn('saved=1', result.context_data['sort_links']['points'])
        self.assertIn('saved=1', fromstring(result.content).get_element_by_id('bookmark-form').get('action'))
        result = self.client.post(self.bookmark + query, {'owner': self.profile.pk, 'remove': 'range2'})
        self.assertEqual(result.url, self.index + query + '#filter-form')
        remaining = self.client.get(result.url)
        self.assertContains(remaining, 'id="bookmark-range1"')
        self.assertEqual(remaining.context_data['page_obj'].number, 1)
        self.assertContains(self.client.get(self.index + query), 'id="bookmark-range1"')
        self.change(remove='range1')
        self.assertContains(self.client.get(self.saved), 'No saved problems yet.')
        self.assertContains(self.client.get(self.index + query), 'No saved problems yet.')
        self.assertEqual(self.client.get(self.index, {'page': 999}).status_code, 404)

    def test_saved_link_carries_the_displayed_preferences(self):
        self.client.post(self.index, {'filter_form': '1', 'show_types': '1', 'progress': 'unsolved'})
        page = self.client.get(self.index, {'order': '-points'})
        query = parse_qs(urlparse(page.context_data['saved_filter_url']).query)
        self.assertEqual(query, {'order': ['-points'], 'saved': ['1'], 'show_types': ['1'], 'hide_solved': ['1']})

    def test_plain_search_has_direct_clear_action_and_accessible_table_orientation(self):
        page = self.client.get(self.index, {'search': 'range'})
        document = fromstring(page.content)
        clear, = document.xpath('//button[@name="remove" and @value="search"]')
        self.assertEqual(clear.get('aria-label'), 'Clear search')
        self.assertEqual(document.get_element_by_id('problem-table').get('aria-labelledby'), 'problem-table-caption')
        self.assertIn('Problems (2)', document.get_element_by_id('problem-table-caption').text_content())
        self.assertContains(page, 'role="status" aria-live="polite"')
        filtered = self.client.post(self.index, {'filter_form': '1', 'search': 'range', 'remove': 'search'})
        self.assertRedirects(filtered, self.index)

    def test_clear_search_stays_in_summary_when_other_filters_are_active(self):
        page = fromstring(self.client.get(self.index, {'search': 'range', 'category': 999}).content)
        self.assertFalse(page.xpath('//div[contains(@class, "query-bar")]//button[@value="search"]'))
        self.assertTrue(page.xpath('//div[contains(@class, "applied-filters")]//button[@value="search"]'))

    def test_leaving_saved_uses_the_rendered_preferences_even_after_another_tab_changes_them(self):
        self.change(save='range1')
        self.attempt(result='AC', case_points=100)
        saved = self.client.get(self.saved + '&order=code')
        back = saved.context_data['saved_filter_url']
        self.client.post(self.index, {'filter_form': '1', 'progress': 'unsolved', 'show_types': '1'})
        catalogue = self.client.get(back)
        self.assertContains(catalogue, 'id="problem-row-range1"')
        self.assertEqual(catalogue.context_data['order'], 'code')
        self.assertFalse(catalogue.context_data['show_types'])
        self.assertTrue(self.client.session['hide_solved'])

    def test_saved_filters_do_not_overwrite_or_restore_unrelated_catalogue_preferences(self):
        self.change(save='range1')
        self.attempt(result='AC', case_points=100)
        self.client.post(self.index, {'filter_form': '1', 'show_types': '1', 'progress': 'unsolved'})
        page = self.client.get(self.saved + '&order=code')
        self.assertContains(page, 'id="bookmark-range1"')
        catalogue = self.client.get(page.context_data['saved_filter_url'])
        self.assertContains(catalogue, 'id="bookmark-range1"')
        self.assertFalse(catalogue.context_data['show_types'])
        self.assertEqual(catalogue.context_data['order'], 'code')
        form = {'filter_form': '1', 'saved': '1', 'progress': 'solved', 'has_public_editorial': '1'}
        filtered = self.client.post(self.index, form, follow=True)
        self.assertContains(filtered, 'No saved problems match these filters.')
        self.assertTrue(self.client.session['hide_solved'])
        self.assertTrue(self.client.session['show_types'])
        self.assertNotIn('has_public_editorial', self.client.session)
        self.assertNotContains(self.client.get(self.index), 'id="bookmark-range1"')
        self.change(remove='range1')
        empty = fromstring(self.client.get(self.saved).content)
        all_link = empty.xpath('//div[contains(@class, "problem-empty")]/a/@href')[0]
        self.assertContains(self.client.get(all_link), 'id="bookmark-range1"')

    @patch.object(ProblemCatalogue, 'paginate_by', 1)
    def test_no_script_removal_retains_the_same_page_when_it_still_exists(self):
        third = create_problem('range3', is_public=True)
        for problem in (self.first, self.second, third):
            self.change(save=problem.code)
        page = self.client.post(self.bookmark + '?saved=1&order=code&page=2',
                                {'owner': self.profile.pk, 'remove': 'range2'}, follow=True)
        self.assertEqual(page.context_data['page_obj'].number, 2)
        self.assertContains(page, 'id="bookmark-range3"')
        self.assertNotContains(page, 'id="bookmark-range1"')

    def test_saved_composes_with_filters_and_random_without_sticking_in_the_session(self):
        self.change(save='range1')
        self.attempt()
        self.client.post(self.index, {'filter_form': '1', 'show_types': '1', 'progress': 'unsolved'})
        form = {'filter_form': '1', 'progress': 'attempted', 'search': 'range', 'saved': '1',
                'order': 'points', 'point_start': '10', 'type': self.topic.pk}
        page = self.client.post(self.index, form, follow=True)
        self.assertEqual(list(page.context_data['problems']), [self.first])
        self.assertNotIn('saved', self.client.session)
        self.assertNotIn('saved', page.context_data['saved_filter_url'])
        self.assertContains(page, 'name="saved" value="1"')
        empty = self.client.post(self.index, {**form, 'search': 'missing'}, follow=True)
        self.assertContains(empty, 'No saved problems match these filters.')
        result = self.client.post(self.index, {**form, 'remove': 'search'})
        self.assertEqual(parse_qs(urlparse(result.url).query),
                         {key: [str(value)] for key, value in form.items() if key not in ('filter_form', 'search')})
        response = self.client.post(self.index, {**form, 'random': ''}, follow=True)
        self.assertEqual(response.request['PATH_INFO'], self.statement)
        self.assertEqual(parse_qs(response.request['QUERY_STRING']), {
            'list': ['1'], **{key: [str(value)] for key, value in form.items() if key != 'filter_form'},
        })
        self.assertEqual(self.client.get(self.random + '?saved=1&search=range2').url, self.saved + '&search=range2')
        cleared = self.client.post(self.index, {**form, 'clear': ''}, follow=True)
        self.assertRedirects(cleared, self.saved)
        self.assertEqual(list(cleared.context_data['problems']), [self.first])
        self.assertFalse(cleared.context_data['filter_active'])
        self.assertTrue(self.client.session['hide_solved'])
        self.assertTrue(self.client.session['show_types'])

    def test_saved_heading_and_return_link_keep_the_search(self):
        page = fromstring(self.client.get(self.saved + '&search=range').content)
        self.assertEqual(page.xpath('string(//h1)'), 'Saved problems')
        self.assertIn('Saved problems', page.xpath('string(//title)'))
        link, = page.xpath('//a[@class="saved-link"]')
        self.assertIn('Problem list', link.text_content())
        self.assertEqual(link.get('href'), self.index + '?search=range')
        self.assertIsNone(link.get('aria-current'))

    @patch.object(ProblemCatalogue, 'paginate_by', 1)
    def test_bookmark_fallback_recovers_the_saved_list_after_removal_and_undo(self):
        self.change(save=self.first.code)
        self.change(save=self.second.code)
        page = self.client.get(self.saved + '&page=2&order=code')
        href = fromstring(page.content).get_element_by_id('problem-row-range2').get('href')
        statement = self.client.get(href)
        nav = statement.context_data['navigation']
        self.assertEqual((nav['position'], nav['count']), (2, 2))
        self.assertIn('page=2', nav['back'])
        action = fromstring(statement.content).get_element_by_id('bookmark-form').get('action')
        data = {'origin': 'statement', 'owner': self.profile.pk}
        result = self.client.post(action, {**data, 'remove': self.second.code})
        self.assertEqual(result.url, href + '#bookmark-range2')
        removed = self.client.get(result.url)
        self.assertContains(removed, 'This problem is no longer in the list.')
        self.assertNotContains(removed, 'class="problem-position"')
        back = self.client.get(removed.context_data['navigation']['back'])
        self.assertTrue(back.context_data['saved'])
        self.assertEqual(back.context_data['page_obj'].number, 1)
        self.assertEqual(list(back.context_data['problems']), [self.first])
        self.assertNotIn('page=', back.context_data['sort_links']['code'])
        action = fromstring(removed.content).get_element_by_id('bookmark-form').get('action')
        restored = self.client.post(action, {**data, 'save': self.second.code}, follow=True)
        self.assertEqual(restored.context_data['navigation'], nav)

    def test_saved_and_private_neighbours_are_rebuilt_for_the_current_viewer(self):
        for problem in (self.first, self.second):
            self.change(save=problem.code)
        path = self.statement + '?list=1&order=code&saved=1'
        self.assertEqual(self.client.get(path).context_data['navigation']['following_code'], self.second.code)
        catalogue = self.statement + '?list=2&order=code'
        self.assertEqual(self.client.get(catalogue).context_data['navigation']['previous_code'], self.private.code)
        self.client.force_login(self.other)
        nav = self.client.get(path).context_data['navigation']
        self.assertEqual((nav['count'], nav['position'], nav['following']), (0, None, None))
        self.assertNotContains(self.client.get(catalogue), '/problem/private')
        self.assertEqual(self.client.get(self.private.get_absolute_url() + '?list=1').status_code, 404)
        self.client.logout()
        self.assertNotContains(self.client.get(path), 'class="problem-navigation"')

    def test_guest_login_and_editor_use_the_same_local_statement(self):
        self.client.logout()
        query = '?list=1&search=range&order=code'
        statement = self.statement + query
        guest = fromstring(self.client.get(statement + '&next=//example.test').content)
        login, = guest.xpath('//a[contains(@class,"statement-submit")]/@href')
        self.assertEqual(urlparse(login).path, reverse('auth_login'))
        editor = reverse('problem_submit', args=[self.first.code]) + query
        self.assertEqual(parse_qs(urlparse(login).query), {'next': [editor]})
        self.client.force_login(self.solver)
        attempt = self.attempt(source='int main() {}')
        resume = reverse('problem_submit', args=[self.first.code, attempt.pk]) + query
        links = fromstring(self.client.get(statement).content).xpath('//main//a/@href')
        self.assertIn(editor, links)
        self.assertIn(resume, links)
        for url in (editor, resume):
            page = fromstring(self.client.get(url).content)
            self.assertEqual(page.xpath('//div[@class="solution-title"]//a/@href')[0], statement)
        self.judge.online = False
        self.judge.save(update_fields=['online'])
        page = fromstring(self.client.get(editor).content)
        self.assertIn(statement, page.xpath('//form[@id="problem_submit"]//a/@href'))
        self.assertEqual(Submission.objects.count(), 1)

    def test_attempt_order_follows_new_results_and_drops_a_completed_problem(self):
        self.attempt(self.second)
        self.attempt(self.first)
        path = self.statement + '?list=1&progress=attempted'
        nav = self.client.get(path).context_data['navigation']
        self.assertEqual(nav['following'], self.second.get_absolute_url() + '?list=2&progress=attempted')
        self.attempt(self.second)
        moved = self.client.get(path).context_data['navigation']
        self.assertEqual((moved['position'], moved['previous_code'], moved['following']), (2, self.second.code, None))
        self.attempt(result='AC', case_points=100)
        missing = self.client.get(path).context_data['navigation']
        self.assertIsNone(missing['position'])
        back = self.client.get(missing['back'])
        self.assertContains(back, 'This problem is no longer in the list.')
        self.assertEqual(list(back.context_data['problems']), [self.second])

    def test_staff_saved_tab_is_the_only_current_tab(self):
        self.solver.is_superuser = self.solver.is_staff = True
        self.solver.save(update_fields=['is_superuser', 'is_staff'])
        path = self.saved + '&search=range&order=code'
        page = fromstring(self.client.get(path).content)
        self.assertEqual(page.xpath('string(//h1)'), 'Saved problems')
        self.assertEqual(page.xpath('//li[contains(@class,"tab active")]/a/@class'), ['saved-link'])
        self.assertEqual(page.xpath('//a[@class="saved-link" and @aria-current="page"]/@href'), [path])
        self.assertEqual(page.xpath('//li[@class="tab"]/a[normalize-space(.)="List"]/@href'),
                         [self.index + '?search=range&order=code'])

    def test_long_scores_keep_the_exact_points_in_the_report_link(self):
        result = self.attempt(case_points=123456789.987, case_total=1234567890.125)
        self.attempt(self.second)
        for path in (self.index, self.statement):
            with self.subTest(path=path):
                page = fromstring(self.client.get(path).content)
                score, = page.xpath('//span[contains(@class,"wide-score")]')
                self.assertEqual(score.text_content(), '123456789.987/1234567890.125')
                self.assertEqual(score.getparent().get('href'), reverse('submission_status', args=[result.pk]))
                self.assertEqual(score.text, '123456789.987/')
                self.assertEqual(score[0].tag, 'wbr')

    def test_latest_order_and_score_ties_are_deterministic(self):
        second = self.attempt(self.second)
        first = self.attempt()
        Submission.objects.filter(pk__in=[first.pk, second.pk]).update(date=timezone.now())
        self.assertEqual(self.codes(progress='attempted'), ['range1', 'range2'])
        self.assertEqual(self.codes(progress='attempted', order='last_attempt'), ['range2', 'range1'])
        self.assertEqual(self.codes(progress='attempted', order='-points'), ['range2', 'range1'])
        self.assertEqual(self.codes(progress='attempted', order='invalid'), ['range1', 'range2'])
        later = self.attempt(self.second)
        self.assertEqual(self.codes(progress='attempted'), ['range2', 'range1'])
        page = self.client.get(self.index, {'progress': 'attempted'})
        self.assertEqual(page.context_data['order'], '-last_attempt')
        self.assertEqual(page.context_data['reports'][self.second.pk], later)
        self.assertEqual(self.client.get(self.index).context_data['order'], '-date')
        self.assertEqual(self.client.get(self.second.get_absolute_url()).context_data['attempt']['best'], later)

    @patch.object(ProblemCatalogue, 'paginate_by', 2)
    def test_recent_order_uses_one_history_for_sort_progress_and_page_reports(self):
        third = create_problem('range3', is_public=True)
        self.assertEqual(self.codes(order='-last_attempt', search='range'), ['range1', 'range2'])
        first = self.attempt()
        latest = self.attempt(self.second)
        imported = self.attempt()
        Submission.objects.filter(pk=imported.pk).update(date=first.date - timedelta(days=2))
        self.attempt(third, user=self.other.profile)
        self.attempt(self.first, is_pretested=True)
        for order, expected in (('-last_attempt', ['range2', 'range1']), ('last_attempt', ['range1', 'range2'])):
            with self.subTest(order=order):
                query = {'order': order, 'search': 'range'}
                self.assertEqual(self.codes(**query), expected)
                self.assertEqual(self.codes(**query, page=2), ['range3'])
        with CaptureQueriesContext(connection) as queries:
            page = self.client.get(self.index, {'progress': 'attempted'})
        self.assertEqual(page.context_data['reports'], {self.first.pk: first, self.second.pk: latest})
        self.assertEqual(page.context_data['paginator'].count, 2)
        # A sparse history must not cause a reverse scan of all submissions for each catalogue row.
        for query in queries:
            if 'judge_problem' in query['sql']:
                self.assertNotIn('judge_submission', query['sql'])

    def test_latest_and_best_use_different_links_and_respect_relative_scores(self):
        best = self.attempt(result='AC', case_points=7, case_total=8)
        latest = self.attempt()
        self.attempt(user=self.other.profile, result='AC', case_points=100)
        page = self.client.get(self.statement)
        summary = page.context_data['attempt']
        self.assertEqual(summary['latest'], latest)
        self.assertEqual(summary['best'], best)
        self.assertEqual(summary['count'], 2)
        self.assertFalse(summary['solved'])
        self.assertContains(page, '2 attempts')
        self.assertContains(self.client.get(self.statement, HTTP_ACCEPT_LANGUAGE='vi'), '2 lần nộp')
        progress = fromstring(page.content).xpath('//*[@class="problem-progress"]')[0]
        self.assertEqual(progress.xpath('.//a[@data-outcome="WA"]/@href'),
                         [reverse('submission_status', args=[latest.pk])])
        self.assertIn('50/100', progress.text_content())
        self.assertIn('7/8', progress.text_content())
        self.assertIn(reverse('submission_status', args=[best.pk]), progress.xpath('.//a/@href'))
        self.assertIn(reverse('user_submissions', args=['range1', 'solver']), progress.xpath('.//a/@href'))

    def test_partial_credit_and_failed_retry_do_not_overwrite_solved_status(self):
        self.attempt(result='AC')
        page = self.client.get(self.index, {'progress': 'attempted'})
        partial = fromstring(page.content).xpath('//a[@data-outcome="_AC"]')[0].text_content()
        self.assertIn('PA', partial)
        self.assertIn('50/100', partial)
        accepted = self.attempt(result='AC', case_points=100)
        latest = self.attempt(result='WA', case_points=10)
        self.assertEqual(self.codes(progress='attempted'), [])
        page = self.client.get(self.index, {'progress': 'solved'})
        self.assertContains(page, 'class="previously-solved"')
        self.assertEqual(page.context_data['reports'][self.first.pk], latest)
        self.assertEqual(self.client.get(self.statement).context_data['attempt']['best'], accepted)

    def test_pending_rejudge_or_error_cannot_display_an_old_score(self):
        for status in ('QU', 'P', 'G', 'CE', 'IE', 'AB'):
            with self.subTest(status=status):
                current = self.attempt(status=status, result='AC', case_points=100)
                response = self.client.get(self.index, {'progress': 'attempted'})
                report = fromstring(response.content).xpath('//a[@data-outcome=$value]', value=status)[0]
                self.assertNotIn('Accepted', report.text_content())
                self.assertNotIn('100/100', report.text_content())
                self.assertEqual(response.context_data['reports'][self.first.pk], current)
                self.assertIsNone(self.client.get(self.statement).context_data['attempt']['best'])
        self.assertEqual(self.codes(progress='solved'), [])

    def test_hidden_scores_pretests_and_frozen_results_never_appear_in_practice(self):
        yesterday = timezone.now() - timedelta(days=1)
        released = create_contest('released', is_visible=True, end_time=yesterday)
        visible = self.attempt(contest_object=released, source='released')
        for contest in [
            create_contest('hidden', is_visible=True, scoreboard_visibility=Contest.SCOREBOARD_HIDDEN),
            create_contest('frozen', is_visible=True, format_name='icpc', end_time=yesterday, frozen_last_minutes=20),
            create_contest('unlisted', is_visible=False, end_time=yesterday),
        ]:
            self.attempt(contest_object=contest, source='hidden', result='AC', case_points=100)
        self.attempt(is_pretested=True, result='AC', case_points=100, source='pretest')
        self.attempt(self.second, is_pretested=True)
        self.assertEqual(self.codes(progress='solved'), [])
        self.assertEqual(self.codes(progress='attempted'), ['range1'])
        self.assertEqual(self.client.get(self.index).context_data['reports'], {self.first.pk: visible})
        summary = self.client.get(self.statement).context_data['attempt']
        self.assertEqual(summary['count'], 1)
        self.assertEqual(summary['latest'], visible)
        self.assertEqual(summary['best'], visible)
        self.assertEqual(summary['resume'], visible.pk)

    @patch('judge.models.submission.Submission.judge')
    def test_continue_edits_the_latest_eligible_source_without_submitting(self, judge):
        mine = self.attempt(source='int main() { return 42; }')
        self.attempt(source='')
        self.attempt()
        self.attempt(user=self.other.profile, source='other source')
        unsupported = Language.objects.exclude(pk=self.language.pk).first()
        self.attempt(language=unsupported, source='unsupported')
        self.first.allowed_languages.add(unsupported)
        self.assertEqual(self.client.get(self.statement).context_data['attempt']['resume'], mine.pk)
        unsupported.file_only = True
        unsupported.save(update_fields=['file_only'])
        self.judge.runtimes.add(unsupported)
        page = self.client.get(self.statement)
        resume = reverse('problem_submit', args=[self.first.code, mine.pk])
        new = reverse('problem_submit', args=[self.first.code])
        self.assertEqual(page.context_data['attempt']['resume'], mine.pk)
        self.assertNotContains(page, 'return 42')
        self.assertContains(page, 'href="%s"' % resume)
        self.assertContains(page, 'href="%s"' % new)
        editor = self.client.get(resume)
        self.assertEqual(editor.context_data['form'].initial['source'], mine.source.source)
        self.assertEqual(editor.context_data['form'].initial['language'], self.language)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(resume).status_code, 403)
        judge.assert_not_called()

    def test_no_dead_ends_when_source_judge_or_submission_permission_is_missing(self):
        self.attempt()
        self.assertNotContains(self.client.get(self.statement), 'resume-solution')
        self.attempt(source='own source')
        self.judge.online = False
        self.judge.save(update_fields=['online'])
        page = self.client.get(self.statement)
        self.assertContains(page, 'No judge is available')
        self.assertIsNone(page.context_data['attempt']['resume'])
        self.judge.online = True
        self.judge.save(update_fields=['online'])
        self.first.banned_users.add(self.profile)
        page = self.client.get(self.statement)
        self.assertNotContains(page, 'resume-solution')
        self.assertNotContains(page, 'href="%s"' % reverse('problem_submit', args=[self.first.code]))
        self.assertContains(page, 'You cannot submit solutions')
        self.assertContains(page, 'id="bookmark-range1"')

    def test_reports_are_batched_without_fetching_any_source_or_compile_errors(self):
        problems = [self.first, self.second] + [create_problem('row%d' % i, is_public=True) for i in range(8)]
        for problem in problems:
            self.attempt(problem, source='hidden text', error='compile error')
        for count in (1, len(problems)):
            with self.subTest(count=count), CaptureQueriesContext(connection) as queries:
                page = problems[:count]
                visible = practice_attempts(self.profile, [problem.pk for problem in page])
                results = PracticeHistory(visible).page_context(page)['reports']
                self.assertEqual(len(results), count)
                self.assertTrue(all(row.has_case_score and row.display_outcome == 'WA' for row in results.values()))
            self.assertEqual(len(queries), 3)
            for query in queries:
                self.assertNotIn('judge_submissionsource', query['sql'])
                self.assertNotIn('error', query['sql'])
