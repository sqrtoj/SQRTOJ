import json
from datetime import datetime, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from lxml.html import fromstring

from judge.models import ContestSubmission, Judge, Language, Submission, SubmissionSource, SubmissionTestCase
from judge.models.problem import ProblemTestcaseAccess, ProblemTestcaseResultAccess, SubmissionSourceAccess
from judge.models.tests.util import create_contest, create_contest_participation, create_contest_problem, \
    create_organization, create_problem, create_user
from judge.views.api.api_v2 import APISubmissionDetail


class SubmissionFlowTestCase(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.solver = create_user('solver')
        cls.language = Language.objects.get(key='CPP17')
        cls.problem = create_problem('ranges', is_public=True, allowed_languages=['CPP17'])
        cls.submission = Submission.objects.create(
            problem=cls.problem, user=cls.solver.profile, language=cls.language,
        )
        cls.submit = reverse('problem_submit', args=[cls.problem.code])
        cls.status = reverse('submission_status', args=[cls.submission.pk])
        cls.fragment = reverse('submission_testcases_query')

    def setUp(self):
        self.client.force_login(self.solver)

    def enable_judge(self):
        judge = Judge.objects.create(name='fixture', online=True)
        judge.problems.add(self.problem)
        judge.runtimes.add(self.language)

    def test_judge_unavailable_has_exit_and_no_editor(self):
        response = self.client.get(self.submit)
        self.assertContains(response, reverse('status_all'))
        self.assertNotContains(response, 'id="id_source"')
        self.assertNotContains(response, '/ace.js')
        self.assertNotContains(response, 'solution-form.js')
        self.assertNotContains(response, 'source-search.js')
        response = self.client.post(self.submit, {'language': self.language.pk, 'source': 'int retained;'})
        self.assertContains(response, 'int retained;')
        self.assertContains(response, 'readonly')
        self.assertNotContains(response, '/ace.js')
        self.assertNotContains(response, 'source-search.js')

    def test_resubmit_preserves_language_and_only_exposes_own_source(self):
        self.enable_judge()
        SubmissionSource.objects.create(submission=self.submission, source='int retained;')
        url = reverse('problem_submit', args=[self.problem.code, self.submission.pk])
        response = self.client.get(url)
        self.assertContains(response, 'int retained;')
        self.assertContains(response, 'data-resubmission')
        self.assertNotContains(self.client.get(self.submit), 'data-resubmission')
        self.assertEqual(response.context_data['default_lang'], self.language)
        self.client.force_login(create_user('other'))
        self.assertNotContains(self.client.get(url), 'int retained;', status_code=403)

    def test_submit_starts_with_native_fields_and_only_full_page_loads_ace(self):
        self.enable_judge()
        page = fromstring(self.client.get(self.submit).content)
        overlay = fromstring(self.client.get(self.submit, {'overlay': '1'},
                                             HTTP_X_REQUESTED_WITH='XMLHttpRequest').content)
        ace, = page.xpath('//script[contains(@src, "/ace.js")]')
        self.assertIn('defer', ace.attrib)
        self.assertFalse(page.xpath('//*[@id="ace_source"]/@data-exit-hint'))
        self.assertIn('Shift + Esc', page.get_element_by_id('editor-help').text_content())
        self.assertTrue(page.xpath('//details[@class="solution-statement" and @data-open-when]/summary'))
        self.assertFalse(overlay.xpath('.//script | .//details[@class="solution-statement"]'))
        for doc in (page, overlay):
            field, = doc.xpath('.//textarea[@name="source"]')
            self.assertFalse(field.xpath('ancestor-or-self::*[@hidden or @disabled]'))
            self.assertTrue(doc.xpath('.//input[@type="file" and @name="submission_file"]'))

    def test_source_tools_are_labelled_and_excluded_from_submission_data(self):
        self.enable_judge()
        page = fromstring(self.client.get(self.submit).content)
        overlay = fromstring(self.client.get(self.submit, {'overlay': '1'},
                                             HTTP_X_REQUESTED_WITH='XMLHttpRequest').content)
        self.assertEqual(len(page.xpath('//script[@defer and contains(@src, "/source-search.js")]')), 1)
        self.assertFalse(page.xpath('//script[contains(@src, "/source-pattern-worker.js")]'))
        for doc in (page, overlay):
            tools, = doc.xpath('.//div[@class="source-tools"]')
            source_label, = tools.xpath('.//label[@class="source-label"]')
            self.assertEqual(source_label.get('for'), 'id_source')
            self.assertEqual(source_label.text_content().strip(), 'Source code')
            trigger, = tools.xpath('.//button[@data-find and @hidden and @aria-label]')
            search = tools.get_element_by_id(trigger.get('aria-controls'))
            self.assertIn('hidden', search.attrib)
            self.assertIn('source-pattern-worker.js', search.get('data-pattern-worker'))
            self.assertTrue(search.xpath('.//input[@data-query and @aria-label and @aria-describedby]'))
            self.assertTrue(search.xpath('.//input[@data-replacement and @aria-label]'))
            self.assertTrue(search.xpath('.//*[@data-count and @role="status"]'))
            self.assertTrue(search.xpath('.//*[@role="alert"]'))
            self.assertFalse(tools.xpath('.//input[@name] | .//button[not(@type="button")]'))
            for ref in tools.xpath('.//@aria-controls | .//@aria-describedby'):
                for target in ref.split():
                    self.assertIsNotNone(tools.get_element_by_id(target, None))

    def test_contest_quick_submit_loads_search_without_loading_ace(self):
        contest = create_contest('round', is_visible=True)
        create_contest_problem(contest, self.problem)
        profile = self.solver.profile
        profile.current_contest = create_contest_participation(contest, profile)
        profile.quick_submit_enabled = True
        profile.save(update_fields=['current_contest', 'quick_submit_enabled'])
        page = self.client.get(contest.get_absolute_url())
        self.assertContains(page, 'data-submit-url=')
        self.assertContains(page, 'solution-form.js', count=1)
        self.assertContains(page, 'source-search.js', count=1)
        self.assertNotContains(page, '/ace.js')

    def test_editor_uses_each_runtimes_limits_across_quick_submit_and_form_errors(self):
        self.enable_judge()
        other = Language.objects.get(key='PY3')
        self.problem.allowed_languages.add(other)
        Judge.objects.get(name='fixture').runtimes.add(other)
        self.problem.language_limits.create(language=other, time_limit=2.125, memory_limit=131200)
        for lang, expected in [('vi', ('2,125 s', '128,125 MB')), ('en', ('2.125 s', '128.125 MB'))]:
            headers = {'HTTP_ACCEPT_LANGUAGE': lang}
            for page in (
                self.client.get(self.submit, **headers),
                self.client.get(self.submit, {'overlay': '1'}, HTTP_X_REQUESTED_WITH='XMLHttpRequest', **headers),
                self.client.post(self.submit, {'language': other.pk, 'source': ''}, **headers),
            ):
                self.assertEqual(page.status_code, 200)
                doc = fromstring(page.content)
                options = {int(o.get('value')): o for o in doc.xpath('.//select[@name="language"]/option')}
                self.assertEqual(set(options), {self.language.pk, other.pk})
                default = options[self.language.pk]
                self.assertEqual((default.get('data-time'), default.get('data-memory')), ('1 s', '64 MB'))
                selected = options[other.pk]
                self.assertEqual((selected.get('data-time'), selected.get('data-memory')), expected)
                self.assertEqual(selected.get('data-kib'), '131200 KiB')
                self.assertIn(expected[0], doc.xpath('.//noscript/details/dl')[0].text_content())
                if page.context_data['form'].is_bound:
                    self.assertIn('selected', selected.attrib)
                    self.assertTrue(page.context_data['form'].errors)
        self.assertEqual(Submission.objects.count(), 1)

    def test_solution_theme_is_independent_only_when_explicit(self):
        self.enable_judge()
        viewer = self.solver.profile
        viewer.site_theme = 'light'
        for choice, expected in [('auto', None), ('twilight', 'twilight')]:
            with self.subTest(choice=choice):
                viewer.ace_theme = choice
                viewer.save(update_fields=['site_theme', 'ace_theme'])
                widget, = fromstring(self.client.get(self.submit).content).xpath('//*[@id="ace_source"]')
                self.assertEqual(widget.get('data-theme'), expected)

    def test_editor_templates_are_plain_text_and_scoped_to_the_current_account(self):
        self.enable_judge()
        url = reverse('language_template_ajax')
        self.language.template = '#include <iostream>\nint main() {}'
        self.language.save(update_fields=['template'])
        template = self.client.get(url, {'id': self.language.pk})
        self.assertEqual(template['Content-Type'], 'text/plain')
        self.assertEqual(template.content.decode(), self.language.template)
        for user in (self.solver, create_user('second_solver')):
            self.client.force_login(user)
            for page in (self.client.get(self.submit),
                         self.client.get(self.submit, {'overlay': '1'}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')):
                self.assertContains(page, 'data-template-key="sqrtoj.template.%d."' % user.pk)
                self.assertContains(page, 'data-template-url="%s"' % url)
                self.assertContains(page, 'data-save-template')
                self.assertContains(page, 'data-remove-template hidden')
                self.assertContains(page, 'class="source-template-error" hidden')

    @patch('judge.models.Submission.judge')
    @patch('judge.views.problem.submission_uploader', return_value='fixture-path')
    def test_file_only_submit_rejects_bad_extension_then_accepts_upload(self, uploader, judge):
        self.enable_judge()
        self.language.file_only = True
        self.language.extension = 'zip'
        self.language.file_size_limit = 1
        self.language.save(update_fields=['file_only', 'extension', 'file_size_limit'])
        data = {'language': self.language.pk, 'submission_file': SimpleUploadedFile('bad.txt', b'example')}
        response = self.client.post(self.submit, data)
        self.assertContains(response, 'role="alert"')
        uploader.assert_not_called()
        judge.assert_not_called()
        data['submission_file'] = SimpleUploadedFile('valid.ZIP', b'example')
        response = self.client.post(self.submit, data)
        self.assertEqual(response.status_code, 302)
        uploaded = Submission.objects.exclude(pk=self.submission.pk).get()
        self.assertRedirects(response, reverse('submission_status', args=[uploaded.pk]), fetch_redirect_response=False)
        self.assertEqual(uploaded.source.source, 'fixture-path')
        uploader.assert_called_once()
        judge.assert_called_once()

    @override_settings(DMOJ_SUBMISSION_LIMIT=1)
    def test_throttled_submission_keeps_source_and_offers_history(self):
        self.enable_judge()
        response = self.client.post(self.submit, {'language': self.language.pk, 'source': 'int retained;'})
        self.assertContains(response, 'int retained;', status_code=429)
        self.assertContains(response, 'role="alert"', status_code=429)
        self.assertContains(response, reverse('user_submissions', args=[self.problem.code, self.solver.username]),
                            status_code=429)
        self.assertEqual(Submission.objects.count(), 1)

    def test_rejudge_removes_abort_in_page_and_fragment(self):
        self.assertContains(self.client.get(self.status), 'id="abort-button"')
        Submission.objects.filter(pk=self.submission.pk).update(rejudged_date=timezone.now())
        self.assertNotContains(self.client.get(self.status), 'id="abort-button"')
        response = self.client.get(self.fragment, {'id': self.submission.pk})
        self.assertContains(response, 'data-can-abort="0"')
        self.assertEqual(self.client.post(reverse('submission_abort', args=[self.submission.pk])).status_code, 403)

    def test_submission_limit_also_applies_to_quick_submit(self):
        self.enable_judge()
        contest = create_contest('round', is_visible=True)
        task = create_contest_problem(contest, self.problem, max_submissions=1)
        entry = create_contest_participation(contest, self.solver.profile)
        profile = self.solver.profile
        profile.current_contest = entry
        profile.save(update_fields=['current_contest'])
        Submission.objects.filter(pk=self.submission.pk).update(contest_object=contest)
        ContestSubmission.objects.create(problem=task, participation=entry, submission=self.submission)
        for response in (self.client.get(self.submit),
                         self.client.get(self.submit, {'overlay': 1}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')):
            self.assertEqual(response.context_data['submissions_left'], 0)
            self.assertContains(response, reverse('user_submissions', args=[self.problem.code, self.solver.username]))
            self.assertNotContains(response, 'id="id_source"')
            self.assertNotContains(response, '/ace.js')
            self.assertNotContains(response, 'source-search.js')
            self.assertNotContains(response, 'solution-form.js')

        with patch('judge.views.problem.get_contest_submission_count', side_effect=[0, 1]):
            response = self.client.post(self.submit, {'language': self.language.pk, 'source': 'int retained;'})
        self.assertEqual(response.context_data['submissions_left'], 0)
        self.assertContains(response, 'int retained;')
        self.assertContains(response, 'type="submit" disabled')
        self.assertContains(response, 'source-search.js')
        self.assertEqual(Submission.objects.count(), 1)

    def test_submission_only_score_matches_history_during_partial_credit_and_rejudging(self):
        self.problem.testcase_result_visibility_mode = ProblemTestcaseResultAccess.ONLY_SUBMISSION_RESULT
        self.problem.save(update_fields=['testcase_result_visibility_mode'])
        attempt = Submission.objects.filter(pk=self.submission.pk)
        attempt.update(status='D', result='WA', points=3, case_points=50, case_total=100, memory=1024, time=0.1)
        for status, name in [('D', 'WA'), ('G', 'G')]:
            attempt.update(status=status)
            for response in (self.client.get(self.status), self.client.get(self.fragment, {'id': self.submission.pk})):
                self.assertContains(response, 'class="verdict sub-result %s"' % name)
                self.assertNotContains(response, 'class="metric-unit"')
                self.assertNotContains(response, 'KiB')
                self.assertNotContains(response, 'class="case-heading"')
                self.assertNotContains(response, '50 / 100')
                if status == 'D':
                    self.assertContains(response, 'Awarded points · 3')
                    self.assertContains(response, 'Test details are hidden')
                else:
                    self.assertNotContains(response, 'Awarded points')
                    self.assertContains(response, 'skeleton--verdict')

    def reports(self):
        return (self.client.get(self.status, HTTP_ACCEPT_LANGUAGE='en'),
                self.client.get(self.fragment, {'id': self.submission.pk}, HTTP_ACCEPT_LANGUAGE='en',
                                HTTP_X_REQUESTED_WITH='XMLHttpRequest'))

    def test_pending_refresh_is_a_read_only_fallback_without_scripts(self):
        for status in ('QU', 'G', 'D'):
            with self.subTest(status=status):
                Submission.objects.filter(pk=self.submission.pk).update(status=status)
                page, fragment = self.reports()
                refresh = fromstring(page.content).get_element_by_id('refresh-result')
                self.assertEqual(refresh.getparent().get('method'), 'get')
                self.assertEqual(refresh.getparent().get('action'), self.status)
                self.assertEqual(refresh.get('type'), 'submit')
                self.assertEqual('hidden' in refresh.attrib, status == 'D')
                self.assertNotContains(fragment, 'id="refresh-result"')

    def test_in_progress_verdicts_share_pending_label_in_page_and_fragment(self):
        for status in Submission.IN_PROGRESS_GRADING_STATUS:
            with self.subTest(status=status):
                Submission.objects.filter(pk=self.submission.pk).update(status=status, result=None)
                for response in self.reports():
                    doc = fromstring(response.content)
                    verdict = doc.get_element_by_id('verdict-title').text_content().strip()
                    self.assertEqual(verdict, 'Pending')
                    summary, = doc.xpath('//section[@class="result-summary"]')
                    self.assertEqual(summary.get('data-status'), status)
                    self.assertEqual(summary.get('data-graded'), '0')
                    self.assertNotIn('Queued', verdict)
                    self.assertNotIn('Processing', verdict)
                    self.assertNotIn('Grading', verdict)

    def report_access(self, response):
        doc = fromstring(response.content.decode())
        summary = doc.xpath('//section[@class="result-summary"]')[0]
        self.assertEqual(summary.get('data-viewer'), str(self.solver.pk))
        return doc.get_element_by_id('case-report').get('data-access')

    def test_compilation_result_handles_missing_output_and_escapes_ansi_text(self):
        attempt = Submission.objects.filter(pk=self.submission.pk)
        for log in (None, '', '   \n', '\x1b[31merror <tag> & text\x1b[0m\nline two'):
            with self.subTest(log=log):
                attempt.update(status='CE', result='CE', error=log)
                for response in self.reports():
                    self.assertEqual(response.status_code, 200)
                    self.assertIn('private', response['Cache-Control'])
                    self.assertIn('no-store', response['Cache-Control'])
                    self.assertNotContains(response, 'id="case-jump"')
                    if log and log.strip():
                        doc = fromstring(response.content)
                        output = doc.get_element_by_id('compiler-output')
                        self.assertEqual(output.text_content(), 'error <tag> & text\nline two')
                        self.assertFalse(output.xpath('.//tag'))
                        self.assertTrue(output.xpath('.//span'))
                        self.assertTrue(doc.xpath('//button[@data-copy-target="#compiler-output" and @hidden]'))
                    else:
                        self.assertContains(response, 'No compiler output is available')
                        self.assertNotContains(response, 'id="copy-compiler-output"')

    def test_compiler_links_and_log_use_the_same_permissions_on_refresh(self):
        log = 'ranges.cpp:2:3: \x1b[31merror:\x1b[m <script> & text\n  |   ^\n'
        Submission.objects.filter(pk=self.submission.pk).update(status='CE', result='CE', error=log)
        SubmissionSource.objects.create(submission=self.submission, source='private_line\nabc\n')
        source = reverse('submission_source', args=[self.submission.pk])
        edit = reverse('problem_submit', args=[self.problem.code, self.submission.pk])
        viewer = create_user('reader', user_permissions=['view_all_submission'])
        editor = create_user('editor', user_permissions=['view_all_submission', 'resubmit_other'])
        for user, allowed in ((self.solver, True), (viewer, False), (editor, True)):
            self.client.force_login(user)
            for response in self.reports():
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'private_line')
                doc = fromstring(response.content.decode())
                self.assertEqual(doc.find_class('result-summary')[0].get('data-can-resubmit'), str(int(allowed)))
                self.assertEqual(doc.xpath('//a[@data-diagnostic]/@href'), [source + '#line-2:3'])
                self.assertEqual(doc.xpath('//a[@class="issue-edit"]/@href'), [edit + '#line-2:3'] if allowed else [])
                self.assertEqual(doc.find_class('issue-message')[0].text, '<script> & text')
                self.assertNotIn('open', doc.get_element_by_id('compiler-log').attrib)
                output = doc.get_element_by_id('compiler-output')
                self.assertEqual(output.text_content(), 'ranges.cpp:2:3: error: <script> & text\n  |   ^\n')
                self.assertFalse(output.xpath('.//script|.//*[@style]'))
                self.assertTrue(output.find_class('ansi31'))
        self.problem.submission_source_visibility_mode = SubmissionSourceAccess.ONLY_OWN
        self.problem.save(update_fields=['submission_source_visibility_mode'])
        self.client.force_login(create_user('stranger'))
        for response in self.reports():
            self.assertNotContains(response, 'data-diagnostic', status_code=403)
            self.assertNotContains(response, 'ranges.cpp', status_code=403)

    def test_refresh_preserves_the_report_origin_for_compiler_lines_only(self):
        Submission.objects.filter(pk=self.submission.pk).update(
            status='CE', result='CE', error='ranges.cpp:1:2: error: missing expression',
        )
        SubmissionSource.objects.create(submission=self.submission, source='int x = ;')
        origin = reverse('user_submissions', args=['ranges', 'solver'])
        params = {'list': origin, 'status': ['CE', 'WA'], 'paused': '1', 'rejudge': 'all', 'updates': 'page'}
        report = fromstring(self.client.get(self.status, params).content)
        refresh = report.xpath('//*[@id="refresh-result"]/../input')
        self.assertEqual([(field.name, field.value) for field in refresh], [
            ('list', origin), ('status', 'CE'), ('status', 'WA'), ('at', str(self.submission.pk)), ('paused', '1'),
        ])
        query = report.find_class('judging-status')[0].get('data-url')
        self.assertEqual(urlparse(query).path, self.fragment)
        fragment = fromstring(self.client.get(query + '&id=%d' % self.submission.pk).content)
        for doc in (report, fragment):
            link, = doc.xpath('//a[@data-diagnostic]/@href')
            self.assertEqual(urlparse(link).fragment, 'line-1:2')
            self.assertEqual(urlparse(link).query, urlparse(query).query)
            self.assertNotIn('?', doc.find_class('issue-edit')[0].get('href'))

    def test_unavailable_sources_and_unmapped_compiler_messages_keep_the_log(self):
        attempt = Submission.objects.filter(pk=self.submission.pk)
        warning = 'ranges.cpp:1: warning: deprecated'
        attempt.update(status='CE', result='CE', error=warning)
        for response in self.reports():
            self.assertContains(response, warning)
            self.assertNotContains(response, 'data-diagnostic')
        SubmissionSource.objects.create(submission=self.submission, source='int a;')
        for status, log, opened in (('CE', warning, True), ('D', warning, False),
                                    ('CE', warning + '\nheader.h:1: error: missing', True)):
            attempt.update(status=status, error=log, result='CE' if status == 'CE' else 'AC')
            for response in self.reports():
                doc = fromstring(response.content.decode())
                self.assertEqual('open' in doc.get_element_by_id('compiler-log').attrib, opened)
                self.assertEqual(doc.get_element_by_id('compiler-output').text_content(), log)
                self.assertTrue(doc.xpath('//a[@data-diagnostic]/@href')[0].endswith('#line-1'))
                self.assertEqual(doc.find_class('issue-warning')[0].text, 'Warning')
        for status in ('IE', 'G', 'P', 'QU'):
            attempt.update(status=status)
            for response in self.reports():
                self.assertNotContains(response, 'data-diagnostic')
        attempt.update(status='CE')
        Language.objects.filter(pk=self.language.pk).update(file_only=True)
        for response in self.reports():
            self.assertNotContains(response, 'data-diagnostic')
            self.assertContains(response, warning)
            self.assertNotContains(response, 'data-resubmit')

    @patch('judge.views.submission.get_problem_testcases_data')
    def test_diagnostics_require_access_and_preserve_line_breaks_without_scripts(self, get_data):
        get_data.return_value = {8: {'input': '\nfirst\n<second>\n', 'answer': 'one & two\n'}}
        self.problem.testcase_visibility_mode = ProblemTestcaseAccess.AUTHOR_ONLY
        self.problem.allow_view_feedback = False
        self.problem.save(update_fields=['testcase_visibility_mode', 'allow_view_feedback'])
        attempt = Submission.objects.filter(pk=self.submission.pk)
        attempt.update(status='D', result='WA', case_points=0, case_total=1)
        case = SubmissionTestCase.objects.create(
            submission=self.submission, case=8, status='WA', points=0, total=1,
            extended_feedback='line 1\n<script>hidden</script>\n', output='12345private',
        )
        for response in self.reports():
            self.assertNotContains(response, 'line 1')
            self.assertNotContains(response, '12345private')
            self.assertNotContains(response, 'id="case-jump"')
            self.assertNotContains(response, 'class="case-feedback"')
        get_data.assert_not_called()
        contest = create_contest('live', is_visible=True)
        task = create_contest_problem(contest, self.problem, output_prefix_override=5)
        entry = create_contest_participation(contest, self.solver.profile)
        ContestSubmission.objects.create(problem=task, participation=entry, submission=self.submission)
        attempt.update(contest_object=contest)
        self.problem.testcase_visibility_mode = ProblemTestcaseAccess.ALWAYS
        self.problem.save(update_fields=['testcase_visibility_mode'])
        for response in self.reports():
            self.assertEqual(self.report_access(response), 'cases:all:5')
            doc = fromstring(response.content.decode())
            self.assertNotContains(response, '12345private')
            self.assertFalse(doc.xpath('//tr[@class="case-row"]//button | //tr[@class="case-feedback"][@hidden]'))
            self.assertTrue(doc.xpath('//template[@id="case-disclosure"]/button[@aria-expanded="false"]'))
            for kind, value in [('note', case.extended_feedback), ('output', '12345'),
                                ('input', get_data.return_value[8]['input']), ('answer', 'one & two\n')]:
                key = '%s-%d' % (kind, case.pk)
                block = doc.get_element_by_id(key)
                self.assertEqual(block.text_content(), value)
                self.assertFalse(block.xpath('.//script | .//second'))
                self.assertEqual(doc.get_element_by_id('copy-' + key).get('data-copy-target'), '#' + key)

        task.output_prefix_override = 2
        task.save(update_fields=['output_prefix_override'])
        for response in self.reports():
            self.assertEqual(self.report_access(response), 'cases:all:2')
            self.assertNotContains(response, '12345')

    def test_contest_does_not_expose_the_practice_feedback_preview(self):
        self.problem.testcase_visibility_mode = ProblemTestcaseAccess.AUTHOR_ONLY
        self.problem.allow_view_feedback = False
        self.problem.save(update_fields=['testcase_visibility_mode', 'allow_view_feedback'])
        attempt = Submission.objects.filter(pk=self.submission.pk)
        attempt.update(status='D', result='WA', case_points=0, case_total=2)
        for number in (5, 19):
            SubmissionTestCase.objects.create(submission=self.submission, case=number, status='WA',
                                              extended_feedback='diagnostic-%d' % number, points=0, total=1)
        for response in self.reports():
            self.assertEqual(self.report_access(response), 'cases:1:hidden')
            self.assertContains(response, 'diagnostic-5')
            self.assertNotContains(response, 'diagnostic-19')
            self.assertNotContains(response, 'id="failed-only"')
            self.assertContains(response, 'id="next-failure"')
        contest = create_contest('live', is_visible=True, end_time=timezone.now() + timedelta(hours=1))
        attempt.update(contest_object=contest)
        for response in self.reports():
            self.assertEqual(self.report_access(response), 'cases:0:hidden')
            self.assertNotContains(response, 'diagnostic-5')
            self.assertNotContains(response, 'diagnostic-19')
            self.assertNotContains(response, 'class="case-feedback"')

    def test_report_leads_with_the_verdict_and_finds_failures_inside_a_batch(self):
        SubmissionSource.objects.create(submission=self.submission, source='code')
        attempt = Submission.objects.filter(pk=self.submission.pk)
        attempt.update(status='D', result='WA', points=3, case_points=50, case_total=100, memory=1024, time=0.1)
        cases = [
            SubmissionTestCase.objects.create(
                submission=self.submission, case=index * 2, batch=batch, status=status,
                time=0.01, memory=1024, points=10 if status == 'AC' else 0, total=10,
            )
            for index, (batch, status) in enumerate([(1, 'SC'), (1, 'WA'), (1, 'TLE'), (2, 'AC'), (2, 'SC')], 1)
        ]
        for path, params in ((self.status, {}), (self.fragment, {'id': self.submission.pk})):
            response = self.client.get(path, params, HTTP_ACCEPT_LANGUAGE='en')
            doc = fromstring(response.content)
            if path == self.status:
                self.assertTrue(doc.xpath('//*[@id="verdict-title"]/following::*[@data-resubmit]'))
            else:
                self.assertFalse(doc.xpath('//*[@data-resubmit]'))
            self.assertContains(response, '50 / 100')
            self.assertContains(response, 'Test score')
            self.assertContains(response, 'Awarded points')
            labels = [cell.text_content().strip() for cell in doc.xpath('//tr[@class="case-row"]/th')]
            self.assertEqual(labels, ['#%d' % case.case for case in cases])
            self.assertEqual(doc.xpath('//tr[@data-failed]/@id'), ['case-%d' % case.id for case in cases[1:3]])
            self.assertEqual(doc.xpath('//tr[@data-failed]/@data-number'), ['4', '6'])
            self.assertEqual(doc.xpath('//a[starts-with(@href, "#case-")]/@href'), ['#case-%d' % cases[1].id])
            self.assertIn('#4', doc.get_element_by_id('first-failure').text_content())
            self.assertEqual(doc.get_element_by_id('failed-only').get('aria-pressed'), 'false')
            count, = doc.xpath('//*[@class="case-count"]')
            self.assertIn('5', count.text_content())
            self.assertEqual(count.get('data-filtered'), 'Showing 2 of 5')
            self.assertEqual(doc.xpath('//table[contains(@class, "submissions-status-table")]/@aria-labelledby'),
                             ['case-heading batch-1', 'case-heading batch-2'])
            self.assertEqual(doc.get_element_by_id('case-number').get('aria-describedby'), 'case-error')
        attempt.update(status='G')
        pending = self.client.get(self.fragment, {'id': self.submission.pk})
        self.assertNotContains(pending, 'id="failed-only"')
        self.assertNotContains(pending, 'class="case-count"')
        self.assertNotContains(pending, '50 / 100')

    def test_timeout_keeps_the_language_limit_in_both_the_summary_and_live_cases(self):
        self.problem.language_limits.create(language=self.language, time_limit=0.000125, memory_limit=65536)
        Submission.objects.filter(pk=self.submission.pk).update(
            status='D', result='TLE', case_points=0, case_total=1, time=0.001, memory=1536,
        )
        SubmissionTestCase.objects.create(
            submission=self.submission, case=1, status='TLE', points=0, total=1, time=0.001, memory=1536,
        )
        for path, params in ((self.status, {}), (self.fragment, {'id': self.submission.pk})):
            for lang, limit in [('vi', '0,125'), ('en', '0.125')]:
                with self.subTest(path=path, lang=lang):
                    response = self.client.get(path, params, HTTP_ACCEPT_LANGUAGE=lang)
                    self.assertContains(response, '&gt;<span>%s<span class="metric-unit"> ms' % limit, count=2)
                    self.assertNotContains(response, '&lt; 1<span class="metric-unit"> ms')

    def test_batch_summary_and_api_distinguish_skips_from_failures_without_leaking_cases(self):
        def api_detail():
            request = RequestFactory().get('/api/v2/submission/%d' % self.submission.pk)
            request.user = self.solver
            response = APISubmissionDetail.as_view()(request, submission=self.submission.pk)
            self.assertEqual(response.status_code, 200)
            return json.loads(response.content)['data']['object']

        attempt = Submission.objects.filter(pk=self.submission.pk)
        attempt.update(status='D', result='WA', points=0, case_points=0, case_total=30, memory=1024, time=0.1)
        groups = [(None, 'AC'), (0, 'SC'), (0, 'WA'), (0, 'TLE'), (1, 'AB'), (2, 'SC')]
        for index, (batch, status) in enumerate(groups, 1):
            SubmissionTestCase.objects.create(
                submission=self.submission, case=index, batch=batch, status=status, points=0, total=10,
                feedback='private details', time=0.01, memory=128,
            )
        detail = api_detail()
        self.assertEqual([item['type'] for item in detail['cases']], ['case', 'batch', 'batch', 'batch'])
        self.assertEqual([item['status'] for item in detail['cases'][1]['cases']], ['SC', 'WA', 'TLE'])
        self.assertEqual(detail['time'], 0.1)

        self.problem.testcase_result_visibility_mode = ProblemTestcaseResultAccess.ONLY_BATCH_RESULT
        self.problem.save(update_fields=['testcase_result_visibility_mode'])
        detail = api_detail()
        self.assertIsNone(detail['time'])
        self.assertIsNone(detail['memory'])
        self.assertEqual(detail['cases'], [
            {'type': 'batch', 'batch_id': index, 'status': status, 'points': 0, 'total': 10}
            for index, status in enumerate(['WA', 'AB', 'SC'])
        ])
        for path, params in ((self.status, {}), (self.fragment, {'id': self.submission.pk})):
            response = self.client.get(path, params, HTTP_ACCEPT_LANGUAGE='en')
            headers = fromstring(response.content).xpath('//h3[@class="batch-heading"]')
            self.assertEqual(len(headers), 3)
            self.assertIn('Batch #0', headers[0].text_content())
            self.assertIn('Wrong Answer', headers[0].text_content())
            self.assertIn('Aborted', headers[1].text_content())
            self.assertIn('Short Circuited', headers[2].text_content())
            self.assertNotContains(response, 'private details')
            self.assertNotContains(response, '#case-')
            self.assertNotContains(response, 'case-count')
        attempt.update(status='G')
        pending = self.client.get(self.fragment, {'id': self.submission.pk}, HTTP_ACCEPT_LANGUAGE='en')
        self.assertIn('Grading', fromstring(pending.content).xpath('//h3[@class="batch-heading"]')[-1].text_content())
        self.assertNotContains(pending, 'Short Circuited')
        self.problem.testcase_result_visibility_mode = ProblemTestcaseResultAccess.ONLY_SUBMISSION_RESULT
        self.problem.save(update_fields=['testcase_result_visibility_mode'])
        self.assertEqual(api_detail()['cases'], [])

    def test_testcases_respect_visibility_in_page_and_fragment(self):
        Submission.objects.filter(pk=self.submission.pk).update(
            status='D', result='AC', points=0.5, case_points=5, case_total=10, time=0.1, memory=1024,
        )
        SubmissionTestCase.objects.create(
            submission=self.submission, case=1, batch=1, status='AC', points=5, total=10,
            feedback='restricted feedback', extended_feedback='restricted note', output='restricted output',
            time=0.1, memory=1024,
        )
        for visibility in (ProblemTestcaseResultAccess.ONLY_BATCH_RESULT,
                           ProblemTestcaseResultAccess.ONLY_SUBMISSION_RESULT):
            self.problem.testcase_result_visibility_mode = visibility
            self.problem.save(update_fields=['testcase_result_visibility_mode'])
            for response in (self.client.get(self.status), self.client.get(self.fragment, {'id': self.submission.pk})):
                self.assertContains(response, 'data-graded="1"')
                self.assertContains(response, 'class="verdict sub-result _AC"')
                self.assertNotContains(response, 'class="metric-unit"')
                self.assertNotContains(response, 'KiB')
                self.assertNotContains(response, 'restricted feedback')
                self.assertNotContains(response, 'restricted output')
                self.assertNotContains(response, 'restricted note')
                self.assertNotContains(response, 'id="case-jump"')
                self.assertNotContains(response, 'data-number=')
                self.assertNotContains(response, 'id="case-disclosure"')
                self.assertNotContains(response, 'id="first-failure"')
                self.assertNotContains(response, 'class="case-row"')
                self.assertNotContains(response, 'id="failed-only"')
                self.assertNotContains(response, 'class="case-count"')
                self.assertNotContains(response, '#case-')
                if visibility == ProblemTestcaseResultAccess.ONLY_BATCH_RESULT:
                    self.assertContains(response, 'class="batch-heading"')
                    self.assertContains(response, '5 / 10')
                else:
                    self.assertNotContains(response, 'class="batch-heading"')
                    self.assertNotContains(response, '5 / 10')
        self.client.logout()
        url = '%s?id=%d' % (self.fragment, self.submission.pk)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlparse(response.url).path, reverse('auth_login'))
        self.assertEqual(parse_qs(urlparse(response.url).query)['next'], [url])
        ajax = self.client.get(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(ajax.status_code, 401)
        self.assertEqual(ajax.content, b'')
        self.assertIn('no-store', ajax['Cache-Control'])
        self.problem.submission_source_visibility_mode = SubmissionSourceAccess.ONLY_OWN
        self.problem.save(update_fields=['submission_source_visibility_mode'])
        self.client.force_login(create_user('viewer'))
        for response in self.reports():
            self.assertNotContains(response, 'restricted feedback', status_code=403)
            self.assertIn('no-store', response['Cache-Control'])


class SubmissionHistoryTestCase(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.solver = create_user('river')
        cls.other = create_user('brook')
        cls.language = Language.objects.get(key='CPP17')
        cls.group = create_organization('team', is_unlisted=False)
        cls.solver.profile.organizations.add(cls.group)
        cls.problem = create_problem(
            'ranges', is_public=True, organizations=['team'],
            submission_source_visibility_mode=SubmissionSourceAccess.ONLY_OWN,
        )
        cls.task = create_problem('maze', is_public=True)
        cls.partial = Submission.objects.create(
            problem=cls.problem, user=cls.solver.profile, language=cls.language, status='D', result='WA',
            time=0.132, memory=6172, case_points=50, case_total=100, is_pretested=True,
        )
        SubmissionSource.objects.create(submission=cls.partial, source='int main() {}')
        cls.other_attempt = Submission.objects.create(
            problem=cls.problem, user=cls.other.profile, language=cls.language, status='D', result='AC',
            case_points=100, case_total=100, time=0, memory=0, points=1,
        )
        cls.failure = Submission.objects.create(
            problem=cls.task, user=cls.solver.profile, language=cls.language, status='CE', result='CE',
        )
        cls.history = reverse('all_submissions')
        cls.fragment = reverse('submission_single_query')

    def setUp(self):
        cache.clear()

    def assert_history(self, path, params, expected):
        response = self.client.get(path, params)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row.pk for row in response.context_data['submissions']], [row.pk for row in expected])
        return response

    def test_live_statistics_have_matching_categories_and_a_separate_retry(self):
        page = fromstring(self.client.get(self.history).content)
        stats, = page.xpath('//details[@class="submission-stats"]')
        categories = self.client.get(self.history, {'results': ''}).json()['categories']
        self.assertEqual(stats.xpath('.//@data-category'), [entry['code'] for entry in categories])
        self.assertEqual(len(stats.xpath('.//span[@class="stats-count"]')), len(categories))
        self.assertCountEqual(stats.xpath('.//*[@data-category and not(@hidden)]/@data-category'), ['AC', 'WA', 'CE'])
        self.assertTrue(stats.xpath('.//*[@class="stats-recovery" and @hidden]/button[@type="button"]'))
        self.assertFalse(stats.xpath('.//*[@class="submission-disconnected"]'))

    def test_submission_list_exposes_caption_bars_and_one_pending_label(self):
        page = fromstring(self.client.get(self.history, HTTP_ACCEPT_LANGUAGE='en').content)
        caption = page.get_element_by_id('submission-table-caption')
        self.assertIn('Submissions:', caption.text_content())
        results = self.client.get(self.history, {'results': ''}).json()
        self.assertEqual(caption.get('data-caption-total'), str(results['total']))
        stats = page.xpath('//details[@class="submission-stats"]')[0]
        categories = results['categories']
        self.assertEqual(len(stats.xpath('.//span[@class="stats-bar"]')), len(categories))
        self.assertFalse(stats.xpath('.//*[@data-stats-chart]'))
        self.assertTrue(stats.xpath('.//*[@data-category="AC"]/@style'))
        self.assertTrue(stats.xpath('.//*[@data-category="PENDING"]//span[@class="stats-bar-fill"]'))

        for status in Submission.IN_PROGRESS_GRADING_STATUS:
            with self.subTest(status=status):
                Submission.objects.filter(pk=self.partial.pk).update(status=status, result=None)
                row = self.client.get(self.fragment, {'id': self.partial.pk}, HTTP_ACCEPT_LANGUAGE='en')
                self.assertContains(row, 'data-verdict="Pending"')
                self.assertNotContains(row, 'data-verdict="Queued"')
                self.assertNotContains(row, 'data-verdict="Processing"')
                self.assertNotContains(row, 'data-verdict="Grading"')

    def test_staff_status_filter_uses_one_pending_choice_for_legacy_progress_states(self):
        staff = create_user('submission_staff', is_staff=True)
        self.client.force_login(staff)
        page = self.client.get(self.history, {'status': 'G'}, HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(page, 'value="PENDING"')
        status_choices = fromstring(page.content).xpath(
            '//div[contains(@class, "submission-choices") and @aria-label="Status"]',
        )[0]
        self.assertEqual(len(status_choices.xpath('.//input[@name="status" and @value="PENDING"]')), 1)
        for status in Submission.IN_PROGRESS_GRADING_STATUS:
            self.assertFalse(status_choices.xpath('.//input[@name="status" and @value="%s"]' % status))
        self.assertContains(page, '<input type="hidden" name="status" value="G">', html=True)
        self.assertContains(page, 'data-remove-filter')
        self.assertContains(page, '>Pending<')

    def test_day_uses_local_midnights_and_keeps_filters_across_tabs(self):
        self.solver.profile.timezone = 'America/Toronto'
        self.solver.profile.save(update_fields=['timezone'])
        self.client.force_login(self.solver)
        for day, start, hours in [('2025-03-09', 5, 23), ('2025-11-02', 4, 25)]:
            with self.subTest(day=day):
                midnight = datetime.fromisoformat(day).replace(hour=start, tzinfo=timezone.utc)
                next_day = midnight + timedelta(hours=hours)
                Submission.objects.filter(pk=self.partial.pk).update(date=midnight)
                Submission.objects.filter(pk=self.failure.pk).update(date=next_day - timedelta(microseconds=1))
                Submission.objects.filter(pk=self.other_attempt.pk).update(date=next_day)
                params = {'date': day}
                first = self.assert_history(self.history, params, [self.failure, self.partial])
                self.assertEqual(first.context_data['results']['total'], 2)
                self.assertFalse(first.context_data['site_wide_results'])
                self.assertContains(first, 'data-day="%s"' % day)
                self.assertContains(first, day + ' · America/Toronto')
                self.assertEqual(parse_qs(urlparse(first.context_data['my_submissions_link']).query), {'date': [day]})
                params.update(username='river', problem='ranges', language='CPP17', status='WA',
                              organization=self.group.pk)
                page = self.assert_history(self.history, params, [self.partial])
                self.assertEqual(page.context_data['results']['total'], 1)
                clear_day = page.context_data['active_choices'][0][2]
                self.assertEqual(parse_qs(urlparse(clear_day).query),
                                 {key: [str(value)] for key, value in params.items() if key != 'date'})
                self.assertEqual(self.client.get(self.history, {**params, 'results': ''}).json()['total'], 1)
                Submission.objects.filter(pk=self.partial.pk).update(date=midnight - timedelta(microseconds=1))
                self.assertEqual(self.client.get(self.history, {**params, 'results': ''}).json()['total'], 0)

    def test_invalid_and_repeated_days_offer_a_correction_without_widening_scope(self):
        for day in ('2025-02-29', '2024-2-9', '0001-01-01', '9999-12-31', ['2026-01-01', ''], ['', '']):
            with self.subTest(day=day):
                response = self.assert_history(self.history, {'date': day}, [])
                self.assertTrue(response.context_data['day_error'])
                self.assertEqual(response.context_data['results']['total'], 0)
                form = fromstring(response.content)
                field, = form.xpath('//input[@name="date"]')
                self.assertFalse(field.xpath('ancestor::details | ancestor::*[@hidden]'))
                self.assertTrue(field.xpath('@required'))
                self.assertTrue(form.xpath('//form[@id=$target]', target=field.get('form')))
                self.assertEqual(field.get('aria-describedby'), 'day-error')
                self.assertEqual(response.context_data['active_choices'][0][2], '.')
        self.assert_history(self.history, {'date': ''}, [self.failure, self.other_attempt, self.partial])

    @override_settings(DEFAULT_USER_TIME_ZONE='Asia/Ho_Chi_Minh')
    def test_ranked_day_picks_the_best_attempt_inside_the_local_date(self):
        path = reverse('ranked_submissions', args=[self.problem.code])
        start = datetime(2024, 2, 28, 17, tzinfo=timezone.utc)
        Submission.objects.filter(pk=self.partial.pk).update(points=0.5, date=start)
        Submission.objects.filter(pk=self.other_attempt.pk).update(date=start + timedelta(days=1))
        better = Submission.objects.create(user=self.solver.profile, language=self.language, problem=self.problem,
                                           status='D', result='AC', points=1, time=0.01)
        Submission.objects.filter(pk=better.pk).update(date=start - timedelta(microseconds=1))
        page = self.assert_history(path, {'date': '2024-02-29'}, [self.partial])
        self.assertEqual(page.context_data['results']['total'], 1)
        self.assertIn('date=2024-02-29', page.context_data['all_submissions_link'])
        self.assertEqual(self.client.get(path, {'date': '2024-02-29', 'results': ''}).json()['total'], 1)
        self.assert_history(path, {'date': '2024-02-28'}, [better])
        self.assert_history(path, {'date': '2024-02-30'}, [])

    @patch('judge.views.submission.SubmissionsListBase.paginate_by', 1)
    @override_settings(DEFAULT_USER_TIME_ZONE='UTC')
    def test_filtered_page_two_retains_the_chosen_day_and_total(self):
        Submission.objects.update(date=datetime(2024, 2, 29, 12, tzinfo=timezone.utc))
        params = {'date': '2024-02-29', 'username': 'river'}
        second = self.assert_history(reverse('all_submissions', args=[2]), params, [self.partial])
        self.assertEqual(second.context_data['results']['total'], 2)
        self.assertContains(second, 'href=".?date=2024-02-29&amp;username=river"')
        self.assertContains(second, 'value="2024-02-29"')

    @patch('judge.views.submission.SubmissionsListBase.paginate_by', 1)
    def test_comparison_returns_to_the_original_filtered_row_from_either_file(self):
        self.client.force_login(self.solver)
        current = Submission.objects.create(
            user=self.solver.profile, language=self.language, problem=self.problem, status='D', result='AC',
        )
        SubmissionSource.objects.create(submission=current, source='int main() { return 0; }')
        Submission.objects.create(user=self.solver.profile, language=self.language, problem=self.problem,
                                  status='D', result='WA')
        origin = reverse('all_submissions', args=[2])
        filters = {'username': 'river', 'status': ['WA', 'AC'], 'language': ['PY3', 'CPP17']}
        page = self.assert_history(origin, filters, [current])
        row = fromstring(page.content).get_element_by_id(str(current.pk))
        report_url = row.find_class('sub-id')[0].find('a').get('href')
        self.assertEqual(row.find_class('sub-result')[0].get('href'), report_url)
        applied = {'username': ['river'], 'status': ['AC', 'WA'], 'language': ['CPP17', 'PY3']}
        self.assertEqual(parse_qs(urlparse(report_url).query), dict(applied, list=[origin]))
        source, = row.xpath('.//a[starts-with(@href,"/src/")]/@href')
        self.assertEqual(urlparse(source).query, urlparse(report_url).query)

        report = fromstring(self.client.get(report_url).content)
        self.assertEqual(report.find_class('submission-share')[0].get('data-copy-link'), urlparse(report_url).path)
        self.assertNotIn('?', report.xpath('//a[@data-resubmit]/@href')[0])
        compare, = report.xpath('//a[starts-with(@href,"/submissions/diff?")]/@href')
        diff = fromstring(self.client.get(compare).content)
        share = urlparse(diff.find_class('submission-share')[0].get('data-copy-link'))
        self.assertEqual(parse_qs(share.query), {'first_id': [str(self.partial.pk)], 'second_id': [str(current.pk)]})
        files = diff.xpath('//a[@data-source-url]/@href')
        self.assertEqual([urlparse(path).path for path in files],
                         [reverse('submission_source', args=[row.pk]) for row in (self.partial, current)])
        for path in files:
            reader = fromstring(self.client.get(path).content)
            self.assertEqual(reader.find_class('submission-share')[0].get('data-copy-link'), urlparse(path).path)
            self.assertFalse(reader.xpath('//a[contains(@href,"/raw?")]'))
            back = urlparse(reader.find_class('back-link')[0].get('href'))
            self.assertEqual(back.path, origin)
            self.assertEqual(parse_qs(back.query), dict(applied, at=[str(current.pk)]))
            self.assertEqual(back.fragment, 'submission-%d' % current.pk)
            restored = fromstring(self.client.get(back.geturl()).content)
            self.assertEqual(restored.get_element_by_id(back.fragment).get('href'), report_url)
            self.assertFalse(restored.xpath('//ul[@class="pagination"]//a[contains(@href,"at=")]'))

    def test_direct_and_invalid_origins_keep_clean_report_and_diff_links(self):
        self.client.force_login(self.solver)
        report = reverse('submission_status', args=[self.partial.pk])
        source = reverse('submission_source', args=[self.partial.pk])
        for path in (None, 'https://example.org/', '//example.org/', '/submissions/diff', '/submissions/0',
                     '/submissions/?rejudge=all', '/user/../submissions/', [self.history, self.history]):
            with self.subTest(path=path):
                page = self.client.get(report, {'list': path} if path else {})
                self.assertNotContains(page, 'class="submission-path"')
                self.assertContains(page, 'href="%s"' % source)
        self.assertContains(self.client.get(source), 'href="%s"' % report)
        diff = self.client.get(reverse('diff_submissions'), {'first_id': self.partial.pk, 'second_id': self.partial.pk})
        self.assertContains(diff, 'href="%s"' % source, count=2)
        self.assertContains(diff, 'href="%s"' % report)
        self.assertNotContains(diff, '{{ submission_query }}')

    @patch('judge.views.submission.SubmissionsListBase.paginate_by', 1)
    def test_paging_keeps_pause_but_discards_the_previous_row_and_actions(self):
        self.client.force_login(self.solver)
        filters = {'status': ['CE', 'WA'], 'paused': ['1']}
        for index, row in enumerate((self.failure, self.partial), 1):
            path = reverse('all_submissions', args=[index])
            page = self.client.get(path, dict(filters, at=row.pk, export='1'))
            document = fromstring(page.content)
            links = document.xpath('//ul[@class="pagination"]//a/@href')
            self.assertTrue(links)
            for link in links:
                self.assertEqual(parse_qs(urlparse(link).query), filters)
            report, = document.xpath('//a[@data-status-link]/@href')
            self.assertEqual(parse_qs(urlparse(report).query)['paused'], ['1'])
            back = self.client.get(report).context_data['submission_return']
            self.assertEqual(parse_qs(urlparse(back).query), dict(filters, at=[str(row.pk)]))

    @patch('judge.views.submission.SubmissionsListBase.paginate_by', 1)
    def test_return_relocates_visible_matches_and_recovers_a_deleted_last_page(self):
        self.client.force_login(self.solver)
        params = {'at': self.partial.pk, 'paused': '1', 'status': ['CE', 'WA']}
        for name, args in (('all_submissions', []), ('all_user_submissions', ['river'])):
            path = reverse(name, args=args)
            second = reverse(name, args=[*args, 2])
            for start in (path, reverse(name, args=[*args, 9])):
                response = self.client.get(start, params)
                self.assertEqual(response.status_code, 302)
                target = urlparse(response.url)
                self.assertEqual(target.path, second)
                self.assertEqual(target.fragment, 'submission-%d' % self.partial.pk)
                self.assertEqual(parse_qs(target.query), {
                    'at': [str(self.partial.pk)], 'paused': ['1'], 'status': ['CE', 'WA'], 'relocated': ['1'],
                })
                self.assertContains(self.client.get(response.url), 'data-return-row', count=1)
            stale = self.client.get(second, dict(params, status='CE'), follow=True)
            self.assertEqual(len(stale.redirect_chain), 1)
            self.assertTrue(stale.context_data['missing_submission'])
            self.assertEqual(list(stale.context_data['submissions']), [self.failure])
            self.assertEqual(self.client.get(second, {'status': 'CE'}).status_code, 404)

    @patch('judge.views.submission.SubmissionsListBase.paginate_by', 1)
    def test_return_stops_redirecting_when_the_row_moves_twice(self):
        self.client.force_login(self.solver)
        params = {'status': ['CE', 'WA'], 'at': self.partial.pk}
        moved = self.client.get(self.history, params)
        self.assertEqual(moved.status_code, 302)
        newest = Submission.objects.create(user=self.solver.profile, language=self.language, problem=self.problem,
                                           status='D', result='WA')
        page = self.client.get(moved.url)
        self.assertEqual(page.status_code, 200)
        self.assertTrue(page.context_data['missing_submission'])
        self.assertNotIn('relocated', page.context_data['submission_query'])
        self.assertNotIn('relocated', page.context_data['page_suffix'])
        Submission.objects.filter(pk__in=[newest.pk, self.failure.pk]).delete()
        recovered = self.client.get(moved.url, follow=True)
        self.assertEqual(len(recovered.redirect_chain), 1)
        self.assertFalse(recovered.context_data['missing_submission'])
        self.assertEqual(recovered.context_data['page_obj'].number, 1)

    def test_return_checks_visibility_even_for_known_ids_and_retains_fixed_routes(self):
        self.client.force_login(self.solver)
        report = reverse('submission_status', args=[self.partial.pk])
        team = reverse('submission_list_organization', args=[self.group.slug])
        for path in (team, reverse('all_user_submissions_old', args=['river']),
                     reverse('all_user_submissions', args=['Hà+Anh']), reverse('ranked_submissions', args=['ranges'])):
            page = self.client.get(report, {'list': path, 'at': ['5', '7'], 'paused': ['1', '0'], 'rejudge': 'all'})
            self.assertEqual(page.context_data['submission_return'],
                             '%s?at=%d#submission-%d' % (path, self.partial.pk, self.partial.pk))
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(team, {'at': self.partial.pk}).status_code, 403)
        self.assertEqual(self.client.get(report, {'list': self.history}).status_code, 403)
        hidden = create_problem('internal', is_public=False)
        run = Submission.objects.create(user=self.solver.profile, language=self.language, problem=hidden)
        self.assertTrue(self.client.get(self.history, {'at': run.pk}).context_data['missing_submission'])
        for malformed in ('0', '-1', '1.0', '1' * 17, ['1', '2']):
            self.assertNotContains(self.client.get(self.history, {'at': malformed}), 'data-return-row')

    @patch('judge.views.submission.SubmissionsListBase.paginate_by', 1)
    def test_ranked_returns_keep_score_order_and_do_not_repeat_the_ranking_query(self):
        Submission.objects.filter(pk=self.partial.pk).update(points=2)
        path = reverse('ranked_submissions', args=[self.problem.code])
        with CaptureQueriesContext(connection) as queries:
            response = self.assert_history(path, {'at': self.partial.pk}, [self.partial])
        self.assertEqual(sum('AS highscore' in query['sql'] for query in queries), 2)
        self.assertFalse(response.context_data['missing_submission'])
        missing = self.assert_history(path, {'at': self.other_attempt.pk}, [self.partial])
        self.assertTrue(missing.context_data['missing_submission'])

    def test_results_count_each_current_outcome_once(self):
        extra = [
            ('D', 'AC', 50), ('QU', None, 0), ('G', 'AC', 100), ('P', 'WA', 50),
            ('AB', None, 0), ('IE', 'WA', 0), ('D', 'SC', 0), ('D', None, 0),
        ]
        Submission.objects.bulk_create([
            Submission(problem=self.problem, user=self.solver.profile, language=self.language,
                       status=status, result=result, case_points=points, case_total=100)
            for status, result, points in extra
        ])
        stats = self.client.get(self.history, {'problem': self.problem.code, 'results': ''}).json()
        counts = {entry['code']: entry['count'] for entry in stats['categories']}
        self.assertEqual(stats['total'], 2 + len(extra))
        self.assertEqual(sum(counts.values()), stats['total'])
        self.assertEqual(counts, {'AC': 1, 'PA': 1, 'WA': 1, 'CE': 0, 'TLE': 0, 'ERR': 2, 'PENDING': 3, 'OTHER': 2})
        page = self.client.get(self.history, {'status': 'AC'})
        self.assertEqual(page.context_data['results']['total'], 2)
        self.assertContains(page, 'AC + PA')

    def test_filter_matches_visible_verdict_and_legacy_accept_links(self):
        partial_ac = Submission.objects.create(
            problem=self.problem, user=self.other.profile, language=self.language, status='D', result='AC',
            case_points=2.5, case_total=5,
        )
        judging = Submission.objects.create(
            problem=self.problem, user=self.solver.profile, language=self.language, status='G', result='AC',
            case_points=1, case_total=5,
        )
        for statuses, expected in (
            (['AC_ONLY'], [self.other_attempt]),
            (['PA'], [partial_ac]),
            (['WA'], [self.partial]),
            (['AC'], [partial_ac, self.other_attempt]),
            (['PA', 'AC_ONLY'], [partial_ac, self.other_attempt]),
            (['PA', 'PENDING', 'WA'], [judging, partial_ac, self.partial]),
            (['PENDING', 'OLD'], [judging]),
        ):
            with self.subTest(statuses=statuses):
                params = {'status': statuses, 'problem': self.problem.code}
                response = self.assert_history(self.history, params, expected)
                self.assertEqual(response.context_data['results']['total'], len(expected))
                self.assertEqual(self.client.get(self.history, dict(params, results='')).json()['total'], len(expected))
                form = fromstring(response.content).get_element_by_id('submission-filter-form')
                self.assertCountEqual(form.xpath('.//input[@name="status" and (@checked or @type="hidden")]/@value'),
                                      statuses)

    def test_pending_filter_tracks_current_queue_and_preserves_scope(self):
        params = {'status': 'PENDING', 'organization': self.group.pk}
        self.client.force_login(self.solver)
        for status in Submission.IN_PROGRESS_GRADING_STATUS:
            Submission.objects.filter(pk__in=[self.partial.pk, self.other_attempt.pk]).update(status=status)
            response = self.assert_history(self.history, params, [self.partial])
            self.assertEqual(response.context_data['results']['total'], 1)
            self.assertContains(response, 'value="PENDING" checked')
            self.assertNotContains(response, 'value="AC_ONLY" checked')
            self.assertContains(response, 'data-result=""')
            self.assertIn('status=PENDING', response.context_data['my_submissions_link'])
        Submission.objects.filter(pk=self.partial.pk).update(status='D')
        self.assert_history(self.history, params, [])
        self.assertEqual(self.client.get(self.history, dict(params, results='')).json()['total'], 0)
        self.assert_history(self.history, {'status': 'PENDING'}, [self.other_attempt])

    @patch('judge.template_context.event.last', return_value=1)
    @patch('judge.views.submission.SubmissionsListBase.paginate_by', 1)
    def test_live_actions_only_on_eligible_first_pages(self, last_message):
        self.assertContains(self.client.get(self.history), 'class="submission-live"')
        for path, params in (
            (self.history, {'date': 'invalid'}), (reverse('all_submissions', args=[2]), {}),
            (reverse('ranked_submissions', args=[self.problem.code]), {}),
        ):
            with self.subTest(path=path):
                self.assertNotContains(self.client.get(path, params), 'class="submission-live"')
        last_message.return_value = None
        self.assertNotContains(self.client.get(self.history), 'class="submission-live"')

    @patch('judge.template_context.event.last', return_value=1)
    def test_live_batches_reuse_filters_permissions_and_row_markup(self, last_message):
        private = create_problem('internal', is_public=False)
        hidden = Submission.objects.create(problem=private, user=self.solver.profile, language=self.language)
        ids = ','.join(str(row.pk) for row in (self.partial, self.other_attempt, hidden, self.failure))
        self.client.force_login(self.other)
        for path, query, allowed in (
            (self.history, {}, [self.failure, self.other_attempt, self.partial]),
            (self.history, {'status': ['AC_ONLY', 'PA']}, [self.other_attempt]),
            (self.history, {'organization': self.group.pk, 'problem': 'ranges'}, [self.partial]),
            (self.history, {'language': 'PY3'}, []),
            (self.history, {'status': 'PENDING'}, []),
            (reverse('user_submissions', args=['ranges', 'river']), {'username': 'brook'}, [self.partial]),
        ):
            with self.subTest(path=path, query=query):
                page = self.assert_history(path, query, allowed)
                table = fromstring(page.content).get_element_by_id('submissions-table')
                for updates in (ids, 'page', 'stats'):
                    response = self.client.get(path, dict(query, updates=updates))
                    self.assertIn('no-store', response['Cache-Control'])
                    data = response.json()
                    self.assertEqual(data['scope'], table.get('data-scope'))
                    if updates == 'stats':
                        self.assertEqual(data['results'], page.context_data['results'])
                        continue
                    self.assertEqual(data['ids'], [str(row.pk) for row in allowed])
                    self.assertEqual(data['rows'].count('<tr class="submission-row"'), len(allowed))
                    self.assertNotIn(reverse('submission_source', args=[self.partial.pk]), data['rows'])
                    self.assertNotIn('<script', data['rows'])
                    self.assertEqual('pagination' in data, updates == 'page')
                    if path != self.history:
                        self.assertNotIn('class="sub-main"', data['rows'])

    def test_live_batches_require_first_page_and_bounded_ids(self):
        for value in ('', '0', '-1', '4,', '3.1', '9' * 17, ','.join(map(str, range(1, 52)))):
            self.assertEqual(self.client.get(self.history, {'updates': value}).status_code, 400)
        for path, query in (
            (self.history, {'date': 'invalid'}), (reverse('all_submissions', args=[2]), {}),
            (reverse('ranked_submissions', args=['ranges']), {}),
        ):
            self.assertEqual(self.client.get(path, dict(query, updates='page')).status_code, 400)

    @patch('judge.template_context.event.last', return_value=8)
    @patch('judge.views.submission.SubmissionsListBase.paginate_by', 1)
    def test_fragments_do_not_query_the_event_daemon(self, last_message):
        self.assertContains(self.client.get(self.history), 'class="submission-live"')
        last_message.assert_called_once_with()
        last_message.reset_mock()
        for update in ('page', 'stats', str(self.partial.pk)):
            self.assertEqual(self.client.get(self.history, {'updates': update}).status_code, 200)
        last_message.assert_not_called()

    def test_organization_access_is_rechecked_before_serving_cached_statistics(self):
        self.client.force_login(self.solver)
        self.group.is_unlisted = True
        self.group.save(update_fields=['is_unlisted'])
        params = {'organization': self.group.pk, 'updates': 'stats'}
        self.assertEqual(self.client.get(self.history, params).json()['results']['total'], 2)
        self.solver.profile.organizations.remove(self.group)
        for update in ('stats', 'page', str(self.partial.pk)):
            self.assertEqual(self.client.get(self.history, dict(params, updates=update)).status_code, 404)

    def test_freezing_an_open_icpc_list_restricts_rows_and_breakdown_together(self):
        contest = create_contest('live', is_visible=True, format_name='icpc', show_submission_list=True,
                                 end_time=timezone.now() + timedelta(minutes=30))
        create_contest_problem(contest, self.problem)
        ids = [self.partial.pk, self.other_attempt.pk]
        Submission.objects.filter(pk__in=ids).update(contest_object=contest)
        self.client.force_login(self.solver)
        path = reverse('contest_all_submissions', args=[contest.key])
        opened = self.client.get(path, {'updates': 'stats'}).json()
        self.assertEqual(opened['results']['total'], 2)
        contest.frozen_last_minutes = 60
        contest.save(update_fields=['frozen_last_minutes'])
        frozen = self.client.get(path, {'updates': 'stats'}).json()
        self.assertNotEqual(frozen['scope'], opened['scope'])
        self.assertEqual(frozen['results']['total'], 1)
        for update in ('page', ','.join(map(str, ids))):
            data = self.client.get(path, {'updates': update}).json()
            self.assertEqual(data['scope'], frozen['scope'])
            self.assertEqual(data['ids'], [str(self.partial.pk)])
            self.assertNotIn(self.other.username, data['rows'])

    def test_filtered_history_stops_counting_hidden_runs_after_freeze(self):
        contest = create_contest('follow', is_visible=True, format_name='icpc', show_submission_list=True,
                                 end_time=timezone.now() + timedelta(minutes=30))
        create_contest_problem(contest, self.problem)
        Submission.objects.filter(pk=self.other_attempt.pk).update(contest_object=contest)
        query = {'problem': self.problem.code}
        self.assertEqual(self.client.get(self.history, query).context_data['results']['total'], 2)
        contest.frozen_last_minutes = 60
        contest.save(update_fields=['frozen_last_minutes'])
        page = self.assert_history(self.history, query, [self.partial])
        self.assertEqual(page.context_data['results']['total'], 1)
        self.assertEqual(self.client.get(self.history, dict(query, updates='stats')).json()['results']['total'], 1)

    def test_personal_breakdown_reflects_a_new_verdict_after_refresh(self):
        self.client.force_login(self.solver)
        for path, params in (
            (reverse('all_user_submissions', args=['river']), {}),
            (self.history, {'username': 'river'}),
        ):
            with self.subTest(path=path):
                Submission.objects.filter(pk=self.partial.pk).update(status='G')
                counts = self.client.get(path, params).context_data['results']['categories']
                self.assertEqual(next(row['count'] for row in counts if row['code'] == 'PENDING'), 1)
                Submission.objects.filter(pk=self.partial.pk).update(status='D')
                results = self.client.get(path, dict(params, updates='stats')).json()['results']
                counts = {row['code']: row['count'] for row in results['categories']}
                self.assertEqual(counts['PENDING'], 0)
                self.assertEqual(counts['WA'], 1)

    @patch('judge.views.submission.SubmissionsListBase.paginate_by', 1)
    def test_live_refresh_preserves_pagination_and_detects_account_changes(self):
        query = {'updates': 'page', 'status': ['WA', 'AC_ONLY']}
        guest = self.client.get(self.history, query).json()
        self.assertEqual(guest['ids'], [str(self.other_attempt.pk)])
        self.assertIn('status=WA&amp;status=AC_ONLY', guest['pagination'])
        self.assertNotIn('updates=', guest['pagination'])
        self.client.force_login(self.solver)
        owner = self.client.get(self.history, query).json()
        self.assertNotEqual(guest['scope'], owner['scope'])
        self.client.force_login(self.other)
        self.assertNotEqual(owner['scope'], self.client.get(self.history, query).json()['scope'])

    def test_live_contest_rows_follow_scoreboard_access(self):
        contest = create_contest('warmup', is_visible=True, show_submission_list=False)
        create_contest_problem(contest, self.problem)
        Submission.objects.filter(pk__in=[self.partial.pk, self.other_attempt.pk]).update(contest_object=contest)
        path = reverse('contest_all_submissions', args=[contest.key])
        query = {'updates': ','.join(str(row.pk) for row in (self.partial, self.other_attempt, self.failure))}
        self.client.force_login(self.solver)
        hidden = self.client.get(path, query).json()
        self.assertEqual(hidden['ids'], [str(self.partial.pk)])
        contest.show_submission_list = True
        contest.save(update_fields=['show_submission_list'])
        opened = self.client.get(path, query).json()
        self.assertEqual(opened['ids'], [str(self.other_attempt.pk), str(self.partial.pk)])
        self.assertNotEqual(hidden['scope'], opened['scope'])

    @patch('judge.views.submission.SubmissionsListBase.paginate_by', 1)
    def test_best_statistics_use_the_ranked_attempts_across_pages(self):
        path = reverse('ranked_submissions', args=[self.problem.code])
        Submission.objects.filter(pk=self.partial.pk).update(points=0.5)
        Submission.objects.create(problem=self.problem, user=self.other.profile, language=self.language,
                                  status='D', result='WA', points=0.5, time=0.4, case_points=50, case_total=100)
        with CaptureQueriesContext(connection) as queries:
            response = self.assert_history(path, {}, [self.other_attempt])
        # Page selection and distribution share the ranking, without a third ranking for the page count.
        self.assertEqual(sum('AS highscore' in query['sql'] for query in queries), 2)
        stats = response.context_data['results']
        self.assertEqual(stats['total'], 2)
        self.assertEqual(response.context_data['paginator'].count, stats['total'])
        self.assertEqual(self.client.get(path, {'results': ''}).json(), stats)
        self.assertEqual(self.client.get(path, {'results': '', 'status': 'WA'}).json()['total'], 1)
        self.assertEqual(self.client.get(path, {'results': '', 'language': 'PY3'}).json()['total'], 0)
        self.assert_history(reverse('ranked_submissions', args=[self.problem.code, 2]), {}, [self.partial])

    def test_contest_best_statistics_use_contest_points_and_visibility(self):
        contest = create_contest('weekly', is_visible=True, show_submission_list=True, authors=['river'])
        task = create_contest_problem(contest, self.problem)
        participation = create_contest_participation(contest, self.solver.profile)
        self.client.force_login(self.solver)
        attempts = []
        for score, time in [(20, 0.01), (50, 0.1)]:
            attempt = Submission.objects.create(
                problem=self.problem, user=self.solver.profile, language=self.language, contest_object=contest,
                status='D', result='WA', time=time, points=100 - score, case_points=score, case_total=100,
            )
            ContestSubmission.objects.create(
                submission=attempt, problem=task, participation=participation, points=score,
            )
            attempts.append(attempt)
        path = reverse('contest_ranked_submissions', args=[contest.key, self.problem.code])
        page = self.assert_history(path, {'status': 'WA', 'language': self.language.key}, [attempts[1]])
        self.assertEqual(page.context_data['results']['total'], 1)
        self.assertEqual(self.client.get(path, {'results': ''}).json()['total'], 1)
        self.assertEqual(self.client.get(path, {'results': '', 'status': 'AC'}).json()['total'], 0)

    def test_contest_start_filter_survives_paging_live_updates_tabs_and_ranked_selection(self):
        self.solver.profile.timezone = 'Asia/Ho_Chi_Minh'
        self.solver.profile.save(update_fields=['timezone'])
        start = datetime(2025, 10, 10, 17, tzinfo=timezone.utc)
        contest = create_contest('round', start_time=start, is_visible=True, show_submission_list=True)
        task = create_contest_problem(contest, self.problem)
        player = create_contest_participation(contest, self.solver.profile)
        self.client.force_login(self.solver)
        ids = []
        for delta, score in [(-1, 100), (0, 75), (1, 50)]:
            run = Submission.objects.create(
                problem=self.problem, user=self.solver.profile, language=self.language, contest_object=contest,
                status='D', result='WA', case_points=score, case_total=100, points=score, time=0.1,
            )
            Submission.objects.filter(pk=run.pk).update(date=start + timedelta(seconds=delta))
            ContestSubmission.objects.create(submission=run, problem=task, participation=player, points=score)
            ids.append(str(run.pk))
        path = reverse('contest_all_submissions', args=[contest.key])
        stats = self.client.get(reverse('contest_stats', args=[contest.key])).context_data
        self.assertEqual(stats['summary']['total'], 2)
        self.assertEqual(stats['problem_stats'][0]['total'], 2)
        self.assertEqual(self.client.get(path, {'results': ''}).json()['total'], 3)
        params = {'since': 'start', 'status': 'WA', 'problem': self.problem.code}
        page = self.client.get(path, params)
        self.assertContains(page, 'name="since" value="start" checked')
        self.assertContains(page, reverse('contest_stats', args=[contest.key]))
        remove = fromstring(page.content).xpath('//a[@data-remove-filter]/@href')
        self.assertIn('.?problem=ranges&status=WA', remove)
        self.assertIn('.?problem=ranges&since=start', remove)
        self.assertEqual(page.context_data['results']['total'], 2)
        self.assertEqual(self.client.get(page.context_data['my_submissions_link']).context_data['results']['total'], 2)
        self.assertEqual(self.client.get(path, dict(params, date='2025-10-10', results='')).json()['total'], 0)
        self.assertEqual(self.client.get(path, dict(params, date='2025-10-11', results='')).json()['total'], 2)
        with patch('judge.views.submission.SubmissionsListBase.paginate_by', 1):
            second = self.client.get(reverse('contest_all_submissions', args=[contest.key, 2]), params)
            self.assertEqual(str(second.context_data['submissions'][0].pk), ids[1])
            self.assertIn('since=start', second.context_data['first_page_href'])
            self.assertIn('since=start', self.client.get(path, dict(params, updates='page')).json()['pagination'])
        batch = self.client.get(path, dict(params, updates=','.join(ids))).json()
        self.assertEqual(batch['ids'], [ids[2], ids[1]])
        live_links = fromstring('<table>' + batch['rows'] + '</table>').xpath('//a[@data-status-link]/@href')
        self.assertEqual(live_links, fromstring(page.content).xpath('//a[@data-status-link]/@href'))
        self.assertEqual(len(live_links), 2)
        back = urlparse(self.client.get(live_links[0]).context_data['submission_return'])
        self.assertEqual(back.path, path)
        self.assertEqual(parse_qs(back.query), {'since': ['start'], 'problem': ['ranges'],
                                                'status': ['WA'], 'at': [ids[2]]})
        history = self.client.get(path, {'updates': 'page', 'status': 'WA', 'problem': self.problem.code}).json()
        self.assertEqual(history['ids'], list(reversed(ids)))
        self.assertNotEqual(batch['scope'], history['scope'])
        best = reverse('contest_ranked_submissions', args=[contest.key, self.problem.code])
        for filters, winner in [({}, ids[0]), (params, ids[1])]:
            response = self.client.get(best, filters)
            self.assertEqual(str(response.context_data['submissions'][0].pk), winner)
        Submission.objects.filter(pk=ids[2]).update(status='G')
        self.assertEqual(self.client.get(path, dict(params, updates='stats')).json()['results']['total'], 1)
        contest.show_submission_list = False
        contest.save(update_fields=['show_submission_list'])
        self.client.logout()
        self.assertEqual(self.client.get(path, dict(params, updates='stats')).json()['results']['total'], 0)
        self.assertNotContains(self.client.get(path, params), reverse('contest_stats', args=[contest.key]))

    def test_ambiguous_and_non_contest_start_filters_cannot_expand_the_search(self):
        contest = create_contest('round', is_visible=True, show_submission_list=True)
        path = reverse('contest_all_submissions', args=[contest.key])
        for url, since in [(self.history, 'start'), (path, ['start', 'start']), (path, 'yesterday')]:
            self.assertEqual(self.client.get(url, {'since': since}).status_code, 400)
        page = self.client.get(path, {'since': 'start', 'date': 'incorrect'})
        self.assertContains(page, 'type="hidden" name="since" value="start"')
        self.assertContains(page, 'id="day-error"')

    def test_lookup_combines_with_facets_and_scopes_statistics(self):
        filters = {'username': ' River ', 'problem': ' RANGES ', 'status': ['WA', 'TLE'],
                   'language': ['CPP17', 'PY3'], 'organization': str(self.group.pk)}
        response = self.assert_history(self.history, filters, [self.partial])
        self.assertFalse(response.context_data['site_wide_results'])
        self.assertContains(response, 'name="username" value="River"')
        self.assertContains(response, 'name="problem" value="ranges"')
        self.assertEqual(response.context_data['results']['total'], 1)
        for params, total in (({}, 3), ({'username': 'river'}, 2), ({'username': 'brook'}, 1),
                              ({'problem': 'ranges'}, 2), ({'problem': 'maze'}, 1),
                              ({'problem': 'maze', 'username': 'brook'}, 0), (filters, 1)):
            stats = self.client.get(self.history, {**params, 'results': ''}).json()
            self.assertEqual(stats['total'], total, params)
        empty = self.assert_history(self.history, {'username': 'no-match'}, [])
        self.assertContains(empty, 'name="username" value="no-match"')
        self.assertContains(empty, 'class="empty-state">')
        self.assertContains(empty, 'Clear filters', count=1)
        self.assertContains(empty, 'id="submissions-table" role="table"')

    def test_history_facets_can_be_opened_and_submitted_without_scripting(self):
        page = self.client.get(self.history, {'status': 'WA'})
        form, = fromstring(page.content).xpath('//form[@class="submission-filters"]')
        filters, = form.xpath('.//details[@class="submission-advanced"]')
        self.assertTrue(filters.xpath('./summary'))
        self.assertTrue(filters.xpath('.//input[@name="status" and @value="WA" and @checked]'))
        for name in ('status', 'language'):
            # Nested scroll regions otherwise receive two extra Tab stops in Firefox.
            choices, = filters.xpath('.//*[@role="group" and .//input[@name=$name]]', name=name)
            self.assertEqual(choices.get('tabindex'), '-1')
            self.assertEqual(choices.getparent().get('tabindex'), '-1')
            self.assertTrue(choices.getparent().xpath('./button[@type="submit"]'))
        self.assertFalse(filters.xpath('.//*[@id="submission-facets" and @hidden]'))
        self.assertTrue(form.xpath('.//button[@type="submit"]'))

    def test_tabs_preserve_effective_filters_and_restart_at_page_one(self):
        self.client.force_login(self.solver)
        filters = {'status': ['AC', 'WA'], 'language': ['CPP17', 'PY3'], 'organization': str(self.group.pk)}
        query = {**filters, 'username': 'brook', 'problem': ' Ranges ', 'rejudge': 'no', 'extra': 'ignore'}
        response = self.assert_history(self.history, query, [])
        mine = response.context_data['my_submissions_link']
        self.assertEqual(urlparse(mine).path, reverse('all_user_submissions', args=['river']))
        params = {**filters, 'problem': 'ranges'}
        expected = {key: value if isinstance(value, list) else [value] for key, value in params.items()}
        self.assertEqual(parse_qs(urlparse(mine).query), expected)
        own = self.client.get(mine)
        self.assertEqual(list(own.context_data['submissions']), [self.partial])
        all_link = urlparse(own.context_data['all_submissions_link'])
        self.assertEqual(all_link.path, self.history)
        self.assertEqual(parse_qs(all_link.query), expected)
        task = reverse('chronological_submissions', args=['ranges'])
        page = self.client.get(task, query)
        best = urlparse(page.context_data['best_submissions_link'])
        self.assertEqual(best.path, reverse('ranked_submissions', args=['ranges']))
        expected.pop('problem')
        self.assertEqual(parse_qs(best.query), {**expected, 'username': ['brook']})
        self.assertEqual(parse_qs(urlparse(page.context_data['my_submissions_link']).query), expected)

    def test_active_choices_remove_one_filter_without_resetting_the_search(self):
        filters = {'username': 'river', 'problem': 'ranges', 'status': ['WA', 'AC'],
                   'language': ['CPP17', 'PY3'], 'organization': str(self.group.pk), 'extra': 'ignore'}
        result = self.assert_history(self.history, filters, [self.partial])
        group, = fromstring(result.content).xpath('//*[@class="applied-filters"]')
        links = group.xpath('./a/@href')
        self.assertEqual(links[-1], '.')
        self.assertIn('AC + PA', group.text_content())
        self.assertEqual(len(links), 6)
        actual = [parse_qs(urlparse(link).query) for link in links[:-1]]
        for key, value in [('status', 'AC'), ('status', 'WA'), ('language', 'CPP17'), ('language', 'PY3'),
                           ('organization', str(self.group.pk))]:
            expected = {'username': ['river'], 'problem': ['ranges'], 'status': ['AC', 'WA'],
                        'language': ['CPP17', 'PY3'], 'organization': [str(self.group.pk)]}
            expected[key].remove(value)
            if not expected[key]:
                del expected[key]
            self.assertIn(expected, actual)

    def test_stale_links_explain_unlisted_filters_without_broadening_scope(self):
        filters = {'status': ['G', 'OLD', 'WA'], 'language': ['CPP17', 'legacy', 'retired']}
        page = self.assert_history(self.history, filters, [self.partial])
        doc = fromstring(page.content)
        self.assertTrue(doc.xpath('//input[@name="status" and @value="G" and @type="hidden"]'))
        self.assertFalse(doc.xpath('//div[contains(@class, "submission-choices") and @aria-label="Status"]'
                                   '//input[@name="status" and @value="G"]'))
        self.assertCountEqual(doc.xpath('//form[@class="submission-filters"]//input[@type="hidden"]/@value'),
                              ['G', 'OLD', 'legacy', 'retired'])
        links = doc.xpath('//a[@data-remove-filter]')
        self.assertEqual(len(links), 5)
        pending_link, = [link for link in links if 'Status Pending' in link.text_content()]
        self.assertEqual(parse_qs(urlparse(pending_link.get('href')).query),
                         {'status': ['OLD', 'WA'], 'language': ['CPP17', 'legacy', 'retired']})
        for label, field, kept in [('Unknown status', 'status', ['G', 'WA']),
                                   ('Unknown language', 'language', ['CPP17'])]:
            link, = [link for link in links if label in link.text_content()]
            params = parse_qs(urlparse(link.get('href')).query)
            self.assertEqual(params, {**filters, field: kept})
        for field in ('language', 'status'):
            page = self.assert_history(self.history, {field: '<retired>'}, [])
            self.assertNotContains(page, '<retired>')
            self.assertContains(page, 'data-remove-filter', count=1)

    def test_empty_and_legacy_choices_stay_distinct_from_broader_searches(self):
        self.client.force_login(self.solver)
        path = reverse('chronological_submissions', args=[self.problem.code])
        self.assertEqual(self.client.get(path, {'results': ''}).json()['total'], 2)
        params = {'status': '', 'language': ''}
        page = self.assert_history(path, params, [])
        self.assertEqual(page.context_data['results']['total'], 0)
        for tab in ('all_submissions_link', 'best_submissions_link', 'my_submissions_link'):
            query = urlparse(page.context_data[tab]).query
            self.assertEqual(parse_qs(query, keep_blank_values=True), {'status': [''], 'language': ['']})
        links = fromstring(page.content).xpath('//a[@data-remove-filter]/@href')
        self.assertCountEqual(links, ['.?status=', '.?language='])
        for field, pair in [('language', ['CPP17', 'PY3']), ('status', ['AC', 'WA'])]:
            valid = self.client.get(path, {field: pair, 'results': ''}).json()
            stale = self.client.get(path, {field: ','.join(pair), 'results': ''}).json()
            self.assertEqual((valid['total'], stale['total']), (2, 0))

    def test_contest_task_history_carries_the_problem_when_all_uses_the_contest_route(self):
        contest = create_contest('weekly', is_visible=True, show_submission_list=True, authors=['river'])
        create_contest_problem(contest, self.problem)
        create_contest_participation(contest, self.solver.profile)
        self.client.force_login(self.solver)
        own = reverse('contest_user_submissions', args=[contest.key, 'river', self.problem.code])
        page = self.client.get(own, {'language': 'CPP17', 'status': 'WA', 'problem': 'maze'})
        self.assertEqual(page.status_code, 200)
        all_link = urlparse(page.context_data['all_submissions_link'])
        self.assertEqual(all_link.path, reverse('contest_all_submissions', args=[contest.key]))
        self.assertEqual(parse_qs(all_link.query), {'status': ['WA'], 'language': ['CPP17'], 'problem': ['ranges']})
        best = urlparse(page.context_data['best_submissions_link'])
        self.assertEqual(best.path, reverse('contest_ranked_submissions', args=[contest.key, self.problem.code]))
        self.assertEqual(parse_qs(best.query), {'status': ['WA'], 'language': ['CPP17']})

    def test_user_submission_headings_preserve_team_rank_and_escape_alias(self):
        profile = self.solver.profile
        profile.display_rank = 'daor'
        profile.username_display_override = 'Team <alias>'
        profile.save(update_fields=['display_rank', 'username_display_override'])
        for path in (reverse('all_user_submissions', args=['river']),
                     reverse('user_submissions', args=['ranges', 'river'])):
            with self.subTest(path=path):
                page = fromstring(self.client.get(path).content.decode())
                link, = page.xpath('//h1/span[contains(@class, "daor")]/a[@class="user-link"]')
                self.assertEqual(link.get('href'), reverse('user_page', args=['river']))
                self.assertEqual(link.text, 'Team <alias>')
                self.assertFalse(page.xpath('//h1//alias'))

    def test_fixed_user_problem_and_organization_are_preserved(self):
        self.client.force_login(self.solver)
        user = reverse('all_user_submissions', args=['river'])
        response = self.assert_history(user, {'username': 'brook', 'problem': 'ranges'}, [self.partial])
        self.assertNotContains(response, 'name="username"')
        task = reverse('chronological_submissions', args=['ranges'])
        response = self.assert_history(task, {'problem': 'maze', 'username': 'brook'}, [self.other_attempt])
        self.assertNotContains(response, 'name="problem"')
        self.assertNotContains(response, 'class="sub-main"')
        own = reverse('user_submissions', args=['ranges', 'river'])
        response = self.assert_history(own, {'username': 'brook', 'problem': 'maze'}, [self.partial])
        self.assertNotContains(response, 'class="submission-lookup"')
        team = reverse('submission_list_organization', args=[self.group.slug])
        response = self.assert_history(team, {'username': 'brook', 'organization': '9999'}, [self.other_attempt])
        self.assertNotContains(response, 'name="organization"')
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(team).status_code, 403)
        self.assertEqual(self.client.get(team, {'results': ''}).status_code, 403)

    def test_private_and_contest_attempts_stay_scoped_in_rows_and_counts(self):
        private = create_problem('unpublished', is_public=False)
        hidden = Submission.objects.create(problem=private, user=self.solver.profile, language=self.language)
        contest = create_contest('winter', is_visible=True, show_submission_list=False)
        create_contest_problem(contest, self.problem)
        entry = Submission.objects.create(
            problem=self.problem, user=self.solver.profile, language=self.language, contest_object=contest,
            status='D', result='WA', case_points=20, case_total=100,
        )
        route = reverse('contest_all_submissions', args=[contest.key])
        self.client.force_login(self.solver)
        self.assert_history(route, {'username': 'river'}, [entry])
        self.assertEqual(self.client.get(route, {'results': '', 'username': 'river'}).json()['total'], 1)
        self.client.force_login(self.other)
        self.assert_history(route, {'username': 'river'}, [])
        self.assertEqual(self.client.get(route, {'results': '', 'username': 'river'}).json()['total'], 0)
        self.assert_history(self.history, {'username': 'river', 'problem': 'ranges'}, [self.partial])
        self.assert_history(self.history, {'problem': 'unpublished'}, [])
        for row in (entry, hidden):
            self.assertEqual(self.client.get(self.fragment, {'id': row.pk}).status_code, 404)

    def test_partial_wa_keeps_the_verdict_and_metrics_in_both_render_paths(self):
        self.client.force_login(self.solver)
        page = self.assert_history(self.history, {'username': 'river', 'problem': 'ranges'}, [self.partial])
        self.assertNotContains(page, 'id="result-colors"')
        self.assertNotContains(page, 'Color by score')
        fragment = self.client.get(self.fragment, {'id': self.partial.pk, 'show_problem': 0})
        self.assertNotContains(fragment, 'class="sub-main"')
        for response in (page, fragment):
            self.assertContains(response, '<tr class="submission-row"')
            self.assertContains(response, 'data-result="WA"')
            self.assertContains(response, 'class="status">WA</span>')
            self.assertNotContains(response, '--score:')
            self.assertContains(response, '50 / 100')
            self.assertContains(response, '132<span class="metric-unit"> ms</span>')
            self.assertContains(response, 'title="6172 KiB">6<span class="metric-unit"> MB</span>')
            self.assertContains(response, '<small>Pretest</small>')
            self.assertContains(response, reverse('submission_source', args=[self.partial.pk]))
            self.assertNotContains(response, 'class="sub-management"')
        self.client.force_login(self.other)
        self.problem.testcase_result_visibility_mode = ProblemTestcaseResultAccess.ONLY_SUBMISSION_RESULT
        self.problem.save(update_fields=['testcase_result_visibility_mode'])
        response = self.client.get(self.fragment, {'id': self.partial.pk})
        self.assertNotContains(response, 'class="metric-unit"')
        self.assertNotContains(response, '6172 KiB')
        self.assertNotContains(response, 'data-status-link')
        self.assertNotContains(response, reverse('submission_source', args=[self.partial.pk]))
        self.client.logout()
        response = self.client.get(self.fragment, {'id': self.partial.pk})
        self.assertNotContains(response, 'class="sub-tools"')

    def test_score_bounds_and_unscored_rows(self):
        for points, total, percentage in ((0, 0, 0), (-1, 100, 0), (0, 7, 0), (3.5, 7, 50), (1, 3, 33.33),
                                          (7, 7, 100), (11, 7, 100)):
            self.assertEqual(Submission(case_points=points, case_total=total).score_percentage, percentage)
        for status, result in [('QU', None), ('G', None), ('AB', 'AB'), ('CE', 'CE'), ('IE', 'IE')]:
            Submission.objects.filter(pk=self.partial.pk).update(status=status, result=result)
            response = self.client.get(self.fragment, {'id': self.partial.pk})
            self.assertContains(response, 'data-status="%s"' % status)
            self.assertNotContains(response, '--score:')
            self.assertNotContains(response, 'class="metric-unit"')
        response = self.client.get(self.fragment, {'id': self.other_attempt.pk})
        self.assertContains(response, '0<span class="metric-unit"> ms</span>')
        self.assertContains(response, '0<span class="metric-unit"> MB</span>')

    def test_verdict_notice_is_scoped_and_uses_the_graded_status_link(self):
        self.assertNotContains(self.client.get(self.history), 'id="verdict-notice"')
        self.client.force_login(self.solver)
        page = self.client.get(self.history)
        self.assertContains(page, 'id="verdict-notice" data-url="%s" data-user="%d"' % (self.fragment, self.solver.pk))
        self.assertContains(page, 'data-next="Next result"')
        status_url = reverse('submission_status', args=[self.partial.pk])
        for verdict, label in [('WA', 'Wrong Answer'), ('AC', 'Partial score')]:
            Submission.objects.filter(pk=self.partial.pk).update(result=verdict)
            row = self.client.get(self.fragment, {'id': self.partial.pk, 'show_problem': 0})
            self.assertContains(row, 'data-status-link href="%s"' % status_url)
            self.assertContains(row, 'data-id="%d" data-graded="1"' % self.partial.pk)
            self.assertContains(row, 'data-verdict="%s"' % label)
            self.assertContains(row, 'class="score">50 / 100</span>')

    def test_rejudging_does_not_match_a_stale_verdict_in_filters_or_live_rows(self):
        Submission.objects.filter(pk=self.partial.pk).update(status='G')
        self.assert_history(self.history, {'status': 'WA'}, [])
        page = self.assert_history(self.history, {'status': 'G'}, [self.partial])
        for response in (page, self.client.get(self.fragment, {'id': self.partial.pk})):
            self.assertContains(response, 'data-language="CPP17"')
            self.assertContains(response, 'data-status="G" data-result=""')
            self.assertNotContains(response, '50 / 100')
            self.assertContains(response, 'data-verdict="Pending"')

    def test_terminal_status_replaces_previous_result_in_feed_report_and_diff(self):
        self.client.force_login(self.solver)
        for status, label in [('AB', 'Aborted'), ('IE', 'Internal Error'), ('CE', 'Compile Error')]:
            Submission.objects.filter(pk=self.partial.pk).update(status=status, result='AC')
            response = self.client.get(self.fragment, {'id': self.partial.pk}, HTTP_ACCEPT_LANGUAGE='en')
            self.assertContains(response, 'data-verdict="%s"' % label)
            report = self.client.get(reverse('submission_status', args=[self.partial.pk]), HTTP_ACCEPT_LANGUAGE='en')
            title = fromstring(report.content).get_element_by_id('verdict-title')
            self.assertEqual(title.text_content().strip(), label)
            diff = self.client.get(reverse('diff_submissions'), {'first_id': self.partial.pk,
                                                                 'second_id': self.partial.pk},
                                   HTTP_ACCEPT_LANGUAGE='en')
            self.assertContains(diff, 'title="%s">%s</span>' % (label, status))

    def test_missing_verdict_is_neither_pending_nor_a_scored_result(self):
        self.client.force_login(self.solver)
        status_url = reverse('submission_status', args=[self.partial.pk])
        for status, result in [('D', None), ('D', ''), ('D', 'PA'), ('D', 'G'), ('WA', 'AC')]:
            with self.subTest(status=status, result=result):
                Submission.objects.filter(pk=self.partial.pk).update(status=status, result=result)
                response = self.client.get(self.fragment, {'id': self.partial.pk}, HTTP_ACCEPT_LANGUAGE='en')
                self.assertContains(response, 'data-graded="1"')
                self.assertContains(response, 'data-outcome="D"')
                self.assertContains(response, 'data-verdict="Unclassified result"')
                self.assertNotContains(response, '--score:')
                report = self.client.get(status_url, HTTP_ACCEPT_LANGUAGE='en')
                title = fromstring(report.content).get_element_by_id('verdict-title')
                self.assertEqual(title.text_content().strip(), 'Unclassified result')
                diff = self.client.get(reverse('diff_submissions'), {'first_id': self.partial.pk,
                                                                     'second_id': self.partial.pk},
                                       HTTP_ACCEPT_LANGUAGE='en')
                self.assertContains(diff, 'title="Unclassified result">Other</span>')

    def test_measurements_use_localised_units_in_cells_only(self):
        Submission.objects.filter(pk=self.partial.pk).update(memory=4, time=0.000125)
        page = self.client.get(self.history, {'username': 'river'}, HTTP_ACCEPT_LANGUAGE='vi')
        self.assertContains(page, '>Thời gian</th>')
        self.assertContains(page, '>Bộ nhớ</th>')
        self.assertNotContains(page, '(ms)')
        self.assertNotContains(page, '(KiB)')
        self.assertContains(page, '&lt; 1<span class="metric-unit"> ms</span>')
        self.assertContains(page, 'title="4 KiB">&lt; 0,1<span class="metric-unit"> MB</span>')
        for result, seconds, memory in [('AC', None, None), ('TLE', 12, None)]:
            Submission.objects.filter(pk=self.partial.pk).update(result=result, time=seconds, memory=memory)
            response = self.client.get(self.fragment, {'id': self.partial.pk})
            self.assertNotContains(response, 'class="metric-unit"')
            self.assertNotContains(response, ' KiB')

    def test_results_round_halves_up_without_trimming_integer_zeroes(self):
        Submission.objects.filter(pk=self.partial.pk).update(case_points=1.125)
        for seconds, milliseconds, kib, expected in [
            (0.0995, '100', 43520, '42.5'), (0.37331, '373', 43397, '42.4'),
            (1, '1000', 1280, '1.3'), (0.00099, '&lt; 1', 1, '&lt; 0.1'),
        ]:
            Submission.objects.filter(pk=self.partial.pk).update(time=seconds, memory=kib)
            for lang in ('en', 'vi'):
                with self.subTest(lang=lang, seconds=seconds, kib=kib):
                    response = self.client.get(self.fragment, {'id': self.partial.pk}, HTTP_ACCEPT_LANGUAGE=lang)
                    mb = expected.replace('.', ',') if lang == 'vi' else expected
                    self.assertContains(response, '>%s<span class="metric-unit"> ms' % milliseconds)
                    self.assertContains(response, 'title="%d KiB">%s<span class="metric-unit"> MB' % (kib, mb))
                    self.assertContains(response, '1,125 / 100' if lang == 'vi' else '1.125 / 100')

    def test_row_colour_uses_actual_verdict_and_score_and_preserves_rating(self):
        profile = self.solver.profile
        profile.rating = 1832
        profile.save(update_fields=['rating'])
        for status, result, points, total, label, outcome in (
            ('D', 'AC', 100, 100, 'AC', 'AC'), ('D', 'AC', 50, 100, 'PA', '_AC'),
            ('D', 'WA', 100, 100, 'WA', 'WA'), ('D', 'WA', 50, 100, 'WA', 'WA'),
            ('D', 'RTE', 50, 100, 'RTE', 'RTE'), ('D', 'AC', 0, 0, None, 'AC'),
            ('G', 'AC', 100, 100, None, 'G'), ('D', None, 0, 0, None, 'D'),
        ):
            with self.subTest(status=status, result=result, points=points, total=total):
                Submission.objects.filter(pk=self.partial.pk).update(
                    status=status, result=result, case_points=points, case_total=total, is_pretested=False,
                )
                for response in (self.client.get(self.fragment, {'id': self.partial.pk}),
                                 self.client.get(self.history, {'username': 'river', 'problem': 'ranges'})):
                    self.assertContains(response, 'data-code="ranges"')
                    self.assertContains(response, 'class="rating rate-expert user"')
                    self.assertContains(response, 'data-outcome="%s"' % outcome)
                    self.assertContains(response, 'class="sub-result %s"' % outcome)
                    if label:
                        self.assertContains(response, 'class="status">%s</span>' % label)
                        self.assertContains(response, '%d / %d' % (points, total))
                    else:
                        self.assertNotContains(response, '--score:')

    def test_editor_actions_match_staff_scope_and_locks(self):
        staff = create_user('author', is_staff=True, user_permissions=['edit_own_problem', 'rejudge_submission'])
        self.problem.authors.add(staff.profile)
        self.client.force_login(staff)
        admin_url = reverse('admin:judge_submission_change', args=[self.partial.pk])
        rejudge = reverse('submission_rejudge')
        for response in (self.client.get(self.history, {'problem': 'ranges'}),
                         self.client.get(self.fragment, {'id': self.partial.pk})):
            self.assertContains(response, admin_url)
            self.assertContains(response, reverse('problem_submission_diff', args=['ranges']))
            self.assertContains(response, 'action="%s"' % rejudge)
            self.assertContains(response, 'data-confirm=')
        self.assertEqual(self.client.get(admin_url).status_code, 200)
        self.assertNotContains(self.client.get(self.fragment, {'id': self.failure.pk}), 'class="sub-management"')
        Submission.objects.filter(pk=self.partial.pk).update(locked_after=timezone.now())
        locked = self.client.get(self.fragment, {'id': self.partial.pk})
        self.assertNotContains(locked, 'action="%s"' % rejudge)
        self.assertContains(locked, 'disabled aria-label="Locked"')

    @patch('judge.views.submission.SubmissionsListBase.paginate_by', 1)
    def test_pagination_preserves_filter_and_reset_targets_page_one(self):
        params = {'username': 'river', 'language': ['CPP17', 'PY3']}
        first = self.assert_history(self.history, params, [self.failure])
        self.assertTrue(first.context_data['dynamic_update'])
        self.assertContains(first, 'href="2?username=river&amp;language=CPP17&amp;language=PY3"')
        second = self.assert_history(reverse('all_submissions', args=[2]), params, [self.partial])
        self.assertFalse(second.context_data['dynamic_update'])
        self.assertContains(second, 'action="." method="get"')
        self.assertContains(second, 'href=".?username=river&amp;language=CPP17&amp;language=PY3"')

    def test_public_rows_do_not_issue_per_attempt_queries(self):
        self.client.force_login(self.other)
        params = {'username': 'river', 'problem': 'ranges'}
        self.client.get(self.history, params)
        with CaptureQueriesContext(connection) as baseline:
            self.client.get(self.history, params)
        Submission.objects.bulk_create([
            Submission(user=self.solver.profile, language=self.language, problem=self.problem) for _ in range(15)
        ])
        with self.assertNumQueries(len(baseline)):
            response = self.client.get(self.history, params)
        self.assertEqual(len(response.context_data['submissions']), 16)
