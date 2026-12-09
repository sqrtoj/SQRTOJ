import json
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from kombu.exceptions import OperationalError

from judge.bridge.judge_list import JudgeList
from judge.models import ContestSubmission, Language, Submission, SubmissionSource
from judge.models.problem import ProblemTestcaseResultAccess
from judge.models.tests.util import CommonDataMixin, create_contest, create_contest_participation, \
    create_contest_problem, create_problem, create_user


@override_settings(COMPRESS_ENABLED=False, LANGUAGE_CODE='en')
class PersonalComparisonHistoryTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.learner = create_user('history-learner')
        cls.other = create_user('other-learner')
        cls.problem = create_problem('history', is_public=True)
        cls.language = Language.get_python3()
        cls.url = reverse('user_submissions', args=[cls.problem.code, cls.learner.username])

    def setUp(self):
        self.client.force_login(self.learner)

    def attempt(self, result='WA', source='sample code', **kwargs):
        fields = {'problem': self.problem, 'user': self.learner.profile, 'language': self.language}
        fields.update(kwargs)
        submission = Submission.objects.create(result=result, status='D', **fields)
        if source is not None:
            SubmissionSource.objects.create(submission=submission, source=source)
        return submission

    def test_selection_survives_pagination_and_filter_changes(self):
        old = self.attempt()
        for _attempt in range(49):
            self.attempt()
        latest = self.attempt(result='AC')
        # Same timestamp, then a higher-id import with an earlier submission date.
        Submission.objects.filter(pk=latest.pk).update(date=old.date)
        page = self.client.get(self.url, {'compare': latest.pk})
        self.assertContains(page, '2?compare=%s' % latest.pk)
        self.assertNotContains(page, 'Compare with #%s' % latest.pk)
        diff = reverse('diff_submissions')
        expected = f'{diff}?first_id={old.pk}&amp;second_id={latest.pk}'
        page_two = self.client.get(self.url + '2', {'compare': latest.pk})
        self.assertContains(page_two, expected)
        filtered = self.client.get(self.url, {'status': ['WA', 'TLE'], 'compare': latest.pk})
        self.assertContains(filtered, expected)
        self.assertContains(filtered, f'name="compare" value="{latest.pk}"')
        self.assertContains(filtered, 'status=WA&amp;status=TLE&amp;compare=')
        self.assertNotContains(filtered, 'sample code')
        Submission.objects.filter(pk=latest.pk).update(date=old.date - timezone.timedelta(days=1))
        filtered = self.client.get(self.url, {'status': 'AC', 'compare': old.pk})
        self.assertContains(filtered, f'{diff}?first_id={latest.pk}&amp;second_id={old.pk}')

    @override_settings(CACHES={'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'history-picker-eligibility',
    }})
    def test_unavailable_sources_and_selection_scope(self):
        own = self.attempt()
        upload = self.attempt(language=Language.objects.create(key='FILE', file_only=True))
        missing = self.attempt(source=None)
        other = self.attempt(user=self.other.profile)
        unrelated = self.attempt(problem=create_problem('another-history', is_public=True))
        picker = self.client.get(self.url, {'compare': ''})
        self.assertEqual([item.pk for item in picker.context_data['submissions']], [own.pk])
        for anchor in [upload.pk, missing.pk, other.pk, unrelated.pk, 'not-an-id', '9' * 30]:
            response = self.client.get(self.url, {'compare': anchor})
            self.assertContains(response, 'That submission is unavailable here.')
            self.assertIsNone(response.context_data['comparison_anchor'])
        self.assertEqual(self.client.get(self.url, {'results': '', 'compare': ''}).json()['total'], 1)
        self.assertEqual(self.client.get(self.url, {'results': ''}).json()['total'], 3)
        self.assertContains(self.client.get(self.url, {'status': 'AC', 'compare': own.pk}),
                            'No submissions with source code match these filters.')
        for viewer in (self.other, None):
            if viewer:
                self.client.force_login(viewer)
            else:
                self.client.logout()
            self.assertNotContains(self.client.get(self.url, {'compare': own.pk}), 'comparison-attempts')

    def test_active_contest_picker_scopes_both_choices(self):
        practice = self.attempt()
        contest = create_contest('history-contest', is_visible=True)
        create_contest_problem(contest=contest, problem=self.problem)
        profile = self.learner.profile
        profile.current_contest = create_contest_participation(contest=contest, user=profile)
        profile.save(update_fields=['current_contest'])
        attempt = self.attempt(contest_object=contest)
        response = self.client.get(self.url, {'compare': practice.pk})
        self.assertContains(response, 'That submission is unavailable here.')
        self.assertEqual([item.pk for item in response.context_data['submissions']], [attempt.pk])
        selected = self.client.get(self.url, {'compare': attempt.pk})
        self.assertEqual(selected.context_data['comparison_anchor'].pk, attempt.pk)


class SubmissionTestCase(CommonDataMixin, TestCase):
    @classmethod
    def setUpTestData(self):
        super().setUpTestData()

        self.users.update({
            'staff_submission_view_all': create_user(
                username='staff_submission_view_all',
                is_staff=True,
                user_permissions=('view_all_submission',),
            ),
        })

        self.basic_submission = Submission.objects.create(
            user=self.users['normal'].profile,
            problem=create_problem(code='basic'),
            language=Language.get_python3(),
            result='AC',
            status='D',
            case_points=99,
            case_total=100,
            memory=20,
            locked_after=None,
        )

        self.full_ac_submission = Submission.objects.create(
            user=self.users['normal'].profile,
            problem=create_problem(code='full_ac'),
            language=Language.get_python3(),
            result='AC',
            status='D',
            case_points=1,
            case_total=1,
        )
        self.full_ac_submission_source = SubmissionSource.objects.create(
            submission=self.full_ac_submission,
            source='',
        )

        self.locked_submission = Submission.objects.create(
            user=self.users['normal'].profile,
            problem=create_problem(code='locked'),
            language=Language.get_python3(),
            result='WA',
            status='D',
            case_points=1,
            case_total=1,
            locked_after=timezone.now() - timezone.timedelta(days=100),
        )

        self.future_locked_submission = Submission.objects.create(
            user=self.users['normal'].profile,
            problem=create_problem(code='future_locked'),
            language=Language.get_python3(),
            result='WA',
            status='D',
            case_points=1,
            case_total=1,
            locked_after=timezone.now() + timezone.timedelta(days=100),
        )

        self.ie_submission = Submission.objects.create(
            user=self.users['superuser'].profile,
            problem=create_problem(
                code='ie',
                is_public=True,
            ),
            language=Language.get_python3(),
            result='IE',
            status='IE',
            memory=None,
        )

        # jump down the rabbit hole to attach a contest submission
        problem = create_problem(code='queued')
        contest = create_contest(key='queued')
        self.queued_submission = Submission.objects.create(
            user=self.users['superuser'].profile,
            problem=problem,
            language=Language.get_python3(),
            contest_object=contest,
            case_points=50,
            case_total=100,
        )
        self.queued_contest_submission = ContestSubmission.objects.create(
            submission=self.queued_submission,
            problem=create_contest_problem(problem=problem, contest=contest, partial=False),
            participation=create_contest_participation(contest=contest, user='superuser'),
        )

    def test_statistics_date_validation(self):
        self.client.force_login(self.users['superuser'])
        for start, end, offset in (
            ('2024-02-30T12:00:00Z', '2024-03-01T12:00:00Z', '0'),
            ('2024-02-01T12:00:00Z', '2024-02-30T12:00:00Z', '0'),
            ('9999-12-31T23:00:00Z', '9999-12-31T23:00:00Z', '120'),
            ('0001-01-01T00:00:00+01:00', '0001-01-01T01:00:00Z', '0'),
        ):
            with self.subTest(start=start, end=end, offset=offset):
                response = self.client.post('/stats/data/all/', {
                    'start_date': start, 'end_date': end, 'utc_offset': offset,
                })
                self.assertEqual(response.status_code, 400)

        response = self.client.post('/stats/data/all/', {
            'start_date': '2024-02-29T23:30:00-02:00',
            'end_date': '2024-03-01T01:30:00Z',
            'utc_offset': '0',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['by_day']['labels'], ['2024-03-01'])

    @override_settings(COMPRESS_ENABLED=False, LANGUAGE_CODE='en')
    def test_source_comparison_data_and_identical_state(self):
        self.client.force_login(self.users['normal'])
        source = 'print("<tag> & value")\n'
        SubmissionSource.objects.create(submission=self.basic_submission, source=source)
        url = reverse('diff_submissions')
        params = {'first_id': self.basic_submission.pk, 'second_id': self.full_ac_submission.pk}
        response = self.client.get(url, params)
        self.assertContains(response, 'id="comparison-layout"')
        html = response.content.decode()
        data = html.split('id="comparison-sources">')[1].split('</script>')[0]
        self.assertEqual(json.loads(data), [source, ''])
        self.assertNotIn('<tag>', data)
        self.assertNotIn('print(', html.replace(data, ''))

        self.full_ac_submission_source.source = source
        self.full_ac_submission_source.save()
        response = self.client.get(url, params)
        self.assertContains(response, 'These submissions have identical source code.')
        self.assertNotContains(response, 'id="comparison-sources"')

    def test_source_comparison_checks_both_submissions(self):
        self.client.force_login(self.users['normal'])
        url = reverse('diff_submissions')
        allowed = self.full_ac_submission.pk
        SubmissionSource.objects.create(submission=self.ie_submission, source='private')
        for first, second in [(allowed, self.ie_submission.pk), (self.ie_submission.pk, allowed)]:
            self.assertEqual(self.client.get(url, {'first_id': first, 'second_id': second}).status_code, 403)
        self.assertEqual(self.client.get(url, {
            'first_id': allowed, 'second_id': self.basic_submission.pk,
        }).status_code, 404)
        self.basic_submission.language.file_only = True
        self.basic_submission.language.save()
        self.assertEqual(self.client.get(url, {'first_id': allowed, 'second_id': allowed}).status_code, 404)

    @override_settings(COMPRESS_ENABLED=False, LANGUAGE_CODE='en')
    def test_compare_previous_attempt_from_status_and_source(self):
        first = self.full_ac_submission
        problem = first.problem
        learner = self.users['normal']
        self.client.force_login(learner)
        contest = create_contest('source-review')
        create_contest_problem(contest=contest, problem=problem)
        learner.profile.current_contest = create_contest_participation(contest=contest, user=learner.profile)
        learner.profile.save(update_fields=['current_contest'])
        language = first.language
        file_language = Language.objects.create(key='ARCHIVE', file_only=True)
        for user, item, lang, has_code in [
            (learner.profile, problem, file_language, True),
            (learner.profile, self.basic_submission.problem, language, True),
            (self.users['superuser'].profile, problem, language, True),
            (learner.profile, problem, language, False),
        ]:
            attempt = Submission.objects.create(user=user, problem=item, language=lang)
            Submission.objects.filter(pk=attempt.pk).update(date=first.date)
            if has_code:
                SubmissionSource.objects.create(submission=attempt, source='skipped')
        current = Submission.objects.create(user=learner.profile, problem=problem, language=language)
        SubmissionSource.objects.create(submission=current, source='print(1)')
        imported = Submission.objects.create(user=learner.profile, problem=problem, language=language)
        SubmissionSource.objects.create(submission=imported, source='print(0)')

        # Same-time attempts are ordered by id. A later import can have an earlier submission date.
        Submission.objects.filter(pk=current.pk).update(date=first.date)
        Submission.objects.filter(pk=imported.pk).update(date=first.date - timezone.timedelta(days=1))
        expected = '%s?first_id=%d&amp;second_id=%d' % (reverse('diff_submissions'), first.pk, current.pk)
        for route in ('submission_status', 'submission_source'):
            url = reverse(route, args=[current.pk])
            self.assertContains(self.client.get(url), expected)
            self.assertNotContains(self.client.get(reverse(route, args=[imported.pk])), 'Compare with previous')
        self.client.force_login(self.users['superuser'])
        source_page = self.client.get(reverse('submission_source', args=[current.pk]))
        self.assertNotContains(source_page, 'Compare with previous')

    @override_settings(COMPRESS_ENABLED=False, LANGUAGE_CODE='en')
    def test_unavailable_and_file_only_source_actions(self):
        missing = self.basic_submission
        self.client.force_login(self.users['normal'])
        response = self.client.get(missing.get_absolute_url())
        self.assertContains(response, 'Source code is unavailable for this submission.')
        self.assertNotContains(response, reverse('submission_source', args=[missing.pk]))
        for route in ('submission_source', 'submission_source_raw'):
            self.assertEqual(self.client.get(reverse(route, args=[missing.pk])).status_code, 404)
        submission = self.full_ac_submission
        submission.language.file_only = True
        submission.language.save()
        response = self.client.get(submission.get_absolute_url())
        self.assertContains(response, reverse('submission_source_download', args=[submission.pk]))
        self.assertNotContains(response, 'Compare with previous')

    def test_basic_submission(self):
        self.assertEqual(self.basic_submission.result_class, '_AC')
        self.assertEqual(self.basic_submission.memory_bytes, 20 * 1024)
        self.assertEqual(self.basic_submission.short_status, _('AC'))
        self.assertEqual(self.basic_submission.long_status, _('Accepted'))
        self.assertTrue(self.basic_submission.is_graded)
        self.assertIsNone(self.basic_submission.contest_key)
        self.assertIsNone(self.basic_submission.contest_or_none)
        self.assertEqual(len(self.basic_submission.id_secret), 24)
        self.assertFalse(self.basic_submission.is_locked)

    def get_case_results(self, submission):
        from django.urls import reverse

        return self.client.get(reverse('submission_testcases_query'), {'id': submission.pk})

    def test_review_cases_respect_scores_and_visibility(self):
        submission = self.basic_submission
        self.client.force_login(self.users['normal'])
        for number, (status, points) in enumerate([('SC', None), ('AC', 1), ('AC', 0.5), ('WA', 0)], 1):
            submission.test_cases.create(case=number, batch=1 if number < 3 else 2, status=status,
                                         points=points, total=1, time=0, memory=0)
        first = submission.test_cases.get(case=3)
        response = self.get_case_results(submission)
        self.assertEqual(response.context_data['first_review_case'], first)
        self.assertContains(response, f'class="case-review-jump" href="#{first.pk}"')
        self.assertContains(response, 'class="case-row needs-review', count=2)
        self.assertContains(response, 'class="case-group no-review-cases"', count=1)
        for mode in (ProblemTestcaseResultAccess.ONLY_BATCH_RESULT, ProblemTestcaseResultAccess.ONLY_SUBMISSION_RESULT):
            submission.problem.testcase_result_visibility_mode = mode
            submission.problem.save()
            response = self.get_case_results(submission)
            self.assertNotContains(response, 'case-review-only')
            self.assertNotContains(response, f'href="#{first.pk}"')

    def test_review_filter_requires_a_completed_submission_with_review_cases(self):
        submission = self.basic_submission
        case = submission.test_cases.create(case=1, status='AC', points=None, total=None, time=0, memory=0)
        self.client.force_login(self.users['normal'])
        self.assertNotContains(self.get_case_results(submission), 'case-review-only')
        case.status = 'WA'
        case.save()
        submission.status = 'G'
        submission.save()
        self.assertNotContains(self.get_case_results(submission), 'case-review-only')

    def test_full_ac_submission(self):
        self.assertEqual(self.full_ac_submission.result_class, 'AC')
        self.assertEqual(self.full_ac_submission.short_status, 'AC')

        self.assertEqual(
            str(self.full_ac_submission_source),
            _('Source of %(submission)s') % {'submission': self.full_ac_submission},
        )

    def test_submission_lock(self):
        self.assertTrue(self.locked_submission.is_locked)
        self.assertFalse(self.future_locked_submission.is_locked)

    def test_ie_submission(self):
        self.assertEqual(self.ie_submission.result_class, 'IE')
        self.assertEqual(self.ie_submission.memory_bytes, 0)
        self.assertTrue(self.basic_submission.is_graded)

        self.ie_submission.update_contest()

    def test_queue_histogram_boundaries(self):
        self.client.force_login(self.users['superuser'])
        start = timezone.now().replace(microsecond=0)
        sample = self.basic_submission
        for microseconds in (-1, 0, 1, 1000000, 1000001, 600000000, 600000001):
            entry = Submission.objects.create(user=sample.user, problem=sample.problem, language=sample.language)
            Submission.objects.filter(pk=entry.pk).update(
                date=start, judged_date=start + timezone.timedelta(microseconds=microseconds),
            )
        Submission.objects.filter(pk=sample.pk).update(date=start, judged_date=start, rejudged_date=start)
        response = self.client.post('/stats/data/all/', {
            'start_date': start.isoformat(), 'end_date': start.isoformat(), 'utc_offset': '0',
        })
        self.assertEqual(response.status_code, 200)
        counts = response.json()['queue_time']['datasets'][0]['data']
        self.assertEqual(counts, [3, 1, 0, 0, 0, 0, 0, 0, 1, 1])

    def test_queued_submission(self):
        self.assertIsNone(self.queued_submission.result_class)
        self.assertEqual(self.queued_submission.memory_bytes, 0)
        self.assertEqual(self.queued_submission.short_status, 'QU')
        self.assertEqual(self.queued_submission.long_status, _('Queued'))
        self.assertFalse(self.queued_submission.is_graded)

        self.assertEqual(self.queued_submission.contest_key, 'queued')
        self.assertIsNotNone(self.queued_submission.contest_or_none)
        self.queued_contest_submission.points = -1000
        self.queued_submission.update_contest()
        self.assertEqual(self.queued_contest_submission.points, 0)

    def test_basic_submission_methods(self):
        data = {
            'superuser': {
                'can_see_detail': self.assertTrue,
            },
            'staff_problem_edit_own': {
                'can_see_detail': self.assertFalse,
            },
            'staff_problem_edit_all': {
                'can_see_detail': self.assertTrue,
            },
            'staff_problem_edit_public': {
                'can_see_detail': self.assertFalse,
            },
            'staff_problem_see_organization': {
                'can_see_detail': self.assertFalse,
            },
            'staff_submission_view_all': {
                'can_see_detail': self.assertTrue,
            },
            'normal': {
                'can_see_detail': self.assertTrue,
            },
            'anonymous': {
                'can_see_detail': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.basic_submission, data)

    def test_ie_submission_methods(self):
        data = {
            'staff_problem_edit_own': {
                'can_see_detail': self.assertFalse,
            },
            'staff_problem_edit_all': {
                'can_see_detail': self.assertTrue,
            },
            'staff_problem_edit_public': {
                'can_see_detail': self.assertTrue,
            },
            'staff_submission_view_all': {
                'can_see_detail': self.assertTrue,
            },
            'normal': {
                'can_see_detail': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.ie_submission, data)


class GradingTests(SimpleTestCase):
    def test_queue_alert_failure_preserves_admission(self):
        queue = JudgeList()
        with self.settings(VNOJ_LONG_QUEUE_ALERT_THRESHOLD=1), \
                patch('judge.bridge.judge_list.on_long_queue.delay', side_effect=OperationalError('offline')) as alert:
            with self.assertLogs('judge.bridge', level='ERROR'):
                queue.judge(1, 'sum', 'PY3', 'source', None, 0)
            queue.judge(1, 'sum', 'PY3', 'source', None, 0)
            alert.assert_called_once_with()
        self.assertEqual(list(queue.node_map), [1])
        self.assertEqual(queue.queue.size, queue.priorities + 1)

    def test_fractional_rescore(self):
        submission = Submission(case_points=1, case_total=3)
        self.assertEqual(submission.calculate_problem_points(Mock(partial=True, points=100)), 33.333)
        self.assertEqual(submission.calculate_problem_points(Mock(partial=False, points=100)), 0)
        submission.case_total = 0
        self.assertEqual(submission.calculate_problem_points(Mock(partial=True, points=100)), 0)

    def test_missing_submission_releases_judge_for_next_queued_item(self):
        queue = JudgeList()
        worker = Mock(tier=1, is_disabled=False, working=False)
        worker.submit.side_effect = [False, True]
        for submission_id in (1, 2):
            queue.judge(submission_id, 'sum', 'PY3', 'source', None, 0)

        queue.register(worker)

        self.assertEqual(queue.submission_map, {2: worker})
        self.assertFalse(queue.node_map)
        worker.release_failed_assignment.assert_not_called()

    def test_dispatch_retries_on_other_judge(self):
        queue = JudgeList()
        first, second = Mock(), Mock()
        for load, judge in enumerate((first, second)):
            judge.tier = 1
            judge.load = load
            judge.working = judge.is_disabled = False
            judge.can_judge.return_value = True
        queue.judges.update((first, second))
        queue.min_tier = 1
        first.submit.side_effect = OSError('disconnected')
        with self.assertLogs('judge.bridge', level='ERROR'):
            queue.judge(1, 'sum', 'PY3', 'source', None, 0)
        second.submit.assert_called_once_with(1, 'sum', 'PY3', 'source')
        self.assertIs(queue.submission_map[1], second)
        self.assertNotIn(1, queue.node_map)
