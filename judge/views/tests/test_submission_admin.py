from unittest.mock import patch

from django.contrib import messages
from django.contrib.messages import get_messages
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from lxml.html import fromstring

from judge.models import Language, Submission, SubmissionSource
from judge.models.tests.util import create_problem, create_user


class SubmissionAdminTestCase(TestCase):
    fixtures = ['language_all.json']
    permissions = ['edit_own_problem', 'rejudge_submission']

    @classmethod
    def setUpTestData(cls):
        cls.editor = create_user('editor', is_staff=True, user_permissions=cls.permissions)
        cls.solver = create_user('solver')
        cls.problem = create_problem('ranges', authors=['editor'], is_public=True)
        cls.language = Language.objects.get(key='CPP17')
        cls.submission = cls.attempt()
        cls.list_url = reverse('admin:judge_submission_changelist')
        cls.change_url = reverse('admin:judge_submission_change', args=[cls.submission.pk])
        cls.judge_url = reverse('admin:judge_submission_rejudge', args=[cls.submission.pk])
        cls.widget_url = reverse('submission_rejudge')
        cls.detail_url = reverse('submission_status', args=[cls.submission.pk])

    @classmethod
    def attempt(cls, source=True, **overrides):
        defaults = {
            'language': cls.language, 'problem': cls.problem, 'user': cls.solver.profile, 'status': 'D',
            'result': 'WA', 'time': 0.125, 'memory': 1536, 'points': 0.5,
        }
        attempt = Submission.objects.create(**{**defaults, **overrides})
        if source:
            SubmissionSource.objects.create(submission=attempt, source='int main() {}')
        return attempt

    def setUp(self):
        self.client.force_login(self.editor)
        judge = patch.object(Submission, 'judge', autospec=True, return_value=True)
        self.judge = judge.start()
        self.addCleanup(judge.stop)

    def selection(self, *ids):
        return self.client.post(self.list_url, {
            'action': 'judge', 'index': 0, '_selected_action': ids, 'select_across': 0,
        })

    def test_one_selection_control_and_only_csrf_in_each_rejudge_form(self):
        for url in (self.list_url, self.change_url):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            html = fromstring(response.content)
            self.assertEqual(html.xpath('//button[@form="empty-action-form"]/@formaction'), [self.judge_url])
            self.assertEqual(html.xpath('//form[@id="empty-action-form"]/@method'), ['post'])
            self.assertEqual(html.xpath('//form[@id="empty-action-form"]//input/@name'), ['csrfmiddlewaretoken'])
            self.assertNotIn(self.judge_url, html.xpath('//a/@href'))
        listing = self.client.get(self.list_url)
        self.assertContains(listing, 'id="action-toggle"', count=1)
        self.assertContains(listing, 'class="action-counter"', count=1)
        self.assertContains(listing, 'Select submission #%d' % self.submission.pk)
        self.assertContains(listing, self.change_url)
        self.assertContains(listing, '125<span class="metric-unit"> ms')
        self.assertContains(listing, '1.5<span class="metric-unit"> MB')
        self.assertContains(listing, 'title="1536 KiB"')
        self.assertContains(listing, 'class="field-score">0.5</td>')
        self.assertContains(listing, 'name="action"', count=1)
        self.assertNotContains(listing, '.actions({')
        self.judge.assert_not_called()

    def test_staff_list_uses_the_same_precision_as_public_results(self):
        Submission.objects.filter(pk=self.submission.pk).update(time=0.0995, memory=1280)
        listing = self.client.get(self.list_url, HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(listing, '100<span class="metric-unit"> ms')
        self.assertContains(listing, 'title="1280 KiB">1.3<span class="metric-unit"> MB')

    def test_colours_keep_verdict_separate_from_case_points_and_pending_status(self):
        cases = [
            (self.attempt(case_points=50, case_total=100), 'WA', '50 / 100'),
            (self.attempt(result='AC', case_points=50, case_total=100), '_AC', '50 / 100'),
            (self.attempt(result='RTE', case_points=0, case_total=100), 'RTE', '0 / 100'),
            (self.attempt(status='G', result='AC', case_points=100, case_total=100), 'G', None),
            (self.attempt(status='CE', result=None), 'CE', None),
        ]
        listing = self.client.get(self.list_url)
        self.assertNotContains(listing, 'sqrtoj.result-colors.%s' % self.editor.pk)
        doc = fromstring(listing.content)
        for obj, outcome, score in cases:
            with self.subTest(outcome=outcome):
                row, = doc.xpath('//tr[.//input[@class="action-select" and @value=$pk]]', pk=str(obj.pk))
                self.assertEqual(row.get('data-outcome'), outcome)
                self.assertEqual(row.xpath('.//span[@class="score"]/text()'), [score] if score else [])
                if score:
                    self.assertEqual(row.xpath('.//strong/text()'), ['PA' if outcome == '_AC' else outcome])
                    self.assertNotIn('--score:', row.get('style') or '')
                else:
                    self.assertIsNone(row.get('style'))

    def test_filters_sorting_selection_and_reset_share_the_visible_queryset(self):
        self.attempt(language=Language.objects.get(key='PY3'))
        self.attempt(result='AC')
        self.attempt(status='IE')
        self.attempt(problem=create_problem('outside'))
        params = {'q': 'solver', 'status': 'D', 'result': 'WA', 'language__id__exact': self.language.pk, 'o': '-1'}
        filtered = self.client.get(self.list_url, params)
        self.assertEqual(filtered.status_code, 200)
        html = fromstring(filtered.content)
        self.assertEqual(html.xpath('//input[@class="action-select"]/@value'), [str(self.submission.pk)])
        for name in ('language__id__exact', 'status', 'result'):
            self.assertEqual(html.xpath('//select[@name=$name]/option[@selected]/@value', name=name),
                             [str(params[name])])
        self.assertContains(filtered, 'aria-sort="descending"')
        self.assertContains(filtered, 'Clear filters')
        reset = self.client.get(self.list_url, {key: '' for key in params if key != 'o'})
        self.assertContains(reset, 'class="action-select"', count=4)
        empty = self.client.get(self.list_url, {'q': 'missing'})
        self.assertContains(empty, 'No submissions to display.')
        self.assertNotContains(empty, 'id="action-toggle"')

    def test_permissions_removed_or_problem_no_longer_editable(self):
        self.editor.user_permissions.set(self.editor.user_permissions.filter(codename='edit_own_problem'))
        self.assertNotContains(self.client.get(self.list_url), 'class="rejudge-button"')
        self.assertNotContains(self.client.get(self.change_url), 'class="rejudge-button"')
        self.assertNotContains(self.client.get(self.list_url), 'value="judge"')
        self.assertEqual(self.client.post(self.judge_url).status_code, 403)
        self.assertEqual(self.client.post(self.widget_url, {'id': self.submission.pk}).status_code, 403)
        peer = create_user('otherstaff', is_staff=True, user_permissions=self.permissions)
        self.client.force_login(peer)
        self.assertEqual(self.client.post(self.judge_url).status_code, 404)
        self.assertEqual(self.client.post(self.widget_url, {'id': self.submission.pk}).status_code, 403)
        self.selection(self.submission.pk)
        self.judge.assert_not_called()

    def test_nonstaff_author_has_public_action_but_no_admin_link(self):
        author = create_user('author', user_permissions=self.permissions)
        self.problem.curators.add(author.profile)
        self.client.force_login(author)
        response = self.client.get(self.detail_url)
        self.assertNotContains(response, self.change_url)
        self.assertContains(response, 'action="%s"' % self.widget_url)
        self.assertEqual(self.client.post(self.judge_url).status_code, 302)
        self.judge.assert_not_called()
        self.assertContains(self.client.post(self.widget_url, {'id': self.submission.pk}), 'success')
        self.judge.assert_called_once_with(self.submission, rejudge=True, rejudge_user=author)

    def test_invalid_methods_csrf_and_missing_ids_do_not_rejudge(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.editor)
        for url in (self.judge_url, self.widget_url):
            self.assertEqual(self.client.get(url).status_code, 405)
            response = client.post(url, {'id': self.submission.pk}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
            self.assertEqual(response.status_code, 403)
        for invalid in ({}, {'id': 'unknown'}, {'id': '0'}, {'id': -1}, {'id': self.submission.pk + 1}):
            self.assertEqual(self.client.post(self.widget_url, invalid).status_code, 400)
        self.judge.assert_not_called()

    def test_locked_pending_or_missing_source_omit_action_and_block_stale_posts(self):
        attempts = [self.attempt(source=False), self.attempt(locked_after=timezone.now())]
        attempts.extend(self.attempt(status=status) for status in Submission.IN_PROGRESS_GRADING_STATUS)
        listing = self.client.get(self.list_url)
        for attempt in attempts:
            url = reverse('admin:judge_submission_rejudge', args=[attempt.pk])
            self.assertNotContains(listing, url)
            self.assertNotContains(self.client.get(reverse('admin:judge_submission_change', args=[attempt.pk])), url)
            self.assertRedirects(self.client.post(url), self.list_url, fetch_redirect_response=False)
            self.assertEqual(self.client.post(self.widget_url, {'id': attempt.pk}).status_code, 409)
        response = self.selection(*(attempt.pk for attempt in attempts))
        notices = list(get_messages(response.wsgi_request))
        self.assertIn('No submissions are eligible for rejudging.', [str(notice) for notice in notices])
        self.assertNotIn(messages.SUCCESS, [notice.level for notice in notices])
        self.judge.assert_not_called()

    def test_individual_post_redirects_keep_local_destinations(self):
        target = self.list_url + '?q=solver'
        response = self.client.post(self.judge_url, HTTP_REFERER=target)
        self.assertRedirects(response, target, fetch_redirect_response=False)
        self.judge.assert_called_once_with(self.submission, rejudge=True, rejudge_user=self.editor)
        external = 'https://outside.example/return'
        self.assertRedirects(self.client.post(self.judge_url, HTTP_REFERER=external), self.list_url,
                             fetch_redirect_response=False)
        data = {'id': self.submission.pk, 'path': external}
        self.assertContains(self.client.post(self.widget_url, data), 'success')
        data['path'] = self.detail_url
        self.assertRedirects(self.client.post(self.widget_url, data), self.detail_url, fetch_redirect_response=False)
        self.assertEqual(self.judge.call_count, 4)

    def test_failed_judge_never_reports_success(self):
        self.judge.return_value = False
        response = self.client.post(self.judge_url)
        self.assertEqual([msg.level for msg in get_messages(response.wsgi_request)], [messages.ERROR])
        self.assertEqual(self.client.post(self.widget_url, {'id': self.submission.pk}).status_code, 503)
        self.assertEqual(self.judge.call_count, 2)

    def test_partial_failure_reports_actual_count_and_stops(self):
        def judge(submission, **kwargs):
            if submission.pk == self.submission.pk:
                return True
            submission.status = 'IE'
            return False

        self.judge.side_effect = judge
        failed, last = self.attempt(), self.attempt()
        response = self.selection(self.submission.pk, failed.pk, last.pk)
        self.assertEqual(self.judge.call_count, 2)
        notices = list(get_messages(response.wsgi_request))
        self.assertEqual([notice.level for notice in notices], [messages.ERROR, messages.INFO])
        self.assertIn('1 submission was successfully scheduled', str(notices[1]))

    @override_settings(DMOJ_SUBMISSIONS_REJUDGE_LIMIT=1)
    def test_limit_applies_before_scheduling(self):
        response = self.selection(self.submission.pk, self.attempt().pk)
        self.assertEqual([msg.level for msg in get_messages(response.wsgi_request)], [messages.ERROR])
        self.judge.assert_not_called()
