from django.test import TestCase
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from judge.models import ContestSubmission, Language, Submission, SubmissionSource
from judge.models.problem import ProblemTestcaseResultAccess
from judge.models.tests.util import CommonDataMixin, create_contest, create_contest_participation, \
    create_contest_problem, create_problem, create_user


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
