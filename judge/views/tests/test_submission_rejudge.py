from datetime import datetime, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from kombu.exceptions import OperationalError
from lxml.html import fromstring

from judge.models import Language, Submission, SubmissionSource
from judge.models.tests.util import create_contest, create_contest_problem, create_organization, create_problem, \
    create_user
from judge.tasks.submission import rejudge_submissions, rescore_problem


class RejudgeAllTestCase(TestCase):
    fixtures = ['language_all.json']
    permissions = ['edit_own_problem', 'rejudge_submission', 'rejudge_submission_lot']

    @classmethod
    def setUpTestData(cls):
        cls.editor = create_user('editor', is_staff=True, user_permissions=cls.permissions)
        cls.solver = create_user('solver')
        cls.club = create_organization('club')
        cls.editor.profile.organizations.add(cls.club)
        cls.task = create_problem('prime', is_public=True, authors=['editor'], organizations=['club'])
        cls.other = create_problem('ranges', is_public=True)
        cls.language = Language.objects.get(key='CPP17')
        cls.path = reverse('all_submissions')
        cls.review = cls.path + '?rejudge=all'
        cls.manage = reverse('problem_manage_submissions', args=[cls.task.code])
        cls.rejudge = reverse('problem_submissions_rejudge', args=[cls.task.code])
        cls.preview = reverse('problem_submissions_rejudge_preview', args=[cls.task.code])
        cls.rescore = reverse('problem_submissions_rescore_all', args=[cls.task.code])
        cls.attempt = cls.attempt_for(cls.task)

    @classmethod
    def attempt_for(cls, problem, *, source=True, **fields):
        defaults = {'status': 'D', 'result': 'WA', 'user': cls.solver.profile, 'language': cls.language}
        sub = Submission.objects.create(problem=problem, **{**defaults, **fields})
        if source:
            SubmissionSource.objects.create(submission=sub, source='int main() {}')
        return sub

    def setUp(self):
        cache.clear()
        self.client.force_login(self.editor)
        queue = patch.object(rejudge_submissions, 'apply_async')
        self.queue = queue.start()
        self.addCleanup(queue.stop)
        self.queue.return_value.id = str(uuid4())

    def token(self, path=None):
        response = self.client.get(path or self.review)
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])
        return fromstring(response.content).xpath('//input[@name="selection"]/@value')[0]

    def test_staff_and_all_three_permissions_are_required(self):
        for index in range(len(self.permissions) + 1):
            user = create_user('staff%d' % index, is_staff=index < len(self.permissions),
                               user_permissions=self.permissions[:index] + self.permissions[index + 1:])
            self.task.authors.add(user.profile)
            self.client.force_login(user)
            self.assertNotContains(self.client.get(self.path), 'class="button btn-secondary rejudge-all"')
            self.assertEqual(self.client.get(self.review).status_code, 403)
            self.assertEqual(self.client.post(self.review).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.review).status_code, 403)
        self.queue.assert_not_called()

    def test_invalid_member_organization_never_falls_back_to_site_wide_results(self):
        for org in ('0', '-1', 'deleted'):
            for params in ({}, {'results': ''}, {'rejudge': 'all'}):
                with self.subTest(organization=org, params=params):
                    response = self.client.get(self.path, {'organization': org, **params})
                    self.assertEqual(response.status_code, 404)
        self.queue.assert_not_called()

    def test_verdict_filters_rejudge_only_the_reviewed_completed_runs(self):
        accepted = self.attempt_for(self.task, result='AC', case_points=5, case_total=5)
        partial = self.attempt_for(self.task, result='AC', case_points=2, case_total=5)
        self.attempt_for(self.task, status='G', result='AC', case_points=2, case_total=5)
        for status, expected in (
            ('AC_ONLY', [accepted.pk]), ('PA', [partial.pk]), ('AC', [accepted.pk, partial.pk]),
            ('PA&status=PENDING', [partial.pk]),
        ):
            with self.subTest(status=status):
                self.queue.reset_mock()
                review = self.review + '&status=' + status
                token = self.token(review)
                self.assertEqual(self.client.post(review, {'selection': token}).status_code, 302)
                self.queue.assert_called_once_with(args=(expected, self.editor.pk), kwargs={}, retry=False)

    def test_queue_only_has_no_rejudge_action(self):
        self.attempt_for(self.task, status='G', result='AC')
        for status in ('PENDING', 'G', 'QU&status=G'):
            path = self.path + '?status=' + status
            self.assertNotContains(self.client.get(path), 'class="button btn-secondary rejudge-all"')
            self.assertNotContains(self.client.get(path + '&rejudge=all'), 'name="selection"')
        self.queue.assert_not_called()

    def test_review_and_detail_links_never_repeat_a_navigation_action(self):
        query = {'at': self.attempt.pk, 'paused': '1', 'export': '1', 'language': ['CPP17', 'PY3'], 'status': 'WA'}
        page = self.client.get(self.path, query)
        filters = {'status': ['WA'], 'language': ['CPP17', 'PY3']}
        self.assertEqual(parse_qs(urlparse(page.context_data['rejudge_url']).query), dict(filters, rejudge=['all']))
        status, = fromstring(page.content).xpath('//a[@data-status-link]/@href')
        self.assertEqual(parse_qs(urlparse(status).query), dict(filters, list=[self.path], paused=['1']))
        self.queue.assert_not_called()

    def test_problem_management_preserves_filters_and_excludes_hidden_contests(self):
        contest = create_contest('hidden', is_visible=True, show_submission_list=False)
        create_contest_problem(contest, self.task)
        self.attempt_for(self.task, contest_object=contest)
        self.attempt_for(self.task, result='AC')
        self.attempt_for(self.task, language=Language.objects.get(key='PY3'))
        self.attempt_for(self.other)
        last = self.attempt_for(self.task)
        query = '?start=%d&end=%d&language=%d&result=WA' % (self.attempt.pk, last.pk, self.language.pk)
        preview = self.client.post(self.preview, {'use_range': 'on', 'start': self.attempt.pk, 'end': last.pk,
                                                  'language': self.language.pk, 'result': 'WA'})
        self.assertEqual(preview.content, b'2')
        review = self.rejudge + query
        token = self.token(review)
        page = fromstring(self.client.get(self.manage + query).content)
        self.assertEqual(page.xpath('//form[@id="rejudge-filters"]/@method'), ['get'])
        self.assertEqual(page.xpath('//select[@name="result"]/option[@selected]/@value'), ['WA'])
        self.assertEqual(page.xpath('//input[@name="end"]/@value'), [str(last.pk)])
        self.assertEqual(self.client.post(self.rejudge, {'selection': token}).status_code, 409)
        self.queue.assert_not_called()
        result = self.client.post(review, {'selection': token})
        self.assertEqual(parse_qs(urlparse(result.url).query)['redirect'], [self.manage + query])
        self.queue.assert_called_once_with(args=([self.attempt.pk, last.pk], self.editor.pk),
                                           kwargs={'managed_problem_id': self.task.pk}, retry=False)

    def test_invalid_problem_filters_and_unsigned_posts_never_schedule_work(self):
        for params in ({'use_range': 'on'}, {'start': 2}, {'end': 5}, {'start': 2, 'end': 1},
                       {'start': [1, 2], 'end': 5}, {'start': -1, 'end': 1}, {'result': 'unknown'},
                       {'language': 'invalid'}, {'start': 2 ** 65, 'end': 2 ** 65}):
            with self.subTest(params=params):
                self.assertEqual(self.client.post(self.preview, params).status_code, 400)
                response = self.client.get(self.rejudge, params)
                self.assertContains(response, 'role="alert"', status_code=400)
                self.assertNotContains(response, 'name="selection"', status_code=400)
        self.assertEqual(self.client.post(self.rejudge, {'result': 'WA'}).status_code, 400)
        self.assertNotContains(self.client.get(self.rejudge, {'result': 'MLE'}), 'name="selection"')
        token = self.token(self.rejudge)
        self.attempt.status = 'G'
        self.attempt.save(update_fields=['status'])
        self.assertEqual(self.client.post(self.rejudge, {'selection': token}).status_code, 409)
        self.queue.assert_not_called()

    def test_problem_tools_require_management_and_bulk_permissions_separately(self):
        limited = create_user('limited', is_staff=True, user_permissions=self.permissions[:2])
        self.task.authors.add(limited.profile)
        self.client.force_login(limited)
        page = self.client.get(self.manage)
        self.assertNotContains(page, 'id="rejudge-filters"')
        self.assertContains(page, 'id="compare-submissions"')
        self.assertEqual(self.client.get(self.rejudge).status_code, 403)
        self.assertEqual(self.client.post(self.preview).status_code, 403)
        self.client.force_login(self.solver)
        self.assertEqual(self.client.get(self.manage).status_code, 404)
        self.assertEqual(self.client.post(self.rescore).status_code, 404)
        self.queue.assert_not_called()

    @patch.object(rejudge_submissions, 'update_state')
    @patch.object(Submission, 'judge', autospec=True, return_value=True)
    def test_problem_worker_rechecks_problem_and_contest_access(self, judge, update_state):
        self.other.authors.add(self.editor.profile)
        contest = create_contest('hidden', is_visible=True, show_submission_list=False)
        create_contest_problem(contest, self.task)
        ids = [self.attempt.pk, self.attempt_for(self.other).pk, self.attempt_for(self.task, contest_object=contest).pk]
        self.assertEqual(rejudge_submissions.run(ids, self.editor.pk, managed_problem_id=self.task.pk), 1)
        judge.assert_called_once_with(self.attempt, rejudge=True, batch_rejudge=True, rejudge_user=self.editor)
        self.task.authors.clear()
        with self.assertRaises(PermissionDenied):
            rejudge_submissions.run(ids, self.editor.pk, managed_problem_id=self.task.pk)
        with self.assertRaises(PermissionDenied):
            rescore_problem.run(self.task.pk, managed_by=self.editor.pk, last_id=self.attempt.pk)
        judge.assert_called_once()

    @patch.object(rescore_problem, 'apply_async')
    def test_rescore_needs_a_current_confirmed_count_and_rejects_duplicates(self, dispatch):
        def token():
            return fromstring(self.client.get(self.manage).content).xpath('//input[@name="rescore"]/@value')[0]

        self.assertEqual(self.client.get(self.rescore).status_code, 404)
        stale = token()
        last = self.attempt_for(self.task)
        for value in ('', stale, stale + 'x'):
            self.assertRedirects(self.client.post(self.rescore, {'rescore': value}), self.manage)
        current = token()
        with patch('judge.views.problem_manage.REVIEW_TTL', -1):
            self.assertRedirects(self.client.post(self.rescore, {'rescore': current}), self.manage)
        dispatch.assert_not_called()
        dispatch.return_value.id = str(uuid4())
        response = self.client.post(self.rescore, {'rescore': current})
        self.assertEqual(urlparse(response.url).path, reverse('task_status', args=[dispatch.return_value.id]))
        self.assertRedirects(self.client.post(self.rescore, {'rescore': current}), self.manage)
        dispatch.assert_called_once_with(
            args=(self.task.pk,), kwargs={'managed_by': self.editor.pk, 'last_id': last.pk}, retry=False,
        )
        self.queue.assert_not_called()

    @patch.object(rescore_problem, 'apply_async', side_effect=OperationalError('offline'))
    def test_rescore_queue_failure_returns_to_management_and_does_not_retry(self, dispatch):
        token = fromstring(self.client.get(self.manage).content).xpath('//input[@name="rescore"]/@value')[0]
        response = self.client.post(self.rescore, {'rescore': token}, follow=True)
        self.assertContains(response, 'Could not reach the queue')
        self.assertRedirects(self.client.post(self.rescore, {'rescore': token}), self.manage)
        dispatch.assert_called_once()

    @patch('judge.views.submission.SubmissionsListBase.paginate_by', 1)
    def test_all_filtered_pages_are_confirmed_once_without_new_arrivals(self):
        second = self.attempt_for(self.task)
        self.attempt_for(self.task, result='AC')
        self.attempt_for(self.task, user=self.editor.profile)
        self.attempt_for(self.task, language=Language.objects.get(key='PY3'))
        path = self.path + '?username=solver&problem=prime&status=WA&language=CPP17'
        page = self.client.get(path)
        self.assertEqual(len(page.context_data['submissions']), 1)
        review = self.path + page.context_data['rejudge_url']
        token = self.token(review)
        self.queue.assert_not_called()
        self.attempt_for(self.task)
        response = self.client.post(review, {'selection': token})
        self.assertEqual(response.status_code, 302)
        url = urlparse(response.url)
        self.assertEqual(url.path, reverse('task_status', args=[self.queue.return_value.id]))
        self.assertEqual(parse_qs(url.query)['redirect'], [path])
        with patch('judge.views.tasks.get_task_status', return_value={'code': 'SUCCESS'}):
            self.assertRedirects(self.client.get(response.url), path, fetch_redirect_response=False)
        duplicate = self.client.post(review, {'selection': token})
        self.assertNotContains(duplicate, 'name="selection"', status_code=409)
        self.queue.assert_called_once_with(args=([self.attempt.pk, second.pk], self.editor.pk), kwargs={}, retry=False)

    def test_locks_active_jobs_and_missing_sources_are_never_confirmed(self):
        self.attempt_for(self.other)
        self.attempt_for(self.task, source=False)
        for status in Submission.IN_PROGRESS_GRADING_STATUS:
            self.attempt_for(self.task, status=status)
        self.attempt_for(self.task, locked_after=timezone.now())
        response = self.client.get(self.review)
        self.assertContains(response, '<dd>1</dd>')
        self.assertContains(response, '<dd>6</dd>')
        token = self.token()
        self.attempt.locked_after = timezone.now()
        self.attempt.save(update_fields=['locked_after'])
        self.assertNotContains(self.client.post(self.review, {'selection': token}), 'name="selection"', status_code=409)
        self.assertNotContains(self.client.get(self.review), 'name="selection"')
        self.queue.assert_not_called()

    def test_review_preserves_local_day_and_rejects_a_changed_or_ambiguous_day(self):
        self.editor.profile.timezone = 'Asia/Ho_Chi_Minh'
        self.editor.profile.save(update_fields=['timezone'])
        midnight = datetime(2025, 2, 1, 17, tzinfo=timezone.utc)
        Submission.objects.filter(pk=self.attempt.pk).update(date=midnight)
        for date in (midnight - timedelta(seconds=1), midnight + timedelta(days=1)):
            Submission.objects.filter(pk=self.attempt_for(self.task).pk).update(date=date)
        review = self.review + '&date=2025-02-02'
        token = self.token(review)
        self.assertContains(self.client.get(review), '2025-02-02 · Asia/Ho_Chi_Minh')
        for url in (review + '&date=', self.review + '&date=2025-02-30'):
            self.assertEqual(self.client.get(url).status_code, 400)
            self.assertEqual(self.client.post(url, {'selection': token}).status_code, 400)
        self.assertEqual(self.client.post(self.review, {'selection': token}).status_code, 409)
        self.queue.assert_not_called()
        response = self.client.post(review, {'selection': token})
        self.assertEqual(parse_qs(urlparse(response.url).query)['redirect'], [self.path + '?date=2025-02-02'])
        self.queue.assert_called_once_with(args=([self.attempt.pk], self.editor.pk), kwargs={}, retry=False)

    def test_csrf_expiry_tampering_different_scope_and_different_user(self):
        token = self.token()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.editor)
        failure = client.post(self.review, {'selection': token}, HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(failure, 'Action not performed', status_code=403)
        self.assertContains(failure, 'copy any unsaved changes', status_code=403)
        self.assertNotIn('Location', failure)
        self.assertNotIn(token.encode(), failure.content)
        response = client.post(self.review, {'selection': token}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 403)
        self.queue.assert_not_called()
        self.assertEqual(self.client.post(self.path, {'selection': token}).status_code, 405)
        for invalid in ('', token + 'x', 'garbage'):
            self.assertEqual(self.client.post(self.review, {'selection': invalid}).status_code, 400)
        with patch('judge.views.submission_rejudge.REVIEW_TTL', -1):
            self.assertEqual(self.client.post(self.review, {'selection': token}).status_code, 409)
        other_scope = self.review + '&problem=prime'
        self.assertEqual(self.client.post(other_scope, {'selection': token}).status_code, 409)
        other_editor = create_user('curator', is_staff=True, user_permissions=self.permissions)
        self.task.curators.add(other_editor.profile)
        self.client.force_login(other_editor)
        self.assertEqual(self.client.post(self.review, {'selection': token}).status_code, 409)
        self.queue.assert_not_called()

    def test_problem_organization_contest_and_ranking_scopes(self):
        self.other.authors.add(self.editor.profile)
        self.attempt_for(self.other)
        contest = create_contest('private', is_visible=True, show_submission_list=False)
        create_contest_problem(contest, self.task)
        in_contest = self.attempt_for(self.task, contest_object=contest)
        path = reverse('contest_all_submissions', args=[contest.key]) + '?rejudge=all'
        self.assertEqual(self.client.get(path).status_code, 403)
        ranked = reverse('ranked_submissions', args=[self.task.code])
        self.assertEqual(self.client.get(ranked, {'rejudge': 'all'}).status_code, 403)
        routes = (
            (reverse('submission_list_organization', args=[self.club.slug]), {'organization_id': self.club.pk}),
            (reverse('user_submissions', args=[self.task.code, self.solver.username]), {}),
        )
        for url, scope in routes:
            review = url + '?rejudge=all'
            self.assertEqual(self.client.post(review, {'selection': self.token(review)}).status_code, 302)
            self.queue.assert_called_with(args=([self.attempt.pk], self.editor.pk), kwargs=scope, retry=False)
        self.club.members.remove(self.editor.profile)
        self.assertEqual(self.client.get(reverse('submission_list_organization', args=[self.club.slug]),
                                         {'rejudge': 'all'}).status_code, 403)
        contest.authors.add(self.editor.profile)
        self.assertEqual(self.client.post(path, {'selection': self.token(path)}).status_code, 302)
        self.queue.assert_called_with(args=([in_contest.pk], self.editor.pk),
                                      kwargs={'contest_id': contest.pk}, retry=False)

    def test_contest_start_is_visible_in_review_and_excludes_early_runs(self):
        contest = create_contest('round', is_visible=True, authors=['editor'])
        create_contest_problem(contest, self.task)
        early = self.attempt_for(self.task, contest_object=contest)
        eligible = self.attempt_for(self.task, contest_object=contest)
        Submission.objects.filter(pk=early.pk).update(date=contest.start_time - timedelta(seconds=1))
        path = reverse('contest_all_submissions', args=[contest.key]) + '?rejudge=all&since=start'
        response = self.client.get(path, HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(response, 'Since contest start')
        self.assertContains(response, 'href="/contest/round/submissions/?since=start"')
        self.assertEqual(self.client.get(path + '&since=start').status_code, 400)
        self.queue.assert_not_called()
        self.assertEqual(self.client.post(path, {'selection': self.token(path)}).status_code, 302)
        self.queue.assert_called_once_with(args=([eligible.pk], self.editor.pk),
                                           kwargs={'contest_id': contest.pk}, retry=False)

    def test_broker_failure_does_not_replay_an_uncertain_publish(self):
        token = self.token()
        self.queue.side_effect = OperationalError('unavailable')
        response = self.client.post(self.review, {'selection': token})
        self.assertNotContains(response, 'name="selection"', status_code=503)
        self.assertContains(response, 'role="alert"', status_code=503)
        self.assertEqual(self.client.post(self.review, {'selection': token}).status_code, 409)
        self.queue.assert_called_once()

    @patch.object(rejudge_submissions, 'update_state')
    @patch.object(Submission, 'judge', autospec=True, return_value=True)
    def test_worker_rechecks_eligibility_and_rejects_lost_permissions(self, judge, update_state):
        ids = [self.attempt.pk, self.attempt_for(self.other).pk, self.attempt_for(self.task, source=False).pk,
               self.attempt_for(self.task, locked_after=timezone.now()).pk, self.attempt_for(self.task, status='G').pk]
        self.assertEqual(rejudge_submissions.run(ids, self.editor.pk), 1)
        judge.assert_called_once_with(self.attempt, rejudge=True, batch_rejudge=True, rejudge_user=self.editor)
        self.editor.user_permissions.clear()
        with self.assertRaises(PermissionDenied):
            rejudge_submissions.run(ids, self.editor.pk)
        judge.assert_called_once()

    @patch.object(rejudge_submissions, 'update_state')
    def test_bridge_failure_stops_before_the_next_attempt(self, update_state):
        def failure(submission, **kwargs):
            submission.status = 'IE'
            return False

        ids = [self.attempt.pk, self.attempt_for(self.task).pk]
        with patch.object(Submission, 'judge', autospec=True, side_effect=failure) as judge:
            with self.assertRaises(RuntimeError):
                rejudge_submissions.run(ids, self.editor.pk)
            judge.assert_called_once()

    @patch.object(rejudge_submissions, 'update_state')
    @patch.object(Submission, 'judge', autospec=True, return_value=True)
    def test_worker_rechecks_contest_visibility_in_both_lists(self, judge, update_state):
        contest = create_contest('round', is_visible=True, authors=['editor'], show_submission_list=False)
        create_contest_problem(contest, self.task)
        attempt = self.attempt_for(self.task, contest_object=contest)
        review = reverse('contest_all_submissions', args=[contest.key]) + '?rejudge=all'
        self.assertEqual(self.client.post(review, {'selection': self.token(review)}).status_code, 302)
        task = self.queue.call_args.kwargs
        self.assertEqual(rejudge_submissions.run(*task['args'], **task['kwargs']), 1)
        judge.assert_called_once_with(attempt, rejudge=True, batch_rejudge=True, rejudge_user=self.editor)
        judge.reset_mock()
        contest.authors.clear()
        with self.assertRaises(PermissionDenied):
            rejudge_submissions.run(*task['args'], **task['kwargs'])
        self.assertEqual(rejudge_submissions.run([attempt.pk, self.attempt.pk], self.editor.pk), 1)
        judge.assert_called_once_with(self.attempt, rejudge=True, batch_rejudge=True, rejudge_user=self.editor)

    @patch.object(rejudge_submissions, 'update_state')
    @patch.object(Submission, 'judge', autospec=True, return_value=True)
    def test_worker_rechecks_organization_membership_and_problem_assignment(self, judge, update_state):
        review = reverse('submission_list_organization', args=[self.club.slug]) + '?rejudge=all'
        self.assertEqual(self.client.post(review, {'selection': self.token(review)}).status_code, 302)
        task = self.queue.call_args.kwargs
        self.task.organizations.clear()
        self.assertEqual(rejudge_submissions.run(*task['args'], **task['kwargs']), 0)
        self.task.organizations.add(self.club)
        self.editor.profile.organizations.clear()
        with self.assertRaises(PermissionDenied):
            rejudge_submissions.run(*task['args'], **task['kwargs'])
        judge.assert_not_called()

    @patch.object(rejudge_submissions, 'update_state')
    @patch.object(Submission, 'judge', autospec=True, return_value=True)
    def test_member_filter_is_distinct_from_organization_problem_scope(self, judge, update_state):
        self.club.is_unlisted = True
        self.club.save(update_fields=['is_unlisted'])
        self.solver.profile.organizations.add(self.club)
        self.task.organizations.clear()
        review = self.review + '&organization=%d' % self.club.pk
        self.assertEqual(self.client.post(review, {'selection': self.token(review)}).status_code, 302)
        task = self.queue.call_args.kwargs
        self.assertEqual(task['kwargs'], {'member_organization_id': self.club.pk})
        self.assertEqual(rejudge_submissions.run(*task['args'], **task['kwargs']), 1)
        self.solver.profile.organizations.clear()
        self.assertEqual(rejudge_submissions.run(*task['args'], **task['kwargs']), 0)
        self.editor.profile.organizations.clear()
        with self.assertRaises(PermissionDenied):
            rejudge_submissions.run(*task['args'], **task['kwargs'])
        judge.assert_called_once()

    @patch.object(rejudge_submissions, 'update_state')
    def test_worker_rechecks_scope_after_first_batch(self, update_state):
        def revoke_access(submission, **kwargs):
            self.editor.profile.organizations.clear()
            return True

        second = self.attempt_for(self.task)
        # Only two rows need to exist. Missing IDs still advance the worker's batch boundary.
        ids = [self.attempt.pk] + list(range(second.pk + 1, second.pk + 200)) + [second.pk]
        with patch.object(Submission, 'judge', autospec=True, side_effect=revoke_access) as judge:
            with self.assertRaises(PermissionDenied):
                rejudge_submissions.run(ids, self.editor.pk, organization_id=self.club.pk)
            judge.assert_called_once_with(self.attempt, rejudge=True, batch_rejudge=True, rejudge_user=self.editor)
