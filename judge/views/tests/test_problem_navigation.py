from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.db import connection
from django.db.utils import ProgrammingError
from django.test import RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import resolve, reverse
from lxml.html import fromstring

from judge.models import Problem, ProblemTranslation
from judge.models.tests.util import create_problem, create_problem_type, create_solution, create_user
from judge.views.problem import ProblemCatalogue, problem_navigation


class ProblemNavigationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.index = reverse('problem_list')
        cls.problems = [create_problem('row%02d' % i, is_public=True) for i in range(1, 56)]
        cls.target = cls.problems[50]
        cls.statement = cls.target.get_absolute_url()
        cls.trail = cls.statement + '?list=51&search=row&order=code'

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def document(self, url, **headers):
        response = self.client.get(url, **headers)
        self.assertEqual(response.status_code, 200)
        return fromstring(response.content)

    def test_follow_links_in_both_directions_across_pages(self):
        first = self.document(self.index + '?order=code&search=row')
        fiftieth = first.get_element_by_id('problem-row-row50').get('href')
        self.assertURLEqual(fiftieth, '/problem/row50?list=50&order=code&search=row')
        forward, = self.document(fiftieth).xpath('//nav//a[@rel="next"]/@href')
        self.assertURLEqual(forward, self.trail)
        detail = self.document(forward)
        self.assertEqual(detail.xpath('//nav//a[@rel="prev"]/@href'), [fiftieth])
        self.assertEqual(detail.xpath('string(//span[@class="problem-position"]/strong)'), '51')
        back, = detail.xpath('//a[@class="problem-return"]/@href')
        self.assertURLEqual(back, self.index + '?page=2&order=code&search=row&at=row51#problem-row-row51')
        page = self.document(back)
        self.assertEqual(page.get_element_by_id(urlsplit(back).fragment).get('href'), forward)
        self.assertEqual(len(page.xpath('//td[@class="problem-name"]')), 5)
        self.assertFalse(page.xpath('//th//a[contains(@href, "at=")]'))
        self.assertFalse(page.xpath('//ul[@class="pagination"]//a[contains(@href, "at=")]'))
        for document, code, missing in ((first, 'row01', 'prev'), (page, 'row55', 'next')):
            link = document.get_element_by_id('problem-row-' + code).get('href')
            self.assertFalse(self.document(link).xpath('//nav//a[@rel=$rel]', rel=missing))

    def test_moved_and_missing_results_are_not_replaced_by_unrelated_problems(self):
        old_return = self.client.get(self.trail).context_data['navigation']['back']
        Problem.objects.filter(code__in=['row01', 'row02']).update(is_public=False)
        moved = self.client.get(self.trail).context_data['navigation']
        self.assertEqual((moved['position'], moved['count']), (49, 53))
        self.assertEqual((moved['previous_code'], moved['following_code']), ('row50', 'row52'))
        self.assertNotIn('page=', moved['back'])
        returned = self.client.get(old_return)
        self.assertEqual(returned.context_data['page_obj'].number, 1)
        self.assertNotIn('page=', returned.context_data['sort_links']['points'])
        self.assertContains(returned, 'id="problem-row-row51"')
        Problem.objects.filter(code__gte='row51').update(is_public=False)
        denied = self.client.get(self.trail)
        self.assertEqual(denied.status_code, 404)
        recovery, = fromstring(denied.content).xpath('//main//a[contains(@href,"at=row51")]/@href')
        self.assertEqual(recovery, old_return)
        page = self.client.get(recovery)
        self.assertEqual(page.context_data['page_obj'].number, 1)
        self.assertContains(page, 'This problem is no longer in the list.')
        self.assertNotContains(page, 'href="/problem/row51')
        self.assertEqual(self.client.get(self.index + '?page=2').status_code, 404)

    def test_bad_row_hints_do_not_create_a_second_dead_end(self):
        response = self.client.get('/problem/not-a-code?list=9999&search=row&order=code')
        self.assertEqual(response.status_code, 404)
        link, = fromstring(response.content).xpath('//main//a[starts-with(@href,"/problems/")]/@href')
        self.assertURLEqual(link, self.index + '?search=row&order=code')
        self.assertEqual(self.client.get(link).status_code, 200)
        for hint in ('at=row01&at=row51', 'at=not-a-code', 'at=' + 'a' * 33):
            with self.subTest(hint=hint):
                self.assertEqual(self.client.get(self.index + '?page=99&' + hint).status_code, 404)

    def test_unicode_and_reserved_characters_round_trip_as_one_search(self):
        name = 'C++ & tỉ lệ 50% + #1? list=3'
        Problem.objects.filter(pk=self.target.pk).update(name=name)
        result = self.client.get(self.index, {'search': name})
        link = fromstring(result.content).get_element_by_id('problem-row-row51').get('href')
        self.assertEqual(parse_qs(urlsplit(link).query), {'search': [name], 'list': ['1']})
        back = self.client.get(link).context_data['navigation']['back']
        self.assertEqual(self.client.get(back).context_data['search_query'], name)
        self.assertEqual(urlsplit(back).fragment, 'problem-row-row51')

    def test_another_tab_cannot_reapply_preferences_to_an_explicit_list(self):
        self.client.force_login(create_user('solver'))
        href = self.document(self.index + '?page=2&order=code').get_element_by_id('problem-row-row51').get('href')
        self.client.post(self.index, {'filter_form': '1', 'show_types': '1', 'progress': 'unsolved'})
        back = self.client.get(href).context_data['navigation']['back']
        page = self.client.get(back).context_data
        for path in (back, page['sort_links']['points'], page['first_page_href']):
            result = self.client.get(path).context_data
            self.assertFalse(result['show_types'])
            self.assertFalse(result['hide_solved'])
        inherited = self.document(self.index + '?order=code').get_element_by_id('problem-row-row01').get('href')
        self.client.post(self.index, {'filter_form': '1', 'clear': ''})
        back = self.client.get(inherited).context_data['navigation']['back']
        page = self.client.get(back).context_data
        self.assertTrue(page['show_types'])
        self.assertTrue(page['hide_solved'])

    def test_all_sorts_retain_translations_ties_and_repeated_types(self):
        types = [create_problem_type(name) for name in ('sets', 'trees')]
        self.target.types.add(*types)
        self.problems[0].types.add(types[1])
        self.problems[1].types.add(types[0])
        create_solution(self.problems[1])
        ProblemTranslation.objects.create(problem=self.target, language='vi', name='AAA', description='A')
        filters = {'type': [item.pk for item in types], 'show_types': '1', 'search': 'row'}
        for order in ('name', '-name', 'type', '-editorial', 'group', 'points', 'date', 'user_count', '-ac_rate'):
            with self.subTest(order=order):
                page = self.client.get(self.index, {**filters, 'order': order}, HTTP_ACCEPT_LANGUAGE='vi')
                links = fromstring(page.content).xpath('//td[@class="problem-name"]/a/@href')
                self.assertEqual(len(links), 3)
                if order == 'name':
                    self.assertEqual(urlsplit(links[0]).path, self.statement)
                detail = self.client.get(links[1], HTTP_ACCEPT_LANGUAGE='vi')
                nav = detail.context_data['navigation']
                self.assertEqual((nav['previous'], nav['following']), (links[0], links[2]))
                self.assertEqual(parse_qs(urlsplit(nav['back']).query)['type'], [str(item.pk) for item in types])

    @patch('judge.views.problem.randrange', return_value=50)
    def test_random_uses_the_drawn_position_in_the_same_order(self, draw):
        random = reverse('problem_random')
        result = self.client.get(random, {'order': 'code', 'search': 'row', 'page': '2', 'next': '//invalid.test'})
        draw.assert_called_once_with(55)
        self.assertRedirects(result, self.trail)
        self.assertRedirects(self.client.get(random, {'search': 'nonexistent'}), self.index + '?search=nonexistent')
        empty = self.client.get(random, {'search': 'nonexistent', 'page': '2', 'at': 'row50', 'owner': '1'})
        self.assertRedirects(empty, self.index + '?search=nonexistent')

    def test_malformed_and_personal_hints_do_not_change_a_guest_statement(self):
        for query in ('', '?list=0', '?list=-1', '?list=10.5', '?list=3&list=4', '?list=9999999999',
                      '?list=2&saved=1', '?list=1&progress=solved', '?list=2&hide_solved=1',
                      '?list=1&order=-last_attempt', '?list=2&order=solved'):
            with self.subTest(query=query):
                self.assertNotContains(self.client.get(self.statement + query), 'class="problem-navigation"')
        page = self.document(self.trail + '&return_url=//elsewhere.test&owner=1&hide_solved=0&type=bad')
        nav, = page.xpath('//nav[@class="problem-navigation"]')
        for href in nav.xpath('.//a/@href'):
            self.assertTrue(href.startswith(('/problem/', '/problems/')))
            self.assertFalse(set(parse_qs(urlsplit(href).query)) - {'list', 'at', 'page', 'search', 'order'})
        self.assertEqual(nav.xpath('.//button/@data-copy-link'), [self.statement])
        self.assertEqual(urlsplit(page.xpath('string(//link[@rel="canonical"]/@href)')).query, '')

    @override_settings(ENABLE_FTS=True)
    @patch.object(ProblemCatalogue, 'apply_full_text', side_effect=ProgrammingError(1064, 'invalid syntax'))
    def test_a_bad_full_text_query_does_not_hide_the_statement(self, search):
        response = self.client.get(self.trail + '&full_text=1')
        self.assertNotContains(response, 'class="problem-navigation"')
        self.assertContains(response, 'row51')
        search.assert_called_once()

    def test_plain_entry_costs_nothing_and_adjacent_links_only_fetch_codes(self):
        for count, query in ((0, {}), (1, {'list': '1', 'search': 'row51'}), (55, {'list': 51, 'order': 'code'})):
            request = RequestFactory().get(self.statement, query)
            request.user = AnonymousUser()
            request.resolver_match = resolve(self.statement)
            request.in_contest = request.official_contest_mode = False
            request.LANGUAGE_CODE = 'en'
            with self.subTest(count=count), CaptureQueriesContext(connection) as queries:
                navigation = problem_navigation(request, self.target)
                self.assertEqual(len(queries), 2 if count else 0)
                if count:
                    self.assertEqual(navigation['count'], count)
                    self.assertIn('LIMIT ', queries[-1]['sql'])
                    self.assertNotIn('description', queries[-1]['sql'])
                    self.assertNotIn('judge_submission', queries[-1]['sql'])
                else:
                    self.assertIsNone(navigation)
