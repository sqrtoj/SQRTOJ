from django.core.exceptions import ValidationError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from judge.models import ContestParticipation, Language, LanguageLimit, Problem, SavedProblem, Submission
from judge.models.problem import ProblemTestcaseAccess, disallowed_characters_validator
from judge.models.tests.util import CommonDataMixin, create_contest, create_contest_participation, \
    create_contest_problem, create_organization, create_problem, create_problem_type, create_solution, \
    create_user


class ProblemTestCase(CommonDataMixin, TestCase):
    @classmethod
    def setUpTestData(self):
        super().setUpTestData()
        _now = timezone.now()

        self.users.update({
            'staff_problem_edit_only_all': create_user(
                username='staff_problem_edit_only_all',
                is_staff=True,
                user_permissions=('edit_all_problem',),
            ),
            'normal_in_contest': create_user(
                username='normal_in_contest',
            ),
        })

        self.users.update({
            'suggester': create_user(
                username='suggester',
                user_permissions=('edit_own_problem', 'suggest_new_problem', 'rejudge_submission'),
            ),
        })

        create_problem_type(name='type')

        self.basic_problem = create_problem(
            code='basic',
            allowed_languages=Language.objects.values_list('key', flat=True),
            types=('type',),
            authors=('normal',),
            testers=('staff_problem_edit_public',),
        )

        self.testcase_allow_all = create_problem(
            code='allow_all',
            allowed_languages=Language.objects.values_list('key', flat=True),
            types=('type',),
            authors=('superuser',),
            is_public=True,
            testcase_visibility_mode=ProblemTestcaseAccess.ALWAYS,
        )

        self.testcase_allow_out_contest = create_problem(
            code='allow_out_contest',
            allowed_languages=Language.objects.values_list('key', flat=True),
            types=('type',),
            authors=('superuser',),
            is_public=True,
            testcase_visibility_mode=ProblemTestcaseAccess.OUT_CONTEST,
        )

        self.basic_contest = create_contest(
            key='basic',
            start_time=_now - timezone.timedelta(days=1),
            end_time=_now + timezone.timedelta(days=100),
            authors=('superuser', ),
        )

        create_contest_problem(
            problem=self.testcase_allow_out_contest,
            contest=self.basic_contest,
        )

        for user in (
            'normal_in_contest', 'superuser', 'staff_problem_edit_own',
                'staff_problem_see_all', 'staff_problem_edit_all'):
            self.users[user].profile.current_contest = create_contest_participation(
                contest='basic',
                user=user,
                real_start=_now - timezone.timedelta(hours=1),
                virtual=ContestParticipation.LIVE,
            )
            self.users[user].profile.save()

        limits = []
        for lang in Language.objects.filter(common_name=Language.get_python3().common_name):
            limits.append(
                LanguageLimit(
                    problem=self.basic_problem,
                    language=lang,
                    time_limit=100,
                    memory_limit=131072,
                ),
            )
        LanguageLimit.objects.bulk_create(limits)

        self.organization_private_problem = create_problem(
            code='organization_private',
            time_limit=2,
            is_public=True,
            is_organization_private=True,
            curators=('staff_problem_edit_own', 'staff_problem_edit_own_no_staff'),
        )

        self.problem_organization = create_organization(
            name='problem organization',
            admins=('normal', 'staff_problem_edit_public'),
        )
        self.organization_admin_private_problem = create_problem(
            code='org_admin_private',
            is_organization_private=True,
            organizations=('problem organization',),
        )
        self.organization_admin_problem = create_problem(
            code='organization_admin',
            organizations=('problem organization',),
        )

        self.suggesting_problem = create_problem(
            code='suggesting',
            suggester=self.users['suggester'].profile,
        )

    def test_basic_problem(self):
        self.assertEqual(str(self.basic_problem), self.basic_problem.name)
        self.assertCountEqual(
            self.basic_problem.languages_list(),
            set(Language.objects.values_list('common_name', flat=True)),
        )
        self.basic_problem.user_count = -1000
        self.basic_problem.ac_rate = -1000
        self.basic_problem.update_stats()
        self.assertEqual(self.basic_problem.user_count, 0)
        self.assertEqual(self.basic_problem.ac_rate, 0)

        self.assertListEqual(list(self.basic_problem.author_ids), [self.users['normal'].profile.id])
        self.assertListEqual(list(self.basic_problem.editor_ids), [self.users['normal'].profile.id])
        self.assertListEqual(list(self.basic_problem.tester_ids), [self.users['staff_problem_edit_public'].profile.id])
        self.assertListEqual(list(self.basic_problem.usable_languages), [])
        self.assertListEqual(self.basic_problem.types_list, ['type'])
        self.assertSetEqual(self.basic_problem.usable_common_names, set())

        self.assertEqual(self.basic_problem.translated_name('ABCDEFGHIJK'), self.basic_problem.name)

        self.assertFalse(self.basic_problem.clarifications.exists())

    def test_basic_problem_language_limits(self):
        for common_name, memory_limit in self.basic_problem.language_memory_limit:
            self.assertEqual(memory_limit, 131072)
        for common_name, time_limit in self.basic_problem.language_time_limit:
            self.assertEqual(time_limit, 100)

    def test_basic_problem_methods(self):
        self.assertTrue(self.basic_problem.is_editor(self.users['normal'].profile))

        data = {
            'superuser': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
            },
            'staff_problem_edit_own': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'staff_problem_see_all': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
            },
            'staff_problem_edit_all': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
            },
            'staff_problem_edit_public': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
            },
            'staff_problem_see_organization': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'normal': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
            },
            'anonymous': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.basic_problem, data)

    def test_testcase_visible(self):
        data_basic = {
            'superuser': {
                'is_testcase_accessible_by': self.assertTrue,
            },
            'staff_problem_edit_own': {
                'is_testcase_accessible_by': self.assertFalse,
            },
            'staff_problem_see_all': {
                'is_testcase_accessible_by': self.assertFalse,
            },
            'staff_problem_edit_all': {
                'is_testcase_accessible_by': self.assertTrue,
            },
            'normal': {
                'is_testcase_accessible_by': self.assertFalse,
            },
            'anonymous': {
                'is_testcase_accessible_by': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.basic_problem, data_basic)

        data_all = {
            'superuser': {
                'is_testcase_accessible_by': self.assertTrue,
            },
            'staff_problem_edit_own': {
                'is_testcase_accessible_by': self.assertTrue,
            },
            'staff_problem_see_all': {
                'is_testcase_accessible_by': self.assertTrue,
            },
            'staff_problem_edit_all': {
                'is_testcase_accessible_by': self.assertTrue,
            },
            'normal': {
                'is_testcase_accessible_by': self.assertTrue,
            },
            'anonymous': {
                'is_testcase_accessible_by': self.assertTrue,
            },
        }
        self._test_object_methods_with_users(self.testcase_allow_all, data_all)

        data_out_contest = {
            'superuser': {
                'is_testcase_accessible_by': self.assertTrue,
            },
            'staff_problem_edit_own': {
                'is_testcase_accessible_by': self.assertFalse,
            },
            'staff_problem_see_all': {
                'is_testcase_accessible_by': self.assertFalse,
            },
            'staff_problem_edit_all': {
                'is_testcase_accessible_by': self.assertTrue,
            },
            'normal': {
                'is_testcase_accessible_by': self.assertTrue,
            },
            'normal_in_contest': {
                'is_testcase_accessible_by': self.assertFalse,
            },
            'anonymous': {
                'is_testcase_accessible_by': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.testcase_allow_out_contest, data_out_contest)

    def test_organization_private_problem_methods(self):
        self.assertFalse(self.organization_private_problem.is_accessible_by(self.users['normal']))
        self.users['normal'].profile.organizations.add(self.organizations['open'])
        self.assertFalse(self.organization_private_problem.is_accessible_by(self.users['normal']))
        self.organization_private_problem.organizations.add(self.organizations['open'])

        data = {
            'staff_problem_edit_own': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
                'is_subs_manageable_by': self.assertTrue,
            },
            'staff_problem_see_all': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_subs_manageable_by': self.assertFalse,
            },
            'staff_problem_edit_all': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
            },
            'staff_problem_edit_public': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
            },
            'staff_problem_see_organization': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
            },
            'staff_problem_edit_all_with_rejudge': {
                'is_editable_by': self.assertTrue,
                'is_subs_manageable_by': self.assertTrue,
            },
            'staff_problem_edit_own_no_staff': {
                'is_editable_by': self.assertTrue,
                'is_subs_manageable_by': self.assertFalse,
            },
            'normal': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
            },
            'anonymous': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.organization_private_problem, data)

    def test_organization_admin_private_problem_methods(self):
        data = {
            'staff_problem_edit_own': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
                'is_subs_manageable_by': self.assertFalse,
            },
            'staff_problem_see_all': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
                'is_subs_manageable_by': self.assertFalse,
            },
            'staff_problem_edit_all': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
            },
            'staff_problem_edit_public': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'staff_problem_see_organization': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'staff_organization_admin': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'normal': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'anonymous': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.organization_admin_private_problem, data)

    def test_organization_admin_problem_methods(self):
        data = {
            'staff_problem_edit_all': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
            },
            'staff_problem_edit_public': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'staff_organization_admin': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'normal': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'anonymous': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.organization_admin_problem, data)

    def test_suggesting_problem_methods(self):
        data = {
            'superuser': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
            },
            'staff_problem_edit_own': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'staff_problem_see_all': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertFalse,
            },
            'staff_problem_edit_all': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
            },
            'staff_problem_edit_public': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'staff_organization_admin': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'staff_problem_see_organization': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'normal': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'anonymous': {
                'is_accessible_by': self.assertFalse,
                'is_editable_by': self.assertFalse,
            },
            'suggester': {
                'is_accessible_by': self.assertTrue,
                'is_editable_by': self.assertTrue,
                'is_rejudgeable_by': self.assertTrue,
            },
        }
        self._test_object_methods_with_users(self.suggesting_problem, data)

    def test_problems_list(self):
        for name, user in self.users.items():
            with self.subTest(user=name):
                with self.subTest(list='accessible problems'):
                    # We only care about consistency between Problem.is_accessible_by and Problem.get_visible_problems
                    problem_codes = []
                    for problem in Problem.objects.prefetch_related('authors', 'curators', 'testers', 'organizations'):
                        if problem.is_accessible_by(user):
                            problem_codes.append(problem.code)

                    self.assertCountEqual(
                        Problem.get_visible_problems(user).distinct().values_list('code', flat=True),
                        problem_codes,
                    )

                with self.subTest(list='editable problems'):
                    # We only care about consistency between Problem.is_editable_by and Problem.get_editable_problems
                    problem_codes = []
                    for problem in Problem.objects.prefetch_related('authors', 'curators'):
                        if problem.is_editable_by(user):
                            problem_codes.append(problem.code)

                    self.assertCountEqual(
                        Problem.get_editable_problems(user).distinct().values_list('code', flat=True),
                        problem_codes,
                    )


@override_settings(LANGUAGE_CODE='en-US', LANGUAGES=(('en', 'English'),))
class SolutionTestCase(CommonDataMixin, TestCase):
    @classmethod
    def setUpTestData(self):
        super().setUpTestData()
        self.users.update({
            'staff_solution_see_all': create_user(
                username='staff_solution_see_all',
                user_permissions=('see_private_solution',),
            ),
        })

        _now = timezone.now()

        self.basic_solution = create_solution(problem='basic')

        self.private_solution = create_solution(
            problem='private',
            is_public=False,
            publish_on=_now - timezone.timedelta(days=100),
        )

        self.unpublished_problem = create_problem(
            code='unpublished',
            name='Unpublished',
            authors=('staff_problem_edit_own',),
        )
        self.unpublished_solution = create_solution(
            problem=self.unpublished_problem,
            is_public=False,
            publish_on=_now + timezone.timedelta(days=100),
            authors=('normal',),
        )

    def test_unpublished_solution(self):
        self.assertEqual(str(self.unpublished_solution), 'Editorial for Unpublished')

    def test_basic_solution_methods(self):
        data = {
            'superuser': {
                'is_accessible_by': self.assertTrue,
            },
            'staff_solution_see_all': {
                'is_accessible_by': self.assertTrue,
            },
            'normal': {
                'is_accessible_by': self.assertTrue,
            },
            'anonymous': {
                'is_accessible_by': self.assertTrue,
            },
        }
        self._test_object_methods_with_users(self.basic_solution, data)

    def test_private_solution_methods(self):
        data = {
            'superuser': {
                'is_accessible_by': self.assertTrue,
            },
            'staff_solution_see_all': {
                'is_accessible_by': self.assertTrue,
            },
            'staff_problem_edit_own': {
                'is_accessible_by': self.assertFalse,
            },
            'staff_problem_see_all': {
                'is_accessible_by': self.assertFalse,
            },
            'staff_problem_edit_all': {
                'is_accessible_by': self.assertTrue,
            },
            'staff_problem_edit_public': {
                'is_accessible_by': self.assertFalse,
            },
            'normal': {
                'is_accessible_by': self.assertFalse,
            },
            'anonymous': {
                'is_accessible_by': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.private_solution, data)

    def test_unpublished_solution_methods(self):
        data = {
            'staff_solution_see_all': {
                'is_accessible_by': self.assertTrue,
            },
            'staff_problem_edit_own': {
                'is_accessible_by': self.assertTrue,
            },
            'staff_problem_edit_all': {
                'is_accessible_by': self.assertTrue,
            },
            'staff_problem_edit_public': {
                'is_accessible_by': self.assertFalse,
            },
            'normal': {
                'is_accessible_by': self.assertFalse,
            },
            'anonymous': {
                'is_accessible_by': self.assertFalse,
            },
        }
        self._test_object_methods_with_users(self.unpublished_solution, data)


class DisallowedCharactersValidatorTestCase(SimpleTestCase):
    def test_valid(self):
        with self.settings(DMOJ_PROBLEM_STATEMENT_DISALLOWED_CHARACTERS={'“', '”', '‘', '’'}):
            self.assertIsNone(disallowed_characters_validator(''))
            self.assertIsNone(disallowed_characters_validator('"\'string\''))

        with self.settings(DMOJ_PROBLEM_STATEMENT_DISALLOWED_CHARACTERS=set()):
            self.assertIsNone(disallowed_characters_validator(''))
            self.assertIsNone(disallowed_characters_validator('“”‘’'))

    def test_invalid(self):
        with translation.override('en'), \
                self.settings(DMOJ_PROBLEM_STATEMENT_DISALLOWED_CHARACTERS={'“', '”', '‘', '’'}):
            with self.assertRaises(ValidationError, msg='Disallowed characters: “'):
                disallowed_characters_validator('“')
            with self.assertRaisesRegex(ValidationError, 'Disallowed characters: (?=.*‘)(?=.*’)'):
                disallowed_characters_validator('‘’')


class PracticeNotebookTests(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.learner = create_user('learner')
        cls.other = create_user('classmate')
        cls.problem = create_problem('notebooksum', is_public=True)
        cls.notebook = reverse('problem_notebook')
        cls.save_url = reverse('save_to_notebook', args=[cls.problem.code])

    def setUp(self):
        self.client.force_login(self.learner)

    def test_save_from_statement_and_result_then_revisit(self):
        self.assertContains(self.client.get(self.notebook), 'Your notebook is empty')
        self.assertContains(self.client.get(self.problem.get_absolute_url()), self.save_url)
        submission = Submission.objects.create(user=self.learner.profile, problem=self.problem,
                                               language=Language.get_python3(), status='D', result='WA')
        self.assertContains(self.client.get(reverse('submission_status', args=[submission.pk])), self.save_url)
        editor = self.client.post(self.save_url).url
        self.assertRedirects(self.client.post(editor, {'revision': 0, 'note': 'Repeat <sums>.'}), self.notebook)
        self.assertRedirects(self.client.post(self.save_url), editor)
        self.assertContains(self.client.get(self.problem.get_absolute_url()), editor)
        self.assertEqual(SavedProblem.objects.count(), 1)
        self.assertContains(self.client.get(self.notebook), 'Repeat &lt;sums&gt;.')
        self.assertRedirects(self.client.post(editor, {'revision': 1, 'action': 'remove'}), self.notebook)
        self.assertContains(self.client.get(self.notebook), 'Your notebook is empty')

    def test_owner_scope_and_permission_revocation(self):
        editor = self.client.post(self.save_url).url
        self.client.post(editor, {'revision': 0, 'note': 'Private reminder'})
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(self.notebook), 'Private reminder')
        self.assertEqual(self.client.get(editor).status_code, 404)
        self.assertEqual(self.client.post(editor, {'revision': 1, 'action': 'remove'}).status_code, 404)
        self.client.force_login(self.learner)
        Problem.objects.filter(pk=self.problem.pk).update(is_public=False)
        self.assertNotContains(self.client.get(self.notebook), self.problem.code)
        self.assertEqual(self.client.post(self.save_url).status_code, 404)
        self.assertEqual(self.client.get(editor).status_code, 404)

    def test_contest_only_problem_follows_participation(self):
        problem = create_problem('contestsave', is_public=False)
        contest = create_contest('notebookcontest', is_visible=True)
        create_contest_problem(contest, problem)
        participant = create_contest_participation(contest, self.learner.profile)
        profile = self.learner.profile
        profile.current_contest = participant
        profile.save(update_fields=['current_contest'])
        editor = self.client.post(reverse('save_to_notebook', args=[problem.code])).url
        self.assertContains(self.client.get(self.notebook), problem.code)
        profile.current_contest = None
        profile.save(update_fields=['current_contest'])
        self.assertNotContains(self.client.get(self.notebook), problem.code)
        self.assertEqual(self.client.get(editor).status_code, 404)

    def test_validation_and_stale_edits(self):
        editor = self.client.post(self.save_url).url
        self.client.post(editor, {'revision': 0, 'note': 'First edit'})
        for action in ('save', 'remove'):
            response = self.client.post(editor, {'revision': 0, 'note': 'New draft', 'action': action})
            self.assertContains(response, 'First edit', status_code=409)
            self.assertContains(response, 'New draft', status_code=409)
            self.assertEqual(SavedProblem.objects.get().note, 'First edit')
        response = self.client.post(editor, {'revision': 1, 'note': 'A' * 2001})
        self.assertTrue(response.context_data['form'].has_error('note', 'max_length'))
        self.assertRedirects(self.client.post(editor, {'revision': 1, 'note': ''}), self.notebook)
        self.assertEqual(SavedProblem.objects.get().note, '')

    def test_pagination_includes_each_saved_problem_once(self):
        for n in range(21):
            problem = create_problem('practice%d' % n, is_public=True)
            SavedProblem.objects.create(profile=self.learner.profile, problem=problem)
        page = self.client.get(self.notebook)
        self.assertContains(page, '?page=2')
        self.assertContains(page, 'practice20')
        self.assertNotContains(page, '>practice0<')
        self.assertContains(self.client.get(self.notebook + '?page=2'), '>practice0<')

    def test_authentication_csrf_and_methods(self):
        self.assertEqual(self.client.get(self.save_url).status_code, 405)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.learner)
        self.assertEqual(client.post(self.save_url, HTTP_X_REQUESTED_WITH='XMLHttpRequest').status_code, 403)
        self.assertFalse(SavedProblem.objects.exists())
        self.client.logout()
        for url in (self.notebook, self.save_url):
            self.assertIn(reverse('auth_login'), self.client.get(url).url)
        self.assertFalse(SavedProblem.objects.exists())
