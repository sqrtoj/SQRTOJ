import json

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from judge.models import ContestSubmission, Language, Submission, SubmissionSource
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
