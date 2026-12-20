import json
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from lxml.html import fromstring

from judge.models import ProblemData, ProblemTestCase
from judge.models.tests.util import create_problem, create_user
from judge.views.problem_data import ProblemDataForm


class ProblemDataEditorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.setter = create_user('setter', user_permissions=['edit_own_problem'])
        cls.problem = create_problem('pairs', is_public=True, authors=['setter'])
        cls.url = reverse('problem_data', args=[cls.problem.code])

    def setUp(self):
        self.client.force_login(self.setter)

    @patch('judge.views.problem_data.problem_data_storage.open')
    def test_generated_yaml_shares_the_line_reader_and_keeps_author_permissions(self, open_data):
        url = reverse('problem_data_init', args=[self.problem.code])
        source = '\nchecker: standard\n# <first> & last\n\n'
        open_data.return_value = BytesIO(source.encode())
        page = self.client.get(url)
        doc = fromstring(page.content.decode())
        reader = doc.get_element_by_id('source-text')
        self.assertEqual(reader.text_content(), source)
        self.assertEqual(len(reader.xpath('.//a')), 4)
        self.assertEqual(len(reader.xpath('.//a[not(@tabindex="-1")]')), 1)
        self.assertContains(page, 'source-reader.js')
        self.assertNotContains(page, 'data-resubmit')
        self.client.force_login(create_user('visitor'))
        self.assertNotContains(self.client.get(url), 'checker: standard', status_code=404)
        open_data.assert_called_once()

    def test_native_form_and_add_row_without_javascript(self):
        page = self.client.get(self.url)
        self.assertContains(page, 'id="case-template"')
        self.assertNotContains(page, 'jquery-ui')
        self.assertNotContains(page, 'select2.js')
        self.assertNotContains(page, 'alert(')
        document = fromstring(self.client.get(self.url, {'add-case': '1'}).content)
        self.assertEqual(document.xpath('//input[@name="cases-TOTAL_FORMS"]/@value'), ['1'])
        self.assertEqual(document.xpath('//input[@name="cases-0-input_file"]/@list'), ['case-files'])
        self.assertEqual(document.xpath('//button[@id="add-case-row"]/@type'), ['button'])
        self.client.force_login(create_user('reader'))
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_grader_fields_and_zero_precision_roundtrip_without_scripts(self):
        form = ProblemDataForm(data={
            'grader': 'standard', 'io_method': 'file', 'io_input_file': 'a.in', 'io_output_file': 'a.out',
            'checker': 'floatsabs', 'precision': '0',
        })
        self.assertTrue(form.is_valid(), form.errors)
        saved = form.save(commit=False)
        self.assertEqual(json.loads(saved.checker_args), {'precision': 0})
        self.assertEqual(json.loads(saved.grader_args),
                         {'io_method': 'file', 'io_input_file': 'a.in', 'io_output_file': 'a.out'})
        reopened = ProblemDataForm(instance=saved)
        self.assertEqual(reopened['precision'].value(), 0)
        self.assertEqual(reopened['io_input_file'].value(), 'a.in')
        self.assertEqual(reopened['io_output_file'].value(), 'a.out')
        standard = ProblemDataForm(instance=saved, data={
            'grader': 'standard', 'io_method': 'standard', 'grader_args': saved.grader_args, 'checker': 'standard',
        })
        self.assertTrue(standard.is_valid(), standard.errors)
        self.assertEqual(standard.cleaned_data['grader_args'], '')
        self.assertEqual(standard.cleaned_data['checker_args'], '')

    def test_custom_checker_uses_its_filename_and_format(self):
        for extension, language in [('cpp', 'CPP17'), ('pas', 'PAS'), ('java', 'JAVA8')]:
            name = 'verify.' + extension
            form = ProblemDataForm(
                data={'grader': 'standard', 'checker': 'bridged', 'checker_type': 'testlib', 'percentage': 'on'},
                files={'custom_checker': SimpleUploadedFile(name, b'// test fixture')},
            )
            self.assertTrue(form.is_valid(), form.errors)
            saved = form.save(commit=False)
            self.assertEqual(json.loads(saved.checker_args), {
                'files': name, 'lang': language, 'type': 'testlib', 'treat_checker_points_as_percentage': True,
            })
            reopened = ProblemDataForm(instance=saved)
            self.assertEqual(reopened['checker_type'].value(), 'testlib')
            self.assertTrue(reopened['percentage'].value())

    def test_custom_grader_requires_only_the_files_it_uses(self):
        interactive = ProblemDataForm(data={'grader': 'interactive', 'checker': 'standard'})
        self.assertEqual(set(interactive.errors), {'custom_grader'})
        signature = ProblemDataForm(data={'grader': 'signature', 'checker': 'standard'})
        self.assertEqual(set(signature.errors), {'custom_grader', 'custom_header'})

    @patch('judge.views.problem_data.ProblemDataCompiler.generate')
    def test_compacted_replacement_preserves_initial_ids_and_active_metadata(self, compile_data):
        ProblemData.objects.create(problem=self.problem, generator='pairs/gen')
        removed = self.problem.cases.create(order=1, points=3, is_pretest=False)
        kept = self.problem.cases.create(order=2, points=5, is_pretest=True, generator_args='--size 4',
                                         checker='floatsabs', checker_args='{"precision": 4}')
        # The client drops discarded new rows, retaining display order and the initial indices.
        data = {
            'problem-data-grader': 'standard', 'problem-data-checker': 'standard',
            'cases-TOTAL_FORMS': '4', 'cases-INITIAL_FORMS': '2',
            'cases-0-id': removed.pk, 'cases-0-DELETE': 'on', 'cases-0-order': '2',
            'cases-1-id': kept.pk, 'cases-1-order': '5', 'cases-1-type': 'C', 'cases-1-points': '7',
            'cases-1-generator_args': '--size 4', 'cases-1-is_pretest': 'on', 'cases-1-checker': kept.checker,
            'cases-1-checker_args': kept.checker_args,
            'cases-2-order': '4', 'cases-2-type': 'C', 'cases-2-points': '2', 'cases-2-generator_args': '--size 2',
            'cases-3-order': '1', 'cases-3-type': 'C', 'cases-3-points': '1',
        }
        self.assertRedirects(self.client.post(self.url, data), self.url)
        first, second, last = self.problem.cases.order_by('order')
        self.assertFalse(self.problem.cases.filter(pk=removed.pk).exists())
        self.assertEqual((first.points, first.checker, first.generator_args), (1, '', ''))
        self.assertEqual((second.points, second.generator_args), (2, '--size 2'))
        self.assertEqual((last.pk, last.points, last.generator_args, last.is_pretest), (kept.pk, 7, '--size 4', True))
        self.assertEqual((last.checker, last.checker_args), (kept.checker, kept.checker_args))
        compile_data.assert_called_once()

    @patch('judge.views.problem_data.ProblemDataCompiler.generate')
    def test_add_another_row_without_scripts_retains_order_and_does_not_save(self, compile_data):
        page = self.client.post(self.url, {**self.case_data(), 'add-case': '1'})
        doc = fromstring(page.content)
        self.assertEqual(doc.xpath('//input[@name="cases-TOTAL_FORMS"]/@value'), ['3'])
        self.assertEqual(doc.xpath('//tbody/tr/td/input[@name="cases-0-points"]/@value'), ['7'])
        self.assertEqual(doc.xpath('//tbody/tr/td/input[@list="case-files"]/@value')[:2], ['01.in', '01.out'])
        self.assertFalse(ProblemData.objects.exists())
        compile_data.assert_not_called()

    @override_settings(DATA_UPLOAD_MAX_NUMBER_FIELDS=83)
    def test_form_accounts_for_transport_limit_and_missing_files(self):
        page = self.client.get(self.url)
        self.assertEqual(page.context_data['row_budget'], 5)
        page = self.client.post(self.url, self.case_data())
        self.assertContains(page, 'File missing from the archive.')
        self.assertFalse(ProblemData.objects.exists())

    @override_settings(VNOJ_TESTCASE_HARD_LIMIT=2)
    @patch('judge.views.problem_data.ProblemDataCompiler.generate')
    def test_native_add_respects_active_limit_and_never_saves(self, compile_data):
        data = {**self.case_data(), 'add-case': '1'}
        full = self.client.post(self.url, data)
        self.assertFalse(full.context_data['can_add_case'])
        self.assertEqual(full.context_data['cases_formset'].total_form_count(), 2)
        data['cases-0-DELETE'] = 'on'
        added = self.client.post(self.url, data)
        self.assertEqual(added.context_data['cases_formset'].total_form_count(), 3)
        self.assertFalse(added.context_data['can_add_case'])
        compile_data.assert_not_called()

    @patch('judge.views.problem_data.ProblemDataCompiler.generate')
    def test_missing_archive_can_be_cleared_without_losing_generator_arguments(self, compile_data):
        stored = ProblemData.objects.create(problem=self.problem, zipfile='pairs/missing.zip', generator='pairs/gen')
        with patch.object(stored.zipfile.storage, 'open', side_effect=FileNotFoundError):
            self.assertContains(self.client.get(self.url), 'The archive is empty or unreadable.')
            data = {**self.case_data(), 'cases-0-input_file': '', 'cases-0-output_file': ''}
            self.assertContains(self.client.post(self.url, data), 'The archive is empty or unreadable.')
            stored.refresh_from_db()
            self.assertEqual(stored.zipfile.name, 'pairs/missing.zip')
            compile_data.assert_not_called()
            self.assertRedirects(self.client.post(self.url, {**data, 'problem-data-zipfile-clear': 'on'}), self.url)
        stored.refresh_from_db()
        self.assertFalse(stored.zipfile)
        self.assertEqual(stored.generator.name, 'pairs/gen')
        self.assertEqual(self.problem.cases.get(order=2).generator_args, 'arg1')
        compile_data.assert_called_once()

    @override_settings(VNOJ_UPLOAD_SCAN_MODE='disabled')
    @patch('judge.views.problem_data.ProblemDataCompiler.generate')
    def test_empty_zip_is_not_an_empty_dataset(self, compile_data):
        data = {**self.case_data(), 'cases-TOTAL_FORMS': '0'}
        for directory_only in (False, True):
            buffer = BytesIO()
            with ZipFile(buffer, 'w') as archive:
                if directory_only:
                    archive.writestr('empty/', '')
            upload = SimpleUploadedFile('empty.zip', buffer.getvalue(), 'application/zip')
            page = self.client.post(self.url, {**data, 'problem-data-zipfile': upload})
            self.assertContains(page, 'The archive is empty or unreadable.')
            self.assertFalse(ProblemData.objects.exists())
        compile_data.assert_not_called()
        self.assertRedirects(self.client.post(self.url, data), self.url)
        compile_data.assert_called_once()

    @patch('judge.views.problem_data.ProblemDataCompiler.generate')
    def test_batch_and_score_errors_precede_writes_and_allow_implicit_end(self, compile_data):
        ProblemData.objects.create(problem=self.problem, generator='pairs/gen')
        data = {**self.case_data(), 'cases-1-type': 'S'}
        for changes in ({'cases-0-type': 'E'}, {'cases-0-type': 'S'}, {'cases-0-DELETE': 'on'}):
            self.assertContains(self.client.post(self.url, {**data, **changes}), 'Empty batches not allowed.')
        self.assertContains(self.client.post(self.url, {**data, 'cases-1-points': '0'}),
                            'Total points must be greater than 0.')
        self.assertFalse(self.problem.cases.exists())
        compile_data.assert_not_called()
        self.assertRedirects(self.client.post(self.url, data), self.url)
        compile_data.assert_called_once()

    @patch('judge.views.problem_data.ProblemDataView.get_valid_files')
    def test_batch_validation_uses_visual_order(self, files):
        files.return_value = (['02.in', '02.out'], None)
        data = {**self.case_data(), 'cases-1-type': 'E', 'cases-0-points': ''}
        page = self.client.post(self.url, data)
        self.assertContains(page, 'Start a batch before ending it.')
        self.assertContains(page, 'Enter points for this case or batch.')
        self.assertFalse(ProblemData.objects.exists())

    @staticmethod
    def case_data():
        return {
            'problem-data-grader': 'standard', 'problem-data-checker': 'standard',
            'cases-TOTAL_FORMS': '2', 'cases-INITIAL_FORMS': '0',
            'cases-0-order': '2', 'cases-0-type': 'C', 'cases-0-input_file': '02.in', 'cases-0-output_file': '02.out',
            'cases-0-points': '7', 'cases-0-is_pretest': 'on', 'cases-0-generator_args': 'arg1',
            'cases-1-order': '1', 'cases-1-type': 'C', 'cases-1-input_file': '01.in', 'cases-1-output_file': '01.out',
            'cases-1-points': '3',
        }

    @patch('judge.views.problem_data.ProblemDataCompiler.generate')
    @patch('judge.views.problem_data.ProblemDataView.get_valid_files')
    def test_validation_preserves_reordered_fields_and_reports_file_errors(self, files, compile_data):
        files.return_value = (['01.in', '01.out', '02.in', '<angle>.out'], None)
        data = self.case_data()
        data.update({'problem-data-io_method': 'file', 'problem-data-checker': 'bridged'})
        page = self.client.post(self.url, data)
        self.assertContains(page, 'File missing from the archive.')
        doc = fromstring(page.content)
        for field in ('problem-data-io_input_file', 'problem-data-io_output_file', 'problem-data-custom_checker',
                      'cases-0-output_file'):
            self.assertEqual(doc.xpath('//input[@name="%s"]/@aria-invalid' % field), ['true'])
        self.assertEqual(doc.xpath('//tbody/tr/td/input[@list="case-files"]/@value'),
                         ['01.in', '01.out', '02.in', '02.out'])
        self.assertNotContains(page, '<angle>')
        self.assertFalse(ProblemData.objects.exists())
        self.assertFalse(ProblemTestCase.objects.exists())
        compile_data.assert_not_called()

    @patch('judge.views.problem_data.ProblemDataCompiler.generate')
    @patch('judge.views.problem_data.ProblemDataView.get_valid_files')
    def test_save_order_pretest_and_hidden_settings_then_delete(self, files, compile_data):
        files.return_value = (['01.in', '01.out', '02.in', '02.out'], None)
        data = self.case_data()
        page = self.client.post(self.url + '?add-case=1', data)
        self.assertRedirects(page, self.url)
        compile_data.assert_called_once()
        first, second = self.problem.cases.order_by('order')
        self.assertEqual((first.points, first.is_pretest), (3, False))
        self.assertEqual((second.points, second.is_pretest, second.generator_args), (7, True, 'arg1'))
        data.update({'cases-INITIAL_FORMS': '2', 'cases-0-id': second.pk, 'cases-1-id': first.pk,
                     'cases-0-DELETE': 'on'})
        self.assertRedirects(self.client.post(self.url, data), self.url)
        self.assertEqual(list(self.problem.cases.all()), [first])
