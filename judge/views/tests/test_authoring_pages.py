import json
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from lxml.html import fromstring

from judge.forms import ContestForm, ProblemEditForm
from judge.models import (ContestAnnouncement, ContestMoss, Language, ProblemClarification, ProblemTranslation, Tag,
                          TagData, TagGroup, TagProblem)
from judge.models.tests.util import (create_contest, create_contest_participation, create_contest_problem,
                                     create_organization, create_problem, create_user)
from judge.utils.codeforces_polygon import ImportPolygonError
from judge.utils.judge_api import APIError


@override_settings(VNOJ_UPLOAD_SCAN_MODE='disabled')
class PolygonImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = create_user('writer', user_permissions=['import_polygon_package', 'edit_own_problem'])
        cls.problem = create_problem('count', authors=['writer'], is_public=True)
        cls.url = reverse('problem_import_polygon')
        cls.update = reverse('problem_update_polygon', args=[cls.problem.code])

    def setUp(self):
        self.client.force_login(self.author)

    @staticmethod
    def package(filename='problem.xml'):
        buffer = BytesIO()
        with ZipFile(buffer, 'w') as package:
            package.writestr(filename, '<problem/>')
        return SimpleUploadedFile('package.zip', buffer.getvalue(), 'application/zip')

    def data(self):
        return {
            'code': 'new_task', 'package': self.package(), 'ignore_zero_point_cases': 'on',
            'statements-TOTAL_FORMS': 2, 'statements-INITIAL_FORMS': 0,
            'statements-0-polygon_language': 'english', 'statements-0-site_language': 'en',
            'statements-1-polygon_language': 'vietnamese', 'statements-1-site_language': 'vi',
            'main_tutorial_language': 'vietnamese',
        }

    @patch('judge.views.problem.PolygonImporter')
    def test_multilingual_import_and_update_use_the_intended_code(self, importer):
        for url, code, updating in [(self.url, 'new_task', False), (self.update, 'count', True)]:
            with self.subTest(url=url):
                importer.reset_mock()
                page = self.client.post(url, {**self.data(), 'do_update': 'on'})
                self.assertRedirects(page, reverse('problem_detail', args=[code]), fetch_redirect_response=False)
                importer.return_value.run.assert_called_once_with()
                options = importer.call_args.kwargs
                self.assertEqual(options['do_update'], updating)
                self.assertEqual(options['code'], code)
                config = options['config']
                self.assertEqual(config['main_statement_language'], 'english')
                self.assertEqual(config['polygon_to_site_language_map'], {'vietnamese': 'vi'})
                self.assertEqual(config['main_tutorial_language'], 'vietnamese')
                self.assertTrue(config['ignore_zero_point_cases'])

    @patch('judge.views.problem.PolygonImporter')
    def test_empty_manual_rows_are_optional_and_invalid_mappings_are_bound(self, importer):
        for field, value in [('site_language', 'en'), ('polygon_language', 'english')]:
            data = {**self.data(), 'statements-1-' + field: value}
            page = self.client.post(self.url, data)
            self.assertContains(page, 'Choose each language only once.')
            self.assertContains(page, 'value="new_task"')
        data = {**self.data(), 'statements-0-polygon_language': '', 'statements-0-site_language': ''}
        self.assertContains(self.client.post(self.url, data), 'Choose a statement for the default site language.')
        importer.assert_not_called()
        data.update({'package': self.package(), 'statements-1-polygon_language': '', 'statements-1-site_language': ''})
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertIsNone(importer.call_args.kwargs['config']['main_statement_language'])

    @patch('judge.views.problem.PolygonImporter')
    def test_bad_package_retains_the_tutorial_and_options(self, importer):
        invalid = self.client.post(self.update, {**self.data(), 'package': self.package('readme.txt')})
        self.assertContains(invalid, 'Not valid Polygon package')
        importer.assert_not_called()
        importer.return_value.run.side_effect = ImportPolygonError('Missing files')
        page = self.client.post(self.update, self.data())
        self.assertContains(page, 'Missing files', status_code=400)
        doc = fromstring(page.content)
        self.assertTrue(doc.xpath('//input[@name="code" and @disabled and @value="count"]'))
        self.assertTrue(doc.xpath('//input[@name="ignore_zero_point_cases" and @checked]'))
        self.assertTrue(doc.xpath('//input[@name="main_tutorial_language" and @value="vietnamese"]'))
        self.assertTrue(doc.xpath('//input[@name="package" and @aria-invalid="true"]'))
        self.assertTrue(doc.xpath('//form[@data-confirm]'))

    @patch('judge.views.problem.PolygonImporter')
    def test_import_permission_does_not_grant_edit_access(self, importer):
        self.client.force_login(create_user('colleague', user_permissions=['import_polygon_package']))
        self.assertEqual(self.client.post(self.update, self.data()).status_code, 403)
        importer.assert_not_called()

    @staticmethod
    def full_package(tests='<test/>', statement='path="en/task.tex"', properties=None, answer=True):
        xml = (
            '<problem><checker name="std::ncmp.cpp" type="testlib"/>'
            '<testset name="tests"><time-limit>1500</time-limit><memory-limit>67108864</memory-limit>'
            '<input-path-pattern>tests/%02d</input-path-pattern>'
            '<answer-path-pattern>tests/%02d.a</answer-path-pattern>'
            f'<tests>{tests}</tests></testset>'
            f'<statement type="application/x-tex" language="english" {statement}/></problem>'
        )
        buffer = BytesIO()
        with ZipFile(buffer, 'w') as package:
            package.writestr('problem.xml', xml)
            package.writestr('tests/01', 'input')
            if answer:
                package.writestr('tests/01.a', 'output')
            if properties is not None:
                package.writestr('en/problem-properties.json', json.dumps(properties))
        return SimpleUploadedFile('package.zip', buffer.getvalue(), 'application/zip')

    @patch('judge.utils.codeforces_polygon.shutil.which', return_value='/fixture/pandoc')
    @patch('judge.utils.codeforces_polygon.pandoc_get_version', return_value=(3, 0, 0))
    @patch('judge.utils.codeforces_polygon.pandoc_tex_to_markdown', side_effect=lambda text: text)
    @patch('judge.utils.codeforces_polygon.PolygonImporter.update_or_create_problem', autospec=True)
    def test_incomplete_metadata_reports_errors_before_writing(self, save, convert, version, pandoc):
        fields = {'legend': 'Description', 'input': 'Input', 'output': 'Output'}
        for options, text in [
            ({'tests': ''}, 'The package has no tests.'),
            ({'answer': False}, 'tests/01.a'),
            ({'tests': '<test points="NaN"/>'}, 'Check the points'),
            ({'statement': ''}, 'Check the file paths'),
            ({}, 'en/problem-properties.json'),
            ({'properties': []}, 'Check the statement'),
            ({'properties': {**fields, 'sampleTests': [{}]}}, 'Check the statement'),
        ]:
            with self.subTest(options=options):
                data = {**self.data(), 'package': self.full_package(**options)}
                response = self.client.post(self.url, data)
                self.assertContains(response, text, status_code=400)
                self.assertContains(response, 'value="new_task"', status_code=400)
                self.assertContains(response, 'value="vietnamese"', status_code=400)
                save.assert_not_called()
        data = {**self.data(), 'package': self.full_package(properties=fields)}
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        save.assert_called_once()
        meta = save.call_args.args[0].meta
        self.assertEqual((meta['time_limit'], meta['memory_limit']), (1.5, 65536))
        self.assertIn('Description', meta['description'])
        self.assertEqual(meta['tutorial'], '')


class TagPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = create_user('tagger', user_permissions=['add_tagproblem'])
        group = TagGroup.objects.create(name='Algorithms', code='algorithms')
        cls.tag = Tag.objects.create(name='Binary search', code='binary', group=group)
        cls.problem = TagProblem.objects.create(
            code='CF_1A', name='Theatre Square', judge='Codeforces',
            link='https://codeforces.com/problemset/problem/1/A',
        )
        TagData.objects.create(assigner=cls.user.profile, tag=cls.tag, problem=cls.problem)
        cls.url = reverse('tagproblem_list')
        cls.assign = reverse('tagproblem_assign', args=[cls.problem.code])
        cls.create = reverse('tagproblem_create')
        cls.find = reverse('tagproblem_find')

    def test_filtered_list_and_random_preserve_context(self):
        query = '?search=Square&judge=Codeforces&tag_id=binary'
        page = self.client.get(self.url + query)
        self.assertContains(page, self.problem.get_absolute_url())
        self.assertContains(page, '?tag_id=binary&amp;search=Square&amp;judge=Codeforces')
        self.assertContains(page, 'aria-current="true"')
        self.assertNotContains(page, 'select2.js')
        random = reverse('tagproblem_random')
        self.assertRedirects(self.client.get(random + query), self.problem.get_absolute_url())
        self.assertRedirects(self.client.get(random + '?search=absent'), self.url + '?search=absent')
        self.assertContains(self.client.get(self.url + '?search=absent'), 'Clear filters')

    def test_detail_and_assignment_are_permission_aware(self):
        page = self.client.get(self.problem.get_absolute_url())
        self.assertContains(page, self.tag.name)
        self.assertNotContains(page, self.assign)
        self.client.force_login(self.user)
        page = self.client.get(self.problem.get_absolute_url())
        self.assertNotContains(page, self.assign)
        self.assertContains(page, self.user.username)
        empty = self.client.get(self.assign)
        self.assertContains(empty, 'No tags available to assign.')
        self.assertContains(empty, 'href="%s"' % self.problem.get_absolute_url())
        self.assertNotContains(empty, 'name="tags"')
        self.assertNotContains(empty, 'data-guard-draft')
        Tag.objects.create(name='Greedy', code='greedy', group=self.tag.group)
        self.assertContains(self.client.get(self.problem.get_absolute_url()), self.assign)
        form = fromstring(self.client.get(self.assign).content)
        self.assertTrue(form.xpath('//input[@value="binary" and @checked and @disabled]'))
        self.assertTrue(form.xpath('//input[@value="greedy" and not(@disabled)]'))
        self.assertTrue(form.xpath('//form[@data-guard-draft]//button[@type="submit"]'))
        self.client.force_login(create_user('viewer'))
        self.assertNotContains(self.client.get(self.problem.get_absolute_url()), self.assign)
        self.assertEqual(self.client.post(self.assign, {'tags': ['greedy']}).status_code, 403)
        self.assertEqual(self.problem.tag.count(), 1)

    def test_stale_filters_stay_visible_and_can_be_cleared(self):
        response = self.client.get(self.url, {'judge': ['Old', 'Codeforces', 'Old'], 'tag_id': 'gone'})
        form, = fromstring(response.content).xpath('//form[@class="tag-search"]')
        self.assertEqual(form.xpath('.//option[@selected]/@value'), ['gone'])
        self.assertCountEqual(form.xpath('.//input[@checked]/@value'), ['Codeforces', 'Old'])
        self.assertContains(response, 'Clear filters', count=1)
        self.assertNotContains(response, self.problem.get_absolute_url())

    @patch('judge.views.tag.on_new_tag.delay')
    def test_rejected_tags_keep_valid_choices_and_do_not_partially_assign(self, notify):
        self.client.force_login(self.user)
        Tag.objects.create(name='Greedy', code='greedy', group=self.tag.group)
        for selection, message in [([], 'Select at least one new tag.'),
                                   (['greedy', 'removed-id'], 'A tag is no longer available.')]:
            response = self.client.post(self.assign, {'tags': selection})
            self.assertContains(response, message)
            self.assertNotContains(response, 'removed-id')
            doc = fromstring(response.content)
            self.assertTrue(doc.xpath('//fieldset[@aria-invalid="true" and @aria-describedby="tags-error"]'))
            self.assertEqual(bool(doc.xpath('//input[@value="greedy" and @checked]')), bool(selection))
        self.assertEqual(self.problem.tag.count(), 1)
        notify.assert_not_called()

    @patch('judge.views.tag.on_new_tag.delay')
    def test_only_new_assignments_are_notified_even_on_resubmission(self, notify):
        other = create_user('other', user_permissions=['add_tagproblem'])
        self.client.force_login(other)
        Tag.objects.create(name='Greedy', code='greedy', group=self.tag.group)
        for _ in range(2):
            with self.captureOnCommitCallbacks(execute=True):
                page = self.client.post(self.assign, {'tags': ['binary', 'greedy', 'greedy']})
                self.assertRedirects(page, self.problem.get_absolute_url())
        notify.assert_called_once_with(self.problem.code, ['greedy'])
        self.assertEqual(dict(self.problem.tagdata_set.values_list('tag__code', 'assigner_id')),
                         {'binary': self.user.profile.pk, 'greedy': other.profile.pk})

    @patch('judge.views.tag.on_new_tag_problem.delay')
    @patch('judge.views.tag.OJAPI.CodeforcesProblemAPI')
    def test_problem_lookup_errors_stay_inline_without_disclosing_remote_details(self, lookup, notify):
        self.client.force_login(self.user)
        link = 'https://codeforces.com/problemset/problem/2/B'
        for url, result, message in [
            ('https://example.org/unsupported', None, 'Enter a problem link from a supported judge.'),
            (link + 'x' * 33, None, 'Enter a problem link from a supported judge.'),
            (link, APIError('private detail'), 'Could not reach the judge.'),
            (link, None, 'Problem not found.'),
            (link, {'title': '  '}, 'Problem not found.'),
            (link, {'title': 'x' * 101}, 'The problem title is too long to import.'),
        ]:
            with self.subTest(message=message):
                lookup.side_effect = [result]
                response = self.client.post(self.create, {'problem_url': url})
                self.assertContains(response, message)
                self.assertNotContains(response, 'private detail')
                doc = fromstring(response.content)
                field, = doc.xpath('//input[@type="url" and @name="problem_url" and @aria-invalid="true"]')
                self.assertEqual(field.get('value'), url)
                self.assertIn('id_problem_url-error', field.get('aria-describedby'))
        notify.assert_not_called()
        self.assertEqual(TagProblem.objects.count(), 1)

    @patch('judge.utils.judge_api.requests.get')
    def test_lookup_is_read_only_and_keeps_an_unrecognized_link_editable(self, remote):
        self.assertRedirects(self.client.get(self.find), self.url)
        for link in ['https://example.org/a?foo=1&bar=2', self.problem.link + 'x' * 33]:
            response = self.client.get(self.find, {'problem_url': link})
            self.assertContains(response, 'Enter a problem link from a supported judge.')
            form, = fromstring(response.content).xpath('//main//form[@method="get"]')
            self.assertEqual(form.xpath('.//input[@aria-invalid="true"]/@value'), [link])
            self.assertTrue(form.xpath('.//a[@href=$list]', list=self.url))
            self.assertFalse(form.xpath('.//input[@name="csrfmiddlewaretoken"]'))
        existing = TagProblem.objects.create(code='CF_2_A', link='https://codeforces.com/contest/2/problem/A',
                                             judge='Codeforces', name='Winner')
        self.assertRedirects(self.client.get(self.find, {'problem_url': existing.link}), existing.get_absolute_url())
        self.client.force_login(create_user('reader'))
        response = self.client.get(self.find, {'problem_url': 'https://codeforces.com/contest/3/problem/A'})
        self.assertContains(response, 'Problem not found.')
        self.assertNotContains(response, self.create)
        remote.assert_not_called()

    @patch('judge.views.tag.on_new_tag_problem.delay')
    @patch('judge.utils.judge_api.cache')
    @patch('judge.utils.judge_api.OJAPI._get_json')
    def test_malformed_judge_reply_keeps_the_link_for_retry(self, get_json, cache, notify):
        self.client.force_login(self.user)
        cache.get.return_value = ['2']
        link = 'https://codeforces.com/contest/2/problem/B'
        malformed = [
            None, {}, {'contestId': 2, 'name': 'Missing index'},
            {'contestId': 2, 'index': 'B', 'name': None},
            {'contestId': 'unknown', 'index': 'B', 'name': 'Invalid contest'},
        ]
        for result in [None, [], {'problems': None}] + [{'problems': [row]} for row in malformed]:
            get_json.return_value = {'status': 'OK', 'result': result}
            response = self.client.post(self.create, {'problem_url': link})
            self.assertContains(response, 'Could not reach the judge.')
            self.assertContains(response, 'value="%s"' % link)
        self.assertEqual(TagProblem.objects.count(), 1)
        notify.assert_not_called()

    @patch('judge.views.tag.on_new_tag_problem.delay')
    @patch('judge.utils.judge_api.cache')
    @patch('judge.utils.judge_api.OJAPI._get_json')
    def test_incomplete_lists_are_retryable_and_never_cached(self, get_json, cache, notify):
        self.client.force_login(self.user)
        cache.get.return_value = None
        codeforces = 'https://codeforces.com/contest/2/problem/B'
        atcoder = 'https://atcoder.jp/contests/abc064/tasks/abc064_c'
        for link, result in [
            (codeforces, {'status': 'FAILED'}),
            (codeforces, {'status': 'OK', 'result': [{'id': 3}, {}]}),
            (codeforces, {'status': 'OK', 'result': [{'id': 3}, {'id': 'bad'}]}),
            (atcoder, {}),
            (atcoder, [None]),
            (atcoder, [{'title': 'Missing ID'}]),
            (atcoder, [{'id': 'abc064_c', 'title': '  '}]),
        ]:
            with self.subTest(link=link, result=result):
                get_json.return_value = result
                response = self.client.post(self.create, {'problem_url': link})
                self.assertContains(response, 'Could not reach the judge.')
                self.assertContains(response, 'value="%s"' % link)
        cache.set.assert_not_called()
        self.assertEqual(TagProblem.objects.count(), 1)
        notify.assert_not_called()

    @patch('judge.views.tag.on_new_tag_problem.delay')
    @patch('judge.utils.judge_api.cache')
    @patch('judge.utils.judge_api.OJAPI._get_json')
    def test_judge_links_import_the_matching_problem_and_distinguish_a_missing_code(self, get_json, cache, notify):
        self.client.force_login(self.user)
        cache.get.return_value = None
        contests = {'status': 'OK', 'result': [{'id': 2}]}
        problems = {'status': 'OK', 'result': {'problems': [{'contestId': 2, 'index': 'B', 'name': 'Grid'}]}}
        atcoder = [{'id': 'abc064_c', 'contest_id': 'abc064', 'title': 'C - Colorful Leaderboard'}]
        for link, responses, code, title in [
            ('https://codeforces.com/contest/2/problem/B', [contests, problems], 'CF_2_B', 'Grid'),
            ('https://codeforces.com/gym/2/problem/B', [contests, problems], 'CFGYM_2_B', 'Grid'),
            ('https://atcoder.jp/contests/abc064/tasks/abc064_c', [atcoder], 'AC_abc064_c', atcoder[0]['title']),
        ]:
            with self.subTest(code=code):
                notify.reset_mock()
                get_json.side_effect = responses
                with self.captureOnCommitCallbacks(execute=True):
                    response = self.client.post(self.create, {'problem_url': link})
                    problem = TagProblem.objects.get(code=code)
                    self.assertRedirects(response, problem.get_absolute_url())
                    self.assertEqual((problem.name, problem.link), (title, link))
                    notify.assert_not_called()
                notify.assert_called_once_with(code)

                notify.reset_mock()
                get_json.side_effect = responses
                with self.captureOnCommitCallbacks(execute=True):
                    missing = self.client.post(self.create, {'problem_url': link[:-1] + 'Z'})
                    self.assertContains(missing, 'Problem not found.')
                notify.assert_not_called()

    @patch('judge.views.tag.on_new_tag_problem.delay')
    @patch('judge.utils.judge_api.requests.get')
    def test_missing_kattis_problem_is_distinct_from_an_unavailable_service(self, get, notify):
        self.client.force_login(self.user)
        link = 'https://open.kattis.com/problems/hello'
        for status in (404, 429, 503):
            get.return_value.status_code = status
            response = self.client.post(self.create, {'problem_url': link})
            self.assertContains(response, 'Problem not found.' if status == 404 else 'Could not reach the judge.')
            self.assertContains(response, 'value="%s"' % link)
            self.assertEqual(get.call_args.kwargs['url'], link)
        self.assertEqual(TagProblem.objects.count(), 1)
        notify.assert_not_called()

    @patch('judge.views.tag.on_new_tag_problem.delay')
    @patch('judge.views.tag.OJAPI.CodeforcesProblemAPI', return_value={'title': 'Grid'})
    def test_failed_revision_rolls_back_problem_and_notification(self, lookup, notify):
        self.client.force_login(self.user)
        with self.captureOnCommitCallbacks(execute=True):
            with patch('judge.views.tag.revisions.set_user', side_effect=RuntimeError('revision failed')):
                with self.assertRaisesMessage(RuntimeError, 'revision failed'):
                    self.client.post(self.create, {'problem_url': 'https://codeforces.com/contest/2/problem/B'})
        self.assertFalse(TagProblem.objects.filter(code='CF_2_B').exists())
        notify.assert_not_called()

    @patch('judge.views.tag.on_new_tag.delay')
    def test_failed_second_assignment_does_not_publish_or_save_the_first(self, notify):
        self.client.force_login(self.user)
        for code in ('greedy', 'dp'):
            Tag.objects.create(name=code, code=code, group=self.tag.group)
        with self.captureOnCommitCallbacks(execute=True):
            with patch('judge.views.tag.revisions.set_user', side_effect=[None, RuntimeError('revision failed')]):
                with self.assertRaisesMessage(RuntimeError, 'revision failed'):
                    self.client.post(self.assign, {'tags': ['greedy', 'dp']})
        self.assertEqual(list(self.problem.tag.all()), [self.tag])
        notify.assert_not_called()

    @patch('judge.views.tag.on_new_tag_problem.delay')
    @patch('judge.views.tag.OJAPI.CodeforcesProblemAPI', return_value={'title': 'The least round way'})
    def test_create_prefills_the_link_and_reuses_an_existing_problem(self, lookup, notify):
        self.client.force_login(self.user)
        link = 'https://codeforces.com/problemset/problem/2/B'
        data = {'problem_url': link}
        form = self.client.get(self.find, data, follow=True)
        self.assertContains(form, 'value="%s"' % link)
        self.assertContains(form, 'Supported judges:')
        for _ in range(2):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(self.create, data)
                problem = TagProblem.objects.get(code='CF_2_B')
                self.assertRedirects(response, problem.get_absolute_url())
        self.assertEqual(problem.link, link)
        lookup.assert_called_once_with(problem.code)
        notify.assert_called_once_with(problem.code)


class ContestAuthorPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = create_user('author', user_permissions=[
            'clone_problem', 'clone_contest', 'moss_contest', 'edit_own_contest', 'edit_own_problem',
        ])
        now = timezone.now().replace(microsecond=0)
        cls.contest = create_contest('weekly', authors=['author'], is_visible=True, description='Weekly round',
                                     start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=1))
        cls.problem = create_problem('strings', authors=['author'], is_public=True, description='Count strings')
        cls.problem.types.create(name='trees', full_name='Trees')
        cls.booklet = reverse('contest_all_problems', args=[cls.contest.key])
        cls.moss = reverse('contest_moss', args=[cls.contest.key])

    def setUp(self):
        self.client.force_login(self.author)

    def test_editor_index_links_to_real_fields_and_keeps_the_formset_management_data(self):
        for route, key, section in [('contest_edit', self.contest.key, 'editor-problems'),
                                    ('problem_edit', self.problem.code, 'editorial')]:
            with self.subTest(route=route):
                doc = fromstring(self.client.get(reverse(route, args=[key])).content)
                self.assertEqual(len(doc.xpath('//link[contains(@href, "/pages/authoring.css")]')), 1)
                index, = doc.xpath('//details[@class="editor-index"]')
                targets = index.xpath('./nav/a/@href')
                self.assertEqual(targets[0], '#editor-general')
                self.assertEqual(targets[-1], '#editor-save')
                self.assertIn('#editor-description', targets)
                self.assertIn('#' + section, targets)
                form, = doc.xpath('//form[@data-guard-draft]')
                for target in targets:
                    self.assertEqual(len(form.xpath('.//*[@id=$anchor]', anchor=target[1:])), 1)
                record_set, = form.xpath('.//*[@data-formset]')
                prefix = record_set.get('data-formset')
                self.assertTrue(record_set.xpath('.//input[@name=$name]', name=prefix + '-TOTAL_FORMS'))
                draft, = record_set.xpath('./template')
                self.assertTrue(draft.xpath('.//select[contains(@name, "__prefix__")]'))
                self.assertTrue(draft.xpath('.//button[@data-remove-record and @type="button"]'))
                self.assertFalse(draft.xpath('.//input[@type="checkbox"]'))
                self.assertTrue(record_set.xpath('./button[@data-undo-record and @type="button" and @hidden]'))
                self.assertTrue(record_set.xpath('./button[@data-add-record and @type="button" and @hidden]'))
                first, = record_set.xpath('./div[@role="group" and @aria-label="Row 1"]')
                self.assertTrue(first.xpath('.//input[@type="checkbox" and @name=$name]', name=prefix + '-0-DELETE'))
                self.assertFalse(first.xpath('.//button[@data-remove-record]'))
                if route == 'contest_edit':
                    hint, = form.xpath('.//*[@id="submission-limit-hint"]')
                    for row in (first, draft):
                        limit, = row.xpath('.//input[contains(@name, "-max_submissions")]')
                        self.assertEqual(limit.get('aria-describedby'), hint.get('id'))
                if route == 'problem_edit':
                    self.assertEqual(form.get('enctype'), 'multipart/form-data')
                    self.assertIn('#limit-heading', targets)
                    self.assertTrue(form.xpath('.//input[@type="file" and @name="statement_file"]'))

    def editor_values(self, url):
        form, = fromstring(self.client.get(url).content).xpath('//form[@data-guard-draft]')
        for template in form.xpath('.//template'):
            template.drop_tree()
        return dict(form.form_values())

    def test_invalid_rename_preserves_the_saved_destination_and_the_typed_draft(self):
        for route, obj, identifier in [('contest_edit', self.contest, 'key'), ('problem_edit', self.problem, 'code')]:
            with self.subTest(route=route):
                url = reverse(route, args=[getattr(obj, identifier)])
                data = self.editor_values(url)
                data.update(name='Draft title', additional_usernames='missing_user', **{identifier: 'renamed'})
                page = self.client.post(url, data)
                self.assertEqual(page.status_code, 200)
                doc = fromstring(page.content)
                self.assertEqual(doc.xpath('//main//h1/a/@href'), [obj.get_absolute_url()])
                self.assertEqual(doc.xpath('//main//h1/a/text()'), [obj.name])
                form, = doc.xpath('//form[@data-guard-draft and @data-unsaved]')
                self.assertEqual(form.xpath('.//div[@class="editor-actions"]/a/@href'), [obj.get_absolute_url()])
                self.assertEqual(form.xpath('.//input[@name=$name]/@value', name=identifier), ['renamed'])
                self.assertEqual(form.xpath('.//input[@name="name"]/@value'), ['Draft title'])
                self.assertFalse(doc.xpath('//a[contains(@href, "renamed")]'))
                self.assertEqual(list(page.context_data['form'].errors), ['additional_usernames'])

    @patch('judge.views.problem.rescore_problem.delay')
    @patch('judge.models.problem.problem_data_storage.rename')
    def test_problem_rename_updates_its_existing_limits_and_testers(self, rename, rescore):
        url = reverse('problem_edit', args=[self.problem.code])
        language = Language.objects.create(key='TEST', name='Example')
        limit = self.problem.language_limits.create(language=language, time_limit=1, memory_limit=65536)
        tester = create_user('tester')
        data = self.editor_values(url)
        data.update({
            'code': 'newstrings', 'additional_usernames': tester.username, 'language_limits-0-time_limit': '2',
        })
        if self.problem.partial:
            data.pop('partial')
        else:
            data['partial'] = 'on'
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, data)
        self.assertRedirects(response, reverse('problem_detail', args=['newstrings']), fetch_redirect_response=False)
        rename.assert_called_once_with('strings', 'newstrings')
        rescore.assert_called_once_with(self.problem.pk, False)
        self.problem.refresh_from_db()
        self.assertEqual(self.problem.code, 'newstrings')
        self.assertEqual(list(self.problem.testers.all()), [tester.profile])
        self.assertEqual(list(self.problem.types.values_list('name', flat=True)), ['trees'])
        self.assertEqual(self.problem.language_limits.get(pk=limit.pk).time_limit, 2)

    @patch('judge.views.problem.pdf_statement_uploader')
    @patch('judge.forms.validate_pdf_upload')
    def test_rejected_problem_edit_explicitly_requests_the_file_again(self, validate, upload):
        author = create_user('uploader', user_permissions=['edit_own_problem', 'upload_file_statement'])
        self.problem.authors.add(author.profile)
        self.client.force_login(author)
        url = reverse('problem_edit', args=[self.problem.code])
        data = self.editor_values(url)
        data.update(name='', statement_file=SimpleUploadedFile('draft.pdf', b'example'))
        response = self.client.post(url, data)
        self.assertContains(response, 'Choose any new files again before saving.')
        self.assertContains(response, 'Maximum file size is')
        self.assertNotContains(response, 'draft.pdf')
        validate.assert_called_once()
        validate.side_effect = ValidationError('Invalid file')
        data.update(name=self.problem.name, statement_file=SimpleUploadedFile('draft.pdf', b'example'))
        doc = fromstring(self.client.post(url, data).content)
        field, = doc.xpath('//input[@name="statement_file" and @aria-invalid="true"]')
        error, help_text = field.get('aria-describedby').split()
        self.assertTrue(doc.xpath('//*[@id=$ref and @role="alert"]', ref=error))
        hint, = doc.xpath('//*[@id=$ref]', ref=help_text)
        self.assertIn('Choose any new files again before saving.', hint.text_content())
        self.assertIn('Maximum file size is', hint.text_content())
        upload.assert_not_called()

    @override_settings(VNOJ_CONTEST_DURATION_LIMIT=1)
    def test_invalid_schedule_marks_the_end_time(self):
        url = reverse('contest_edit', args=[self.contest.key])
        data = self.editor_values(url)
        data['start_time'] = '2026-10-01T10:00:00'
        for end in ['2026-10-01T09:00:00', data['start_time'], '2026-10-02T10:00:01']:
            with self.subTest(end=end):
                doc = fromstring(self.client.post(url, {**data, 'end_time': end}).content)
                field, = doc.xpath('//input[@name="end_time" and @aria-invalid="true"]')
                self.assertEqual(field.get('value'), end)
                self.assertTrue(doc.xpath('//*[@id=$ref and @role="alert"]', ref=field.get('aria-describedby')))

    def test_public_editor_can_report_registration_errors_without_registration_fields(self):
        url = reverse('contest_edit', args=[self.contest.key])
        data = self.editor_values(url)
        start = self.contest.start_time
        for opening, closing, message in [
            (start - timedelta(hours=1), start - timedelta(hours=1), 'Thời gian đóng đăng ký'),
            (start, None, 'Cần mở đăng ký'),
            (None, self.contest.end_time, 'Cần đóng đăng ký'),
        ]:
            with self.subTest(message=message):
                self.contest.registration_start = opening
                self.contest.registration_end = closing
                self.contest.save(update_fields=['registration_start', 'registration_end'])
                page = self.client.post(url, data, HTTP_ACCEPT_LANGUAGE='vi')
                self.assertContains(page, message)
                self.assertTrue(page.context_data['form'].non_field_errors())

    @patch('judge.views.contests.rescore_contest.delay')
    def test_duplicate_zero_blocks_rename_until_the_conflicting_row_is_deleted(self, rescore):
        original = create_contest_problem(self.contest, self.problem, order=0)
        retained = create_contest_problem(self.contest, create_problem('trees', is_public=True), order=10)
        member = create_user('contestant')
        url = reverse('contest_edit', args=[self.contest.key])
        data = self.editor_values(url)
        data.update(key='newweekly', additional_usernames=member.username)
        data['contest_problems-1-order'] = '0'
        with self.captureOnCommitCallbacks(execute=True):
            page = self.client.post(url, data)
        self.assertEqual(page.status_code, 200)
        self.assertFalse(page.context_data['form'].errors)
        self.contest.refresh_from_db()
        self.assertEqual(self.contest.key, 'weekly')
        self.assertFalse(self.contest.private_contestants.exists())
        self.assertEqual(list(self.contest.contest_problems.all()), [original, retained])
        rescore.assert_not_called()
        doc = fromstring(page.content)
        self.assertEqual(doc.xpath('//main//h1/a/@href'), [self.contest.get_absolute_url()])
        self.assertEqual(doc.xpath('//form[@data-unsaved]//input[@name="key"]/@value'), ['newweekly'])
        field, = doc.xpath('//input[@name="contest_problems-1-order" and @aria-invalid="true"]')
        error, = doc.xpath('//*[@id=$ref and @role="alert"]', ref=field.get('aria-describedby'))
        self.assertIn('row 1', error.text_content())
        data['contest_problems-0-DELETE'] = 'on'
        with self.captureOnCommitCallbacks(execute=True):
            page = self.client.post(url, data)
        self.assertRedirects(page, reverse('contest_view', args=['newweekly']), fetch_redirect_response=False)
        rescore.assert_called_once_with('newweekly')
        self.contest.refresh_from_db()
        self.assertEqual(self.contest.key, 'newweekly')
        self.assertEqual(list(self.contest.private_contestants.all()), [member.profile])
        problem = self.contest.contest_problems.get()
        self.assertEqual((problem.pk, problem.order), (retained.pk, 0))

    def test_invalid_language_limit_opens_its_disclosure_and_links_the_error(self):
        url = reverse('problem_edit', args=[self.problem.code])
        data = self.editor_values(url)
        name = 'language_limits-0-time_limit'
        data.update(code='newstrings')
        data[name] = 'not-a-number'
        invalid = self.client.post(url, data)
        self.assertFalse(invalid.context_data['form'].errors)
        self.assertEqual(invalid.context_data['object'].code, self.problem.code)
        self.assertEqual(invalid.context_data['form'].instance.code, 'newstrings')
        limits, = fromstring(invalid.content).xpath('//details[@id="language-limits" and @open]')
        field, = limits.xpath('.//input[@name=$name and @aria-invalid="true"]', name=name)
        self.assertTrue(limits.xpath('.//*[@id=$ref and @role="alert"]', ref=field.get('aria-describedby')))

    def test_user_list_fields_offer_native_additions_without_scripts(self):
        for route, key, name in [('contest_edit', self.contest.key, 'private_contestants'),
                                 ('problem_edit', self.problem.code, 'testers')]:
            with self.subTest(route=route):
                page = self.client.get(reverse(route, args=[key]))
                self.assertEqual(page.status_code, 200)
                body = fromstring(page.content)
                self.assertTrue(body.xpath('//select[@name=$name and @multiple]', name=name))
                batch, = body.xpath('//details[@class="user-batch" and not(@open)]')
                field, = batch.xpath('.//textarea[@name="additional_usernames"]')
                self.assertEqual(len(body.xpath('//*[@name="additional_usernames"]')), 1)
                for ref in field.get('aria-describedby').split():
                    self.assertTrue(body.xpath('//*[@id=$ref]', ref=ref))
                self.assertEqual(len(batch.xpath('.//*[@hidden]//button[@type="button"]')), 2)

    def test_native_usernames_keep_existing_selection_and_reject_partial_matches(self):
        team = create_organization('club', admins=['author'])
        member = create_user('contestant')
        member.profile.organizations.add(team)
        outside = create_user('outside')
        for cls, field in [(ProblemEditForm, 'testers'), (ContestForm, 'private_contestants')]:
            with self.subTest(field=field):
                data = {field: [self.author.profile.pk], 'additional_usernames': 'contestant,\nauthor contestant'}
                form = cls(data=data, org_pk=team.pk, user=self.author)
                self.assertFalse(form.has_error('additional_usernames'), form.errors)
                self.assertCountEqual(form.cleaned_data[field], [member.profile, self.author.profile])
                form = cls(data=data, org_pk=team.pk, user=outside)
                self.assertTrue(form.has_error('additional_usernames'))
                data['additional_usernames'] = 'contestant outside'
                form = cls(data=data, org_pk=team.pk, user=self.author)
                self.assertTrue(form.has_error('additional_usernames', 'unmatched'))
                self.assertEqual(list(form.cleaned_data[field]), [self.author.profile])
                form = cls(data=data, user=self.author)
                self.assertFalse(form.has_error('additional_usernames'), form.errors)
                self.assertCountEqual(form.cleaned_data[field], [member.profile, outside.profile, self.author.profile])

    def test_native_usernames_remain_editable_on_invalid_post(self):
        for route, key in [('contest_edit', self.contest.key), ('problem_edit', self.problem.code)]:
            with self.subTest(route=route):
                names = 'author, <missing>'
                page = self.client.post(reverse(route, args=[key]), {'additional_usernames': names})
                self.assertEqual(page.status_code, 200)
                batch, = fromstring(page.content).xpath('//details[@class="user-batch" and @open]')
                field, = batch.xpath('.//textarea[@name="additional_usernames" and @aria-invalid="true"]')
                self.assertEqual(field.text, names)
                self.assertTrue(batch.xpath('.//*[@role="alert" and normalize-space()]'))
                self.assertNotContains(page, '<missing>')

    def test_native_additions_save_with_the_selected_users_in_both_editors(self):
        previous = create_user('previous').profile
        added = create_user('newcomer').profile
        self.problem.testers.add(previous)
        self.contest.private_contestants.add(previous)
        for route, key, users in [('contest_edit', self.contest.key, self.contest.private_contestants),
                                  ('problem_edit', self.problem.code, self.problem.testers)]:
            with self.subTest(route=route):
                url = reverse(route, args=[key])
                data = self.editor_values(url)
                data.update(description='A short description', additional_usernames='previous, newcomer\nnewcomer')
                response = self.client.post(url, data)
                self.assertEqual(response.status_code, 302)
                self.assertCountEqual(users.all(), [previous, added])
                data['additional_usernames'] = 'unregistered'
                self.assertContains(self.client.post(url, data), 'Could not match these usernames')
                self.assertCountEqual(users.all(), [previous, added])

    def test_scoped_picker_keeps_previous_users_but_rejects_new_outside_ids(self):
        team = create_organization('club', admins=['author'])
        previous = create_user('previous').profile
        outside = create_user('outside').profile
        for cls, instance, field in [(ProblemEditForm, self.problem, 'testers'),
                                     (ContestForm, self.contest, 'private_contestants')]:
            with self.subTest(field=field):
                getattr(instance, field).add(previous)
                options = {'instance': instance, 'org_pk': team.pk, 'user': self.author}
                form = cls(data={field: [previous.pk, self.author.profile.pk]}, **options)
                self.assertFalse(form.has_error(field), form.errors)
                self.assertCountEqual(form.cleaned_data[field], [previous, self.author.profile])
                form = cls(data={field: [outside.pk]}, **options)
                self.assertTrue(form.has_error(field, 'invalid_choice'))
                form = cls(data={field: [self.author.profile.pk]}, **{**options, 'user': outside.user})
                self.assertTrue(form.has_error(field, 'invalid_choice'))

    def test_bulk_selection_has_canonical_handles_and_preserves_organization_scope(self):
        member = create_user('contestant', first_name='Name | Alias')
        outside = create_user('outside')
        team = create_organization('club', admins=['author'])
        member.profile.organizations.add(team)
        params = {'multiple_terms[]': ['contestant', 'notfound', 'contestant', 'author', 'outside']}
        url = reverse('organization_profile_select2', args=[team.pk])
        result = self.client.get(url, params).json()
        self.assertCountEqual(result['results'], [
            {'id': member.profile.pk, 'username': 'contestant', 'text': 'contestant | Name | Alias'},
            {'id': self.author.profile.pk, 'username': 'author', 'text': 'author'},
        ])
        all_users = self.client.get(reverse('profile_select2'), params).json()['results']
        self.assertCountEqual([user['username'] for user in all_users], ['author', 'contestant', 'outside'])
        self.client.force_login(member)
        self.assertCountEqual(self.client.get(url, params).json()['results'], result['results'])
        self.assertEqual(self.client.get(url, {'term': 'Alias'}).json()['results'], [
            {'id': member.profile.pk, 'text': 'contestant | Name | Alias'},
        ])
        self.assertEqual(self.client.get(url, {'term': 'outside'}).json()['results'], [])
        self.client.force_login(outside)
        self.assertEqual(self.client.get(url, params).status_code, 403)
        self.assertEqual(self.client.get(url, {'term': 'Alias'}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(url, params).status_code, 302)

    @patch('requests.post')
    def test_basic_format_preview_never_saves_or_contacts_a_provider(self, post):
        url = reverse('problem_ai_reformat', args=[self.problem.code])
        original = self.problem.description
        draft = {'mode': 'basic', 'description': 'First\n\n\n\nSecond'}
        response = self.client.post(url, draft, content_type='application/json')
        self.assertEqual(response.json(), {'description': 'First\n\nSecond'})
        self.problem.refresh_from_db()
        self.assertEqual(self.problem.description, original)
        self.assertEqual(self.client.get(url).status_code, 405)
        invalid = self.client.post(url, {'mode': 'basic', 'description': '   '}, content_type='application/json')
        self.assertEqual(invalid.status_code, 400)
        self.client.force_login(create_user('reader'))
        self.assertEqual(self.client.post(url, draft, content_type='application/json').status_code, 403)
        post.assert_not_called()

    @patch('judge.models.contest.ContestAnnouncement.send')
    def test_notices_and_translated_clarifications_follow_contest_access(self, send):
        self.contest.use_clarifications = True
        self.contest.save(update_fields=['use_clarifications'])
        create_contest_problem(self.contest, self.problem)
        ContestAnnouncement.objects.create(contest=self.contest, title='Time <limit>', description='**Two seconds**')
        note = ProblemClarification.objects.create(problem=self.problem, description='Indices start at one.')
        note.translations.create(language='vi', description='Chỉ số bắt đầu từ **một**.')
        ProblemClarification.objects.create(problem=self.problem, description='Untranslated note.')
        url = reverse('contest_view', args=[self.contest.key])
        player = create_user('member')
        self.client.force_login(player)
        self.assertNotContains(self.client.get(url), 'Two seconds')
        player.profile.current_contest = create_contest_participation(self.contest, player.profile)
        player.profile.save(update_fields=['current_contest'])
        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE='vi')
        doc = fromstring(response.content)
        self.assertEqual(doc.xpath('//section[@id="contest-announcements"]/article/header/h3/text()')[0].strip(),
                         'Time <limit>')
        self.assertContains(response, '<strong>Two seconds</strong>')
        self.assertNotContains(response, reverse('contest_announce', args=[self.contest.key]))
        problem = reverse('problem_detail', args=[self.problem.code])
        self.assertEqual(doc.xpath('//section[@id="contest-clarifications"]//h3/a/@href'), [problem, problem])
        for link in (url, problem):
            vi = self.client.get(link, HTTP_ACCEPT_LANGUAGE='vi')
            self.assertContains(vi, 'Chỉ số bắt đầu từ <strong>một</strong>.')
            self.assertNotContains(vi, 'Indices start at one.')
            self.assertContains(vi, 'Untranslated note.')
            self.assertContains(self.client.get(link, HTTP_ACCEPT_LANGUAGE='en'), 'Indices start at one.')

    def test_booklet_index_translation_and_named_history(self):
        self.assertContains(self.client.get(self.booklet), 'No problems available.')
        create_contest_problem(self.contest, self.problem)
        create_contest_problem(self.contest, 'graph', order=2)
        ProblemTranslation.objects.create(problem=self.problem, language='vi', name='Xâu', description='Đề bài',
                                          sample_input='abc', sample_output='xyz')
        with patch('judge.views.contests.user_completed_ids', return_value=[self.problem.id]):
            page = self.client.get(self.booklet, HTTP_ACCEPT_LANGUAGE='vi')
        self.assertContains(page, 'href="#task-strings"')
        self.assertContains(page, 'Xâu')
        self.assertContains(page, '<code>xyz</code>')
        history = reverse('user_submissions', args=[self.problem.code, self.author.username])
        doc = fromstring(page.content)
        self.assertIn('Xâu', doc.xpath('//article//a[@href=$url]', url=history)[0].text_content())
        self.assertEqual(len(doc.xpath('//article')), 2)
        self.client.logout()
        self.assertEqual(self.client.get(self.booklet).status_code, 404)

    def test_clone_and_announcement_identify_source_and_offer_cancel(self):
        for action, source, key in [('problem_clone', 'problem_detail', self.problem.code),
                                    ('contest_clone', 'contest_view', self.contest.key),
                                    ('contest_announce', 'contest_view', self.contest.key)]:
            with self.subTest(action=action):
                page = self.client.get(reverse(action, args=[key]))
                self.assertContains(page, 'data-guard-draft')
                doc = fromstring(page.content)
                self.assertTrue(doc.xpath('//form[@data-guard-draft]//a[@href=$url]', url=reverse(source, args=[key])))
                if action == 'contest_announce':
                    self.assertTrue(doc.xpath('//form[contains(@data-confirm, "weekly")]'))
                else:
                    self.assertContains(page, 'The copy will be private.')

    @override_settings(MOSS_API_KEY='test')
    @patch('judge.views.contests.run_moss.delay')
    def test_missing_languages_leave_the_remaining_result_under_its_own_heading(self, queue):
        create_contest_problem(self.contest, self.problem)
        self.assertContains(self.client.get(self.moss), 'No MOSS results yet.')
        ContestMoss.objects.create(contest=self.contest, problem=self.problem, submission_count=3,
                                   url='https://example.org/result', language='Python')
        doc = fromstring(self.client.get(self.moss).content)
        column = doc.xpath('//thead/tr/th/text()').index('Python')
        row = doc.xpath('//tbody/tr')[0]
        self.assertTrue(row[column].xpath('a[@href="https://example.org/result"]'))
        self.assertIn('Unavailable', row[1].text_content())
        self.client.force_login(create_user('guest', user_permissions=['moss_contest']))
        self.assertEqual(self.client.get(self.moss).status_code, 404)
        queue.assert_not_called()
