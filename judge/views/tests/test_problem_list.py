from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.core.cache import cache
from django.db.utils import ProgrammingError
from django.test import TestCase, override_settings
from django.urls import reverse
from lxml.html import fromstring

from judge.models import Language, Problem, Submission
from judge.models.tests.util import create_problem, create_problem_type, create_user


class PracticeFilterTestCase(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.url = reverse('problem_list')
        cls.arrays = create_problem_type('arrays')
        cls.graphs = create_problem_type('graphs')
        create_problem('range1', is_public=True, types=['arrays'], points=8.5)
        create_problem('range2', is_public=True, types=['graphs'], points=20)
        create_problem('other', is_public=True, types=['graphs'], points=10)

    def test_apply_combines_filters_and_keeps_both_types(self):
        filters = {
            'filter_form': '1', 'search': 'range', 'show_types': '1', 'order': '-points',
            'type': [self.arrays.pk, self.graphs.pk], 'point_start': '0', 'point_end': '10.5',
        }
        response = self.client.post(self.url, filters)
        query = parse_qs(urlparse(response.url).query)
        self.assertEqual(query['type'], [str(self.arrays.pk), str(self.graphs.pk)])
        self.assertNotIn('filter_form', query)
        result = self.client.get(response.url)
        link, = fromstring(result.content).xpath('//td[@class="problem-name"]/a/@href')
        self.assertEqual(urlparse(link).path, '/problem/range1')
        self.assertEqual(parse_qs(urlparse(link).query), {**query, 'list': ['1']})
        self.assertEqual(result.context_data['point_start'], 0)
        self.assertTrue(self.client.get(self.url + '?order=code').context_data['show_types'])

    def test_clear_forgets_preferences_and_search(self):
        self.client.post(self.url + '?show_types=1')
        self.assertTrue(self.client.get(self.url).context_data['show_types'])
        response = self.client.post(self.url, {'filter_form': '1', 'search': 'range', 'clear': ''})
        self.assertRedirects(response, self.url)
        self.assertFalse(self.client.get(self.url).context_data['show_types'])

    def test_progress_shortcuts_work_without_opening_filters_or_running_scripts(self):
        self.assertNotContains(self.client.get(self.url), 'class="practice-progress"')
        self.client.force_login(create_user('solver'))
        filters = {'filter_form': '1', 'search': 'range', 'order': '-points',
                   'type': [self.arrays.pk, self.graphs.pk], 'progress': 'unsolved'}
        page = self.client.post(self.url, filters, follow=True)
        form = fromstring(page.content).get_element_by_id('filter-form')
        buttons = form.xpath('./*[@class="practice-progress"]/button')
        self.assertEqual(len(buttons), 4)
        self.assertEqual([b.get('value') for b in buttons if b.get('aria-pressed') == 'true'], ['unsolved'])
        self.assertFalse(form.xpath('.//details//*[@name="progress"]'))
        self.assertEqual(form.xpath('./input[@name="current_progress"]/@value'), ['unsolved'])
        filters['current_progress'] = filters.pop('progress')
        self.assertEqual(self.client.post(self.url, filters).url, page.redirect_chain[0][0])
        attempted = self.client.post(self.url, {**filters, 'progress': 'attempted'}, follow=True)
        self.assertEqual(parse_qs(urlparse(attempted.redirect_chain[0][0]).query), {
            'type': [str(self.arrays.pk), str(self.graphs.pk)], 'search': ['range'],
            'order': ['-points'], 'progress': ['attempted'],
        })
        self.assertNotIn('hide_solved', self.client.session)
        self.assertContains(attempted, 'No problems match your filters.')
        result = self.client.post(self.url, {**filters, 'remove': 'progress'}, follow=True)
        self.assertEqual(result.context_data['paginator'].count, 2)
        self.assertFalse(result.context_data['progress'])
        self.assertFalse(result.context_data['hide_solved'])

    def test_remove_a_filter_retains_other_values_and_updates_remembered_choices(self):
        self.client.force_login(create_user('solver'))
        data = {
            'filter_form': '1', 'search': 'range', 'progress': 'unsolved', 'show_types': '1',
            'type': [self.arrays.pk, self.graphs.pk], 'point_start': '0', 'point_end': '12.5', 'order': '-points',
        }
        result = self.client.post(self.url, data, follow=True)
        doc = fromstring(result.content)
        actions = doc.xpath('//form[@id="filter-form"]//button[@name="remove" and @formnovalidate]')
        self.assertCountEqual([button.get('value') for button in actions], [
            'progress', 'search', 'points', 'type:%d' % self.arrays.pk, 'type:%d' % self.graphs.pk,
            'show_types', 'order',
        ])
        self.assertContains(result, '0–12.5')
        expected = parse_qs(urlparse(result.redirect_chain[0][0]).query)
        for choice, keys in [('points', ('point_start', 'point_end')), ('progress', ('hide_solved',)),
                             ('order', ('order',)), ('show_types', ('show_types',)), ('search', ('search',))]:
            response = self.client.post(self.url, {**data, 'remove': choice})
            self.assertEqual(parse_qs(urlparse(response.url).query),
                             {key: value for key, value in expected.items() if key not in keys})
            self.assertEqual(self.client.session.get('hide_solved', False), choice != 'progress')
            self.assertEqual(self.client.session.get('show_types', False), choice != 'show_types')
        remove = 'type:%d' % self.graphs.pk
        response = self.client.post(self.url, {**data, 'remove': remove})
        self.assertEqual(parse_qs(urlparse(response.url).query), {**expected, 'type': [str(self.arrays.pk)]})
        self.assertRedirects(self.client.post(self.url, {
            'filter_form': '1', 'type': [self.graphs.pk], 'remove': remove,
        }), self.url)

    def test_sort_by_type_resets_when_type_column_is_removed(self):
        data = {'filter_form': '1', 'show_types': '1', 'order': '-type', 'remove': 'show_types'}
        self.assertRedirects(self.client.post(self.url, data), self.url)

    @override_settings(ENABLE_FTS=False)
    def test_obsolete_choices_have_exits_and_disabled_filters_do_not_count(self):
        query = {'category': 0, 'type': [self.arrays.pk, 'bad', self.arrays.pk, 99999],
                 'full_text': '1', 'hide_solved': '1', 'order': '-type', 'point_start': '0'}
        response = self.client.get(self.url, query)
        self.assertEqual(response.context_data['filter_count'], 4)
        self.assertContains(response, 'No problems match your filters.')
        doc = fromstring(response.content)
        self.assertTrue(doc.xpath('//option[@value="0" and @selected and text()="Unavailable category"]'))
        self.assertTrue(doc.xpath('//input[@value="99999" and @checked]'))
        self.assertCountEqual(doc.xpath('//button[@name="remove"]/@value'), [
            'points', 'category', 'type:%d' % self.arrays.pk, 'type:99999',
        ])
        self.assertContains(response, 'Unavailable type #99999')
        valid = self.client.get(self.url, {'type': ['bad', self.arrays.pk]})
        self.assertEqual(fromstring(valid.content).xpath('//td[@class="problem-name"]/a/@href'), [
            '/problem/range1?list=1&type=%s' % self.arrays.pk,
        ])

    def test_random_does_not_drop_search_or_points(self):
        response = self.client.post(self.url, {
            'filter_form': '1', 'search': 'range', 'point_end': '10', 'random': '',
        }, follow=True)
        self.assertEqual(response.request['PATH_INFO'], '/problem/range1')

    @override_settings(ENABLE_FTS=True)
    @patch('judge.views.problem.ProblemList.apply_full_text')
    def test_full_text_error_keeps_the_search_and_filters(self, search):
        search.side_effect = ProgrammingError(1064, 'database details')
        filters = {'full_text': '1', 'search': 'range +', 'point_start': '8', 'type': self.arrays.pk}
        response = self.client.get(self.url, filters)
        self.assertContains(response, 'aria-describedby="search-error"', status_code=400)
        self.assertContains(response, 'value="range +"', status_code=400)
        self.assertNotContains(response, 'database details', status_code=400)
        self.assertEqual(response.context_data['selected_types'], [self.arrays.pk])
        self.assertEqual(response.context_data['point_start'], 8)
        second = self.client.get(self.url, {**filters, 'page': 2})
        self.assertContains(second, 'aria-describedby="search-error"', status_code=400)
        response = self.client.get(reverse('problem_random'), filters)
        self.assertEqual(urlparse(response.url).path, self.url)
        self.assertEqual(parse_qs(urlparse(response.url).query)['search'], ['range +'])

    def test_invalid_range_can_be_cleared(self):
        response = self.client.get(self.url, {'point_start': 10, 'point_end': 0})
        self.assertTrue(response.context_data['invalid_range'])
        self.assertContains(response, 'name="clear"')

    @override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
    def test_personal_progress_is_scoped_and_composes_with_filters(self):
        cache.clear()
        self.addCleanup(cache.clear)
        solver = create_user('solver')
        other = create_user('other')
        create_problem('private', is_public=False)
        for owner, code, result, points in [
            (solver, 'range1', 'WA', 0), (solver, 'range1', 'AC', 10), (solver, 'range2', 'AC', 5),
            (other, 'other', 'AC', 10), (solver, 'private', 'WA', 0),
        ]:
            Submission.objects.create(
                user=owner.profile, problem=Problem.objects.get(code=code), language=Language.objects.first(),
                status='D', result=result, case_points=points, case_total=10,
            )

        def visible(**filters):
            response = self.client.get(self.url, filters)
            return {problem.code for problem in response.context_data['problems']}

        all_public = {'range1', 'range2', 'other'}
        self.assertEqual(visible(progress='solved'), all_public)
        self.client.force_login(solver)
        self.assertEqual(visible(progress='solved'), {'range1'})
        self.assertEqual(visible(progress='attempted'), {'range2'})
        self.assertEqual(visible(progress='attempted', point_end=10), set())
        self.assertEqual(visible(progress='unknown'), all_public)
        self.assertEqual(visible(hide_solved=1), {'range2', 'other'})
        post = {'filter_form': '1', 'progress': 'unsolved'}
        self.assertRedirects(self.client.post(self.url, post), self.url + '?hide_solved=1')
        self.assertEqual(visible(), {'range2', 'other'})
        self.assertEqual(visible(progress='solved'), {'range1'})
        post.update(progress='attempted', random='')
        self.assertRedirects(self.client.post(self.url, post, follow=True), '/problem/range2?list=1&progress=attempted')
        self.assertEqual(visible(), all_public)

    def test_empty_results_have_one_visible_reset(self):
        page = self.client.get(self.url, {'search': 'absent'})
        self.assertContains(page, 'form="filter-form" name="clear"', count=1)
        # One inside the closed filters and one next to the empty state.
        self.assertContains(page, 'name="clear"', count=2)

    def test_acceptance_rate_does_not_round_to_a_false_endpoint(self):
        for value, text in [(0, '0%'), (0.01, '&lt;0.1%'), (99.8, '99.8%'), (99.99, '&gt;99.9%'), (100, '100%')]:
            with self.subTest(value=value):
                Problem.objects.filter(code='range1').update(ac_rate=value)
                page = self.client.get(self.url, {'search': 'range1'}, HTTP_ACCEPT_LANGUAGE='en')
                self.assertContains(page, 'class="compact-acceptance">%s AC' % text)
                self.assertContains(page, text, count=2)
