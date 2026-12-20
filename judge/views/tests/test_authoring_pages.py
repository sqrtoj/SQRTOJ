import json
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from lxml.html import fromstring

from judge.forms import ContestForm, ProblemEditForm
from judge.models import (ContestAnnouncement, ContestMoss, ProblemClarification, ProblemTranslation, Tag, TagData,
                          TagGroup, TagProblem)
from judge.models.tests.util import (create_contest, create_contest_participation, create_contest_problem,
                                     create_organization, create_problem, create_user)
from judge.utils.codeforces_polygon import ImportPolygonError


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
        self.assertContains(page, self.assign)
        self.assertContains(page, self.user.username)
        self.assertContains(self.client.get(self.assign), 'No tags available to assign.')
        Tag.objects.create(name='Greedy', code='greedy', group=self.tag.group)
        form = fromstring(self.client.get(self.assign).content)
        self.assertTrue(form.xpath('//input[@value="binary" and @checked and @disabled]'))
        self.assertTrue(form.xpath('//input[@value="greedy" and not(@disabled)]'))
        self.assertTrue(form.xpath('//form[@data-guard-draft]//button[@type="submit"]'))


class ContestAuthorPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = create_user('author', user_permissions=[
            'clone_problem', 'clone_contest', 'moss_contest', 'edit_own_contest', 'edit_own_problem',
        ])
        cls.contest = create_contest('weekly', authors=['author'], is_visible=True)
        cls.problem = create_problem('strings', authors=['author'], is_public=True)
        cls.booklet = reverse('contest_all_problems', args=[cls.contest.key])
        cls.moss = reverse('contest_moss', args=[cls.contest.key])

    def setUp(self):
        self.client.force_login(self.author)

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
        self.problem.types.create(name='trees', full_name='Trees')
        self.contest.private_contestants.add(previous)
        self.contest.end_time = self.contest.start_time + timedelta(hours=2)
        self.contest.save(update_fields=['end_time'])
        for route, key, users in [('contest_edit', self.contest.key, self.contest.private_contestants),
                                  ('problem_edit', self.problem.code, self.problem.testers)]:
            with self.subTest(route=route):
                url = reverse(route, args=[key])
                editor, = fromstring(self.client.get(url).content).xpath('//form[@data-guard-draft]')
                for template in editor.xpath('.//template'):
                    template.drop_tree()
                data = dict(editor.form_values())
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
