import json

from django.test import TestCase
from django.urls import reverse
from lxml.html import fromstring

from judge.models import Language, Submission, SubmissionSource, SubmissionTestCase
from judge.models.problem import ProblemTestcaseResultAccess, SubmissionSourceAccess
from judge.models.tests.util import create_contest, create_problem, create_user


class SubmissionDiffTestCase(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.solver = create_user('solver')
        cls.peer = create_user('peer')
        cls.author = create_user('author', is_staff=True, user_permissions=['edit_own_problem'])
        cls.language = Language.objects.get(key='CPP17')
        cls.files = Language.objects.get(key='PY3')
        cls.files.file_only = True
        cls.files.save(update_fields=['file_only'])
        cls.problem = create_problem('sums', is_public=True, authors=['author'],
                                     submission_source_visibility_mode=SubmissionSourceAccess.ONLY_OWN)
        cls.previous = cls.attempt('int old_version;')
        cls.url = reverse('diff_submissions')
        cls.choose = reverse('problem_submission_diff', args=[cls.problem.code])

    @classmethod
    def attempt(cls, code=None, **overrides):
        defaults = {'language': cls.language, 'problem': cls.problem, 'user': cls.solver.profile}
        attempt = Submission.objects.create(**{**defaults, **overrides})
        if code is not None:
            SubmissionSource.objects.create(submission=attempt, source=code)
        return attempt

    def setUp(self):
        self.client.force_login(self.solver)

    def compare(self, first, second):
        return self.client.get(self.url, {'first_id': first.pk, 'second_id': second.pk})

    def assert_previous(self, current, previous=None):
        for name in ('submission_status', 'submission_source'):
            response = self.client.get(reverse(name, args=[current.pk]))
            if previous:
                self.assertContains(response, '%s?first_id=%d&amp;second_id=%d' % (
                    self.url, previous.pk, current.pk,
                ))
            else:
                self.assertNotContains(response, 'href="%s?' % self.url)

    def test_shortcut_finds_latest_own_readable_source_for_problem_and_contest(self):
        contest = create_contest('round', is_visible=True)
        self.assert_previous(self.previous)
        before = self.attempt('int second;')
        self.attempt('other', user=self.peer.profile)
        self.attempt('other task', problem=create_problem('other', is_public=True))
        self.attempt()
        self.attempt('file.zip', language=self.files)
        contest_first = self.attempt('contest', contest_object=contest)
        after = self.attempt('int final;')
        self.attempt('not previous')
        self.assert_previous(after, before)
        self.assert_previous(contest_first)
        self.assert_previous(self.attempt('contest 2', contest_object=contest), contest_first)
        response = self.client.get(reverse('submission_testcases_query'), {'id': after.pk})
        self.assertNotIn('previous_id', response.context_data)
        self.client.force_login(self.author)
        self.assert_previous(after)

    def test_source_reader_preserves_text_positions_and_links(self):
        for source, lines in (('int main() {}', 1), ('\n\n\tint n;\n\n', 4), ('\n', 1),
                              ('</code><img id="injected">\n&é\n', 2), ('\ufeff// first\n\n', 2),
                              ('\r\nint i;\rreturn;\r\n', 3)):
            with self.subTest(source=source):
                attempt = self.attempt(source)
                page = self.client.get(reverse('submission_source', args=[attempt.pk]))
                doc = fromstring(page.content.decode())
                reader = doc.get_element_by_id('source-text')
                text = reader.text_content()
                self.assertEqual(text, source.replace('\r\n', '\n').replace('\r', '\n'))
                self.assertFalse(reader.xpath('.//img'))
                raw = doc.xpath('//script[@id="source-original" and @type="application/json"]')
                self.assertEqual(json.loads(raw[0].text) if raw else text, source)
                self.assertEqual(bool(raw), '\r' in source)
                self.assertEqual(reader.xpath('.//a/@href'), ['#line-%d' % (i + 1) for i in range(lines)])
                self.assertEqual(len(reader.xpath('.//a[not(@tabindex="-1")]')), 1)
                location = doc.get_element_by_id('reader-line')
                self.assertEqual(location.get('type'), 'text')
                self.assertEqual(location.get('data-last'), str(lines))
                self.assertIn('column', doc.get_element_by_id('reader-error').get('data-column'))
                self.assertEqual(doc.find_class('reader-count')[0].text, '1 line' if lines == 1 else '%s lines' % lines)
                self.assertContains(page, 'source-reader.js', count=1)
                self.assertContains(page, 'copy-code.js', count=1)
                self.assertContains(page, 'data-resubmit')
                self.assertNotContains(page, '/ace.js')
                self.assertEqual(self.client.get(reverse('submission_source_raw', args=[attempt.pk])).content,
                                 source.encode())

    def test_large_source_has_bounded_markup_and_an_empty_file_has_no_line_actions(self):
        for text in ('', 'x\n' * 10000, '\n' * 10000, '<sample>' * 25000):
            with self.subTest(length=len(text)):
                page = self.client.get(reverse('submission_source', args=[self.attempt(text).pk]))
                doc = fromstring(page.content.decode())
                self.assertFalse(doc.xpath('//*[@id="source-text"]//a'))
                if text:
                    self.assertEqual(doc.get_element_by_id('source-text').text_content(), text)
                    self.assertLess(len(page.content), len(text) * 2 + 100000)
                else:
                    self.assertNotContains(page, 'id="reader-line"')
                    self.assertNotContains(page, 'id="copy-source-btn"')
                    self.assertNotContains(page, 'source-reader.js')

    def test_permissions_are_checked_on_each_side_at_read_time(self):
        peer = self.attempt('int private_version;', user=self.peer.profile)
        for first, second in ((peer, self.previous), (self.previous, peer)):
            response = self.compare(first, second)
            self.assertNotContains(response, 'private_version', status_code=403)
            self.assertNotContains(response, 'old_version', status_code=403)
        self.client.force_login(self.author)
        self.assertContains(self.compare(self.previous, peer), 'private_version')
        self.problem.authors.clear()
        self.assertNotContains(self.compare(self.previous, peer), 'private_version', status_code=403)
        self.client.logout()
        self.assertEqual(self.compare(self.previous, peer).status_code, 302)

    def test_missing_source_suppresses_actions_but_preserves_status(self):
        missing = self.attempt()
        url = reverse('submission_source', args=[missing.pk])
        status = self.client.get(reverse('submission_status', args=[missing.pk]))
        self.assertContains(status, 'Source unavailable')
        self.assertNotContains(status, 'href="%s?' % self.url)
        self.assertNotContains(status, url)
        response = self.client.get(reverse('submission_single_query'), {'id': missing.pk})
        self.assertNotContains(response, url)
        self.assertContains(response, reverse('submission_status', args=[missing.pk]))
        for endpoint in ('submission_source', 'submission_source_raw', 'submission_source_download'):
            self.assertEqual(self.client.get(reverse(endpoint, args=[missing.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('problem_submit', args=['sums', missing.pk])).status_code, 404)
        self.assertEqual(self.compare(self.previous, missing).status_code, 404)
        self.assertEqual(self.compare(missing, self.previous).status_code, 404)

    def test_file_only_remains_download_only(self):
        upload = self.attempt('hidden-upload-path', language=self.files)
        response = self.client.get(reverse('submission_status', args=[upload.pk]))
        self.assertContains(response, reverse('submission_source_download', args=[upload.pk]))
        self.assertNotContains(response, 'href="%s?' % self.url)
        self.assertNotContains(self.compare(upload, self.previous), 'hidden-upload-path', status_code=404)
        self.assertEqual(self.client.get(reverse('submission_source', args=[upload.pk])).status_code, 403)
        self.client.force_login(self.author)
        self.assertEqual(self.compare(self.previous, upload).status_code, 404)

    def test_identical_sources_have_links_but_do_not_send_code_or_load_diff_assets(self):
        same = self.attempt(self.previous.source.source)
        response = self.compare(self.previous, same)
        self.assertContains(response, 'Both submissions have identical source code.')
        self.assertNotContains(response, 'old_version')
        self.assertNotContains(response, 'source-diff.js')
        self.assertNotContains(response, 'jsdiff')
        for submission in (self.previous, same):
            self.assertContains(response, reverse('submission_source', args=[submission.pk]))

    def test_source_is_inert_json_in_requested_order(self):
        text = '</script><b id="rendered">é</b>&\r\n\t\\\u2028'
        newer = self.attempt(text)
        response = self.compare(newer, self.previous)
        self.assertNotContains(response, 'diff2html')
        self.assertNotContains(response, '<b id="rendered">')
        doc = fromstring(response.content)
        payload = doc.get_element_by_id('diff-data')
        self.assertEqual(payload.get('type'), 'application/json')
        self.assertEqual(json.loads(payload.text), [text, self.previous.source.source])
        self.assertContains(response, 'data-retry-diff')
        self.assertContains(response, 'data-change-nav')
        for button_id in ('diff-earlier', 'diff-more'):
            button = doc.get_element_by_id(button_id)
            self.assertEqual(button.tag, 'button')
            self.assertIn('hidden', button.attrib)
            self.assertEqual(button.get('aria-controls'), 'diff-lines')
        self.assertContains(response, 'data-source-url', count=2)

    def test_staff_selection_omits_missing_and_file_only_and_preselects_second(self):
        missing = self.attempt()
        upload = self.attempt('file.zip', language=self.files)
        params = {'username': self.solver.username, 'highlight': self.previous.pk}
        self.assertEqual(self.client.get(self.choose, params).status_code, 404)
        self.client.force_login(self.author)
        single = self.client.get(self.choose, params)
        self.assertContains(single, 'Only one submission has source code available.')
        self.assertNotContains(single, 'name="first_id"')
        another = self.attempt('int another;')
        response = self.client.get(self.choose, params)
        self.assertEqual(response.context_data['submissions'], [self.previous, another])
        document = fromstring(response.content)
        self.assertEqual(document.xpath('//input[@name="second_id" and @checked]/@value'), [str(self.previous.pk)])
        for sub in (missing, upload):
            self.assertNotContains(response, reverse('submission_source', args=[sub.pk]))
        self.assertNotContains(response, 'featherlight')

    def test_manual_handles_and_selected_handles_respect_contest_visibility(self):
        self.client.force_login(self.author)
        peer = self.attempt('int peer;', user=self.peer.profile)
        private = create_contest('hidden', is_visible=True, show_submission_list=False)
        self.attempt('int hidden;', contest_object=private)
        for handles in (['solver', 'peer'], 'solver, peer'):
            page = self.client.get(self.choose, {'username': handles})
            self.assertEqual(page.context_data['submissions'], [self.previous, peer])

    def test_selection_aligns_sparse_cases_and_escapes_output(self):
        current = self.attempt('int other;')
        SubmissionTestCase.objects.create(submission=self.previous, case=3, status='WA', output='<b>sample</b>')
        SubmissionTestCase.objects.create(submission=self.previous, case=1, status='TLE')
        SubmissionTestCase.objects.create(submission=current, case=2, status='RTE')
        self.client.force_login(self.author)
        response = self.client.get(self.choose, {'username': self.solver.username})
        self.assertEqual(response.context_data['case_numbers'], [1, 2, 3])
        self.assertContains(response, '&lt;b&gt;sample&lt;/b&gt;')
        rows = fromstring(response.content.decode()).xpath('//table[@id="case-table"]/tbody/tr')
        values = [[cell.text_content().strip() for cell in row.xpath('td')[-3:]] for row in rows]
        self.assertEqual(values[0][:2], ['TLE', '—'])
        self.assertIn('WA', values[0][2])
        self.assertEqual(values[1], ['—', 'RTE', '—'])

    def test_invalid_selection_has_a_return_path_without_scripting(self):
        self.client.force_login(self.author)
        for query in ({'username': 'missing'}, {}, {'id': 'invalid'}, {'id': '9' * 60}):
            with self.subTest(query=query):
                response = self.client.get(self.choose, query)
                self.assertContains(response, 'Could not find any submissions.')
                self.assertContains(response, reverse('chronological_submissions', args=[self.problem.code]))
                self.assertNotContains(response, 'id="case-table"')
        duplicate = self.compare(self.previous, self.previous)
        self.assertContains(duplicate, 'Choose two different submissions.')
        self.assertNotContains(duplicate, 'Both submissions have identical source code.')

    def test_invalid_or_missing_ids(self):
        for params in ({}, {'first_id': self.previous.pk}, {'first_id': 'bad', 'second_id': 1},
                       {'first_id': self.previous.pk, 'second_id': 0}):
            self.assertEqual(self.client.get(self.url, params).status_code, 404)
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_missing_cases_do_not_turn_a_verdict_into_waiting_or_override_visibility(self):
        current = self.attempt('int correct;', status='D', result='AC', case_points=7.5, case_total=7.5,
                               points=1, time=0.042, memory=2048)
        url = reverse('submission_status', args=[current.pk])
        response = self.client.get(url)
        self.assertContains(response, '7.5 / 7.5')
        self.client.cookies['django_language'] = 'vi'
        self.assertContains(self.client.get(url), '7,5 / 7,5')
        self.client.cookies['django_language'] = 'en'
        self.assertContains(response, 'Individual test results are unavailable')
        self.assertNotContains(response, 'waiting for further evaluation')
        self.problem.testcase_result_visibility_mode = ProblemTestcaseResultAccess.ONLY_SUBMISSION_RESULT
        self.problem.save(update_fields=['testcase_result_visibility_mode'])
        hidden = self.client.get(url)
        self.assertNotContains(hidden, '7.5 / 7.5')
        self.assertNotContains(hidden, 'Individual test results')
        self.assertNotContains(hidden, '2048 KiB')
