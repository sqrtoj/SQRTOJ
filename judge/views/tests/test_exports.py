import json
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from kombu.exceptions import OperationalError
from lxml.html import fromstring

from judge.models.tests.util import create_contest, create_user
from judge.tasks import prepare_contest_data, prepare_user_data
from judge.utils.file_cache import export_filename


@override_settings(DMOJ_USER_DATA_DOWNLOAD=True, DMOJ_CONTEST_DATA_DOWNLOAD=True)
class DataExportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = create_user('setter', user_permissions=['edit_own_contest'])
        cls.contest = create_contest('winter', authors=['setter'], is_visible=True,
                                     end_time=timezone.now() - timedelta(days=1))
        cls.personal = reverse('user_prepare_data')
        cls.event = reverse('contest_prepare_data', args=[cls.contest.key])

    def setUp(self):
        self.client.force_login(self.user)
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        rules = override_settings(DMOJ_USER_DATA_CACHE=folder.name, DMOJ_CONTEST_DATA_CACHE=folder.name)
        rules.enable()
        self.addCleanup(rules.disable)
        self.task_id = str(uuid4())
        self.addCleanup(cache.clear)

    def archive(self, kind, owner):
        (self.directory / export_filename(kind, owner.pk)).write_bytes(b'fixture')

    def test_native_filters_render_and_retain_invalid_input(self):
        for path in (self.personal, self.event):
            with self.subTest(path=path):
                page = self.client.get(path)
                self.assertContains(page, 'id="submission-options"')
                self.assertNotContains(page, 'select2.js')
                self.assertEqual(b'name="comment_download"' in page.content, path == self.personal)
                post = {'submission_download': 'on', 'submission_problem_glob': '', 'submission_results': ['WA']}
                invalid = self.client.post(path, post)
                self.assertContains(invalid, 'Enter a problem code or * for all problems.')
                doc = fromstring(invalid.content)
                self.assertTrue(doc.xpath('//input[@name="submission_results" and @value="WA" and @checked]'))
                self.assertTrue(doc.xpath('//input[@name="submission_problem_glob" and @aria-invalid="true"]'))

    @patch.object(prepare_user_data, 'apply_async')
    def test_comments_only_and_progress_keep_the_last_download(self, dispatch):
        self.archive('user', self.user.profile)
        dispatch.return_value.id = self.task_id
        page = self.client.post(self.personal, {'comment_download': 'on'})
        self.assertEqual(page.status_code, 302)
        self.assertEqual(parse_qs(urlsplit(page.url).query)['redirect'], [self.personal])
        owner, filters = dispatch.call_args.kwargs['args']
        self.assertEqual(owner, self.user.profile.pk)
        self.assertFalse(json.loads(filters)['submission_download'])
        self.assertTrue(json.loads(filters)['comment_download'])
        self.assertFalse(dispatch.call_args.kwargs['retry'])
        with patch('judge.views.exports.task_status_by_id') as task:
            task.return_value.status = 'PROGRESS'
            page = self.client.get(self.personal)
            self.assertContains(page, 'Track progress')
            self.assertContains(page, reverse('user_download_data'))
            self.assertNotContains(page, 'id="download-data-form"')
            self.assertEqual(self.client.post(self.personal, {'comment_download': 'on'}).status_code, 302)
            task.return_value.status = 'SUCCESS'
            page = self.client.get(self.personal)
            self.assertContains(page, 'class="time-remaining"')
            self.assertContains(page, reverse('user_download_data'))
            self.assertNotContains(page, 'Track progress')
        dispatch.assert_called_once()

    @patch.object(prepare_contest_data, 'apply_async')
    def test_contest_submission_filters_and_duplicate_send_without_previous_file(self, dispatch):
        dispatch.return_value.id = self.task_id
        data = {'submission_download': 'on', 'submission_problem_glob': 'a*', 'submission_results': ['AC', 'WA']}
        page = self.client.post(self.event, data)
        self.assertEqual(page.status_code, 302)
        self.assertEqual(urlsplit(page.url).path, reverse('task_status', args=[self.task_id]))
        owner, filters = dispatch.call_args.kwargs['args']
        self.assertEqual(owner, self.contest.id)
        self.assertEqual(json.loads(filters)['submission_results'], ['AC', 'WA'])
        with patch('judge.views.exports.task_status_by_id') as task:
            task.return_value.status = 'PENDING'
            self.assertRedirects(self.client.post(self.event, data), self.event, fetch_redirect_response=False)
        dispatch.assert_called_once()

    @patch.object(prepare_user_data, 'apply_async', side_effect=OperationalError('unavailable'))
    def test_queue_failure_does_not_consume_cooldown_or_expose_error(self, dispatch):
        self.archive('user', self.user.profile)
        page = self.client.post(self.personal, {'comment_download': 'on'})
        self.assertContains(page, 'Could not start the download.', status_code=503)
        self.assertNotContains(page, 'unavailable', status_code=503)
        self.assertContains(page, reverse('user_download_data'), status_code=503)
        self.user.profile.refresh_from_db()
        self.assertIsNone(self.user.profile.data_last_downloaded)
        dispatch.assert_called_once()

    @patch.object(prepare_user_data, 'apply_async')
    def test_second_tab_finishing_during_validation_is_not_queued_twice(self, dispatch):
        def finish_first_export(*args, **kwargs):
            self.archive('user', self.user.profile)
            profile = self.user.profile
            profile.data_last_downloaded = timezone.now()
            profile.save(update_fields=['data_last_downloaded'])
            return True

        with patch('judge.views.exports.cache.add', side_effect=finish_first_export):
            result = self.client.post(self.personal, {'comment_download': 'on'})
        self.assertRedirects(result, self.personal, fetch_redirect_response=False)
        dispatch.assert_not_called()

    @patch.object(prepare_contest_data, 'apply_async')
    def test_contest_always_exports_submissions_even_without_javascript(self, dispatch):
        page = self.client.get(self.event)
        doc = fromstring(page.content)
        self.assertFalse(doc.xpath('//input[@type="checkbox" and @name="submission_download"]'))
        dispatch.return_value.id = self.task_id
        response = self.client.post(self.event, {'submission_problem_glob': '*'})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(json.loads(dispatch.call_args.kwargs['args'][1])['submission_download'])

    @patch.object(prepare_contest_data, 'apply_async')
    def test_feature_flags_permissions_and_contest_end_are_enforced(self, dispatch):
        with override_settings(DMOJ_USER_DATA_DOWNLOAD=False, DMOJ_CONTEST_DATA_DOWNLOAD=False):
            self.assertEqual(self.client.get(self.personal).status_code, 404)
            self.assertEqual(self.client.get(self.event).status_code, 404)
        live = create_contest('live', authors=['setter'], is_visible=True)
        self.assertEqual(self.client.get(reverse('contest_prepare_data', args=[live.key])).status_code, 403)
        self.client.force_login(create_user('reader'))
        self.assertEqual(self.client.get(self.event).status_code, 403)
        dispatch.assert_not_called()


class TaskStatusTests(TestCase):
    def setUp(self):
        self.user = create_user('solver')
        self.client.force_login(self.user)
        self.task_id = str(uuid4())
        self.url = reverse('task_status', args=[self.task_id])

    @patch('judge.views.tasks.AsyncResult')
    def test_known_progress_without_scripts_and_safe_redirect(self, task):
        task.return_value.state = 'PROGRESS'
        task.return_value.info = {'stage': 'Packing', 'done': 5, 'total': 16}
        page = self.client.get(self.url, {'redirect': 'https://example.org/unrelated'})
        doc = fromstring(page.content)
        self.assertTrue(doc.xpath('//progress[@value="5" and @max="16"]'))
        self.assertContains(page, 'Packing')
        self.assertContains(page, '5 / 16')
        self.assertContains(page, 'data-redirect=""')
        self.assertContains(page, 'id="task-refresh"')
        self.assertContains(page, 'data-task-state="active"')
        self.assertContains(page, 'aria-busy="true"')
        self.assertNotContains(page, 'task_status.css')

    @patch('judge.views.tasks.AsyncResult')
    def test_failure_and_revocation_stop_polling_and_offer_a_safe_exit(self, task):
        task.return_value.state = 'FAILURE'
        task.return_value.info = 'Internal exception'
        result = reverse('problem_submissions_rescore_success', args=['test', self.task_id])
        page = self.client.get(self.url, {'redirect': result})
        self.assertContains(page, 'An error occurred while running the task.')
        self.assertNotContains(page, 'Internal exception')
        self.assertNotContains(page, 'task-status.js')
        self.assertContains(page, 'data-task-state="failure"')
        self.assertContains(page, 'aria-busy="false"')
        self.assertContains(page, reverse('problem_manage_submissions', args=['test']))
        task.return_value.state = 'REVOKED'
        self.assertContains(self.client.get(self.url), 'This task was cancelled.')

    @patch('judge.views.tasks.AsyncResult')
    def test_success_has_a_stable_completion_state(self, task):
        task.return_value.state = 'SUCCESS'
        page = self.client.get(self.url)
        self.assertContains(page, 'data-task-state="success"')
        self.assertContains(page, 'aria-busy="false"')
        self.assertNotContains(page, 'id="task-refresh"')
