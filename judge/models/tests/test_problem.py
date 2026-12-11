import warnings
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.paginator import UnorderedObjectListWarning
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation
from lxml import html

from judge.models import ContestParticipation, Judge, Language, LanguageLimit, Problem, SavedProblem, Submission, \
    Tag, TagData, TagGroup, TagProblem
from judge.models.problem import ProblemTestcaseAccess, disallowed_characters_validator
from judge.models.tests.util import CommonDataMixin, create_contest, create_contest_participation, \
    create_contest_problem, create_organization, create_problem, create_problem_type, create_solution, \
    create_user


class ProblemSearchNavigationTests(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.school = create_organization('school')
        cls.member = create_user('member')
        cls.member.profile.organizations.add(cls.school)
        cls.problems_url = reverse('problem_list')
        cls.school_url = reverse('problem_list_organization', args=[cls.school.slug])

    def search_links(self, response):
        self.assertEqual(response.status_code, 200)
        return html.fromstring(response.content).xpath('//nav//a[contains(@class,"nav-problem-search")]/@href')

    def test_public_search_and_existing_filters(self):
        self.assertEqual(self.search_links(self.client.get('/')), [self.problems_url + '#search'])
        response = self.client.get(self.problems_url, {'search': 'pair', 'show_types': '1'})
        self.assertEqual(self.search_links(response), ['#search'])
        self.assertContains(response, 'name="search" value="pair"')
        page = html.fromstring(response.content)
        self.assertEqual(page.get_element_by_id('filter-form').get('action'), self.problems_url + '#problem-table')
        self.assertEqual(page.get_element_by_id('problem-table').get('tabindex'), '-1')
        self.assertEqual(page.get_element_by_id('random').get('formaction'), reverse('problem_random'))

    def test_point_fields_retain_zero_and_fractional_bounds_with_a_search(self):
        matches = create_problem('pairlow', is_public=True, points=2.5)
        create_problem('pairhigh', is_public=True, points=5)
        query = {'search': 'pair', 'point_start': '0', 'point_end': '2.5'}
        response = self.client.get(self.problems_url, query)
        self.assertEqual(list(response.context_data['problems']), [matches])
        form = html.fromstring(response.content).get_element_by_id('filter-form')
        for name in ('point_start', 'point_end'):
            field, = form.xpath('.//input[@name=$name]', name=name)
            self.assertEqual(field.get('type'), 'number')
            self.assertNotIn('disabled', field.attrib)
            self.assertEqual(float(field.value), float(query[name]))
        response = self.client.get(self.problems_url, dict(query, point_end='0'))
        self.assertFalse(response.context_data['problems'])
        field = html.fromstring(response.content).get_element_by_id('point-end')
        self.assertEqual(float(field.value), 0)

    def test_organization_search_follows_list_access(self):
        home = self.school.get_absolute_url()
        guest = Client()
        self.assertEqual(self.search_links(guest.get(home)), [])
        self.assertEqual(guest.get(self.school_url).status_code, 403)
        outsider = create_user('outsider')
        self.client.force_login(outsider)
        self.assertEqual(self.search_links(self.client.get(home)), [])
        self.assertEqual(self.client.get(self.school_url).status_code, 403)
        for user in (self.member, create_user('reviewer', user_permissions=['see_organization_problem'])):
            self.client.force_login(user)
            self.assertEqual(self.search_links(self.client.get(home)), [self.school_url + '#search'])
            self.assertEqual(self.search_links(self.client.get(self.school_url)), ['#search'])

    @override_settings(MIDDLEWARE=[*settings.MIDDLEWARE, 'judge.middleware.OrganizationSubdomainMiddleware'],
                       ALLOWED_HOSTS=['school.example.test'])
    def test_organization_subdomain_and_active_contest(self):
        self.client.force_login(self.member)
        host = {'HTTP_HOST': 'school.example.test'}
        self.assertEqual(self.search_links(self.client.get(self.problems_url, **host)), [self.school_url + '#search'])
        contest = create_contest('navcontest', is_visible=True)
        create_contest_problem(contest, create_problem('navcontesttask', is_public=False))
        create_problem('navpublictask', is_public=True)
        profile = self.member.profile
        profile.current_contest = create_contest_participation(contest, profile)
        profile.save(update_fields=['current_contest'])
        self.assertEqual(self.search_links(self.client.get(self.school_url, **host)), [self.problems_url + '#search'])
        response = self.client.get(self.problems_url, {'search': 'nav'}, **host)
        self.assertEqual(self.search_links(response), ['#search'])
        self.assertEqual([p.code for p in response.context_data['problems']], ['navcontesttask'])


class TagBrowserTests(TestCase):
    fixtures = ['language_all.json']

    def test_tag_links_round_trip_keywords_and_select_the_correct_group(self):
        first = TagGroup.objects.create(code='a', name='Algorithms')
        Tag.objects.create(code='graph', name='Graph', group=first)
        languages = TagGroup.objects.create(code='lang', name='Languages')
        tag = Tag.objects.create(code='C++ & C#', name='Compiled languages', group=languages)
        problem = TagProblem.objects.create(code='pair', name='Find a pair', judge='abc',
                                            link='https://example.org/pair')
        TagData.objects.create(tag=tag, problem=problem, assigner=create_user('author').profile)

        catalog = reverse('tagproblem_list')
        TagProblem.objects.bulk_create([
            TagProblem(code='pair%d' % i, name='Pair', judge='cf') for i in range(50)
        ])
        query = {'search': 'pair', 'judge': ['abc', 'cf']}
        first_page = html.fromstring(self.client.get(catalog, query).content)
        page_two = first_page.xpath('//ul[@class="pagination"]//a[text()="2"]/@href')[0]
        self.assertEqual(parse_qs(urlsplit(page_two).query), dict(query, search=['pair'], page=['2']))
        page = html.fromstring(self.client.get(page_two).content)
        href, = page.xpath('//details//a[text()=$name]/@href', name=tag.name)
        self.assertEqual(parse_qs(urlsplit(href).query), dict(query, search=['pair'], tag_id=[tag.code]))
        filtered = self.client.get(href)
        self.assertEqual(list(filtered.context_data['tagproblems']), [problem])
        selected = html.fromstring(filtered.content)
        self.assertEqual(selected.xpath('//details[@open]/summary/text()'), [languages.name])
        self.assertEqual(selected.xpath('//details//a[@aria-current="true"]/text()'), [tag.name])

        detail = html.fromstring(self.client.get(problem.get_absolute_url()).content)
        href, = detail.xpath('//table[@id="tag-table"]//a[text()=$name]/@href', name=tag.name)
        self.assertEqual(parse_qs(urlsplit(href).query), {'tag_id': [tag.code]})


class RandomPracticeTests(TestCase):
    fixtures = ['language_all.json']

    def random_button_url(self, list_url):
        response = self.client.get(list_url)
        self.assertEqual(response.status_code, 200)
        return html.fromstring(response.content).get_element_by_id('random').get('formaction')

    def test_organization_random_uses_its_list_and_preserves_empty_filters(self):
        school = create_organization('school')
        member = create_user('student')
        member.profile.organizations.add(school)
        self.client.force_login(member)
        task = create_problem('schoolpair', is_public=True, is_organization_private=True, organizations=['school'])
        create_problem('outsidepair', is_public=True)
        catalog = reverse('problem_list_organization', args=[school.slug])
        pick = self.random_button_url(catalog)
        self.assertRedirects(self.client.get(pick, {'search': 'pair'}), task.get_absolute_url(),
                             fetch_redirect_response=False)
        query = {'search': 'không khớp', 'type': ['1', '2']}
        response = self.client.get(pick, query, follow=True)
        self.assertEqual(response.request['PATH_INFO'], catalog)
        self.assertEqual(response.wsgi_request.GET.getlist('type'), query['type'])
        self.assertEqual(response.context_data['search_query'], query['search'])
        self.assertContains(response, 'No problems match your filters.')
        self.client.logout()
        self.assertEqual(self.client.get(pick).status_code, 403)

    def test_suggested_random_uses_the_reviewers_list(self):
        reviewer = create_user('reviewer', user_permissions=['suggest_new_problem'])
        self.client.force_login(reviewer)
        suggested = create_problem('proposal', is_public=False, suggester=reviewer.profile)
        create_problem('publictask', is_public=True)
        pick = self.random_button_url(reverse('problem_suggest_list'))
        self.assertRedirects(self.client.get(pick), suggested.get_absolute_url(), fetch_redirect_response=False)
        self.client.logout()
        self.assertEqual(self.client.get(pick).status_code, 404)

    def test_contest_random_respects_filters_and_the_unfiltered_empty_contest(self):
        user = create_user('contestant')
        contest = create_contest('practice', is_visible=True)
        profile = user.profile
        profile.current_contest = create_contest_participation(contest, profile)
        profile.save(update_fields=['current_contest'])
        self.client.force_login(user)
        pick = reverse('problem_random')
        self.assertRedirects(self.client.get(pick), contest.get_absolute_url(), fetch_redirect_response=False)
        first = create_problem('smalltask', is_public=False, points=5)
        create_contest_problem(contest, first)
        create_contest_problem(contest, create_problem('bigtask', is_public=False, points=50))
        create_problem('outside', is_public=True, points=5)
        self.assertRedirects(self.client.get(pick, {'point_end': 4}), reverse('problem_list') + '?point_end=4',
                             fetch_redirect_response=False)
        self.assertRedirects(self.client.get(pick, {'point_end': 5}), first.get_absolute_url(),
                             fetch_redirect_response=False)

    def test_tag_picker_preserves_filters_if_last_match_disappears(self):
        match = TagProblem.objects.create(code='pair', name='Pair', judge='cf')
        TagProblem.objects.create(code='pair2', name='Pair 2', judge='outside')
        catalog = reverse('tagproblem_list')
        pick = self.random_button_url(catalog)
        filters = {'search': 'pair', 'judge': ['cf', 'abc']}
        self.assertRedirects(self.client.get(pick, filters), match.get_absolute_url(), fetch_redirect_response=False)

        def delete_match(count):
            self.assertEqual(count, 1)
            match.delete()
            return 0

        with patch('judge.utils.problems.randrange', side_effect=delete_match):
            response = self.client.get(pick, filters, follow=True)
        self.assertEqual(response.request['PATH_INFO'], catalog)
        self.assertEqual(response.wsgi_request.GET.getlist('judge'), filters['judge'])
        self.assertContains(response, 'No problems match your filters.')

    def test_selection_survives_a_change_between_count_and_lookup(self):
        remaining = create_problem('a', is_public=True)
        removed = create_problem('b', is_public=True)

        def remove_last(count):
            self.assertEqual(count, 2)
            removed.delete()
            return count - 1

        with patch('judge.utils.problems.randrange', side_effect=remove_last):
            self.assertRedirects(self.client.get(reverse('problem_random')), remaining.get_absolute_url(),
                                 fetch_redirect_response=False)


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


class ProblemListOrderingTests(TestCase):
    def test_anonymous_solved_sort_uses_default_order(self):
        now = timezone.now()
        older = create_problem('older', is_public=True, date=now - timezone.timedelta(days=1))
        newer = create_problem('newer', is_public=True, date=now)
        undated = create_problem('undated', is_public=True)
        with warnings.catch_warnings():
            warnings.simplefilter('error', UnorderedObjectListWarning)
            response = self.client.get('/problems/', {'order': 'solved'})
        paginator = response.context_data['page_obj'].paginator
        self.assertTrue(paginator.object_list.ordered)
        self.assertEqual(list(paginator.object_list.values_list('pk', flat=True)), [newer.pk, older.pk, undated.pk])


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


class SubmissionDraftFormTests(TestCase):
    fixtures = ['language_all.json']

    def test_invalid_submission_preserves_language_and_draft_scope(self):
        user = create_user('draft-owner')
        language = Language.objects.exclude(pk=user.profile.language_id).filter(file_only=False).first()
        problem = create_problem('draft', is_public=True, allowed_languages=[language.key, user.profile.language.key])
        judge = Judge.objects.create(name='draft-judge', online=True)
        judge.problems.add(problem)
        judge.runtimes.add(language, user.profile.language)
        self.client.force_login(user)
        url = reverse('problem_submit', args=[problem.code])

        def rendered_form(response):
            self.assertEqual(response.status_code, 200)
            return html.fromstring(response.content).get_element_by_id('problem_submit')

        ordinary = rendered_form(self.client.get(url))
        prefix = 'submit:v2:%d:%d:' % (user.pk, problem.pk)
        self.assertEqual(ordinary.get('data-draft-prefix'), prefix + '0')

        contest = create_contest('draft-contest', is_visible=True)
        create_contest_problem(contest, problem)
        participation = create_contest_participation(contest, user.profile, virtual=1)
        user.profile.current_contest = participation
        user.profile.save(update_fields=['current_contest'])
        invalid = rendered_form(self.client.post(url, {'language': language.pk, 'source': ''}))
        self.assertEqual(invalid.get('data-draft-prefix'), prefix + str(participation.pk))
        self.assertIn('data-bound-source', invalid.attrib)
        self.assertEqual(invalid.xpath('.//select[@name="language"]/option[@selected]/@value'), [str(language.pk)])


class SolveWorkspaceTests(TestCase):
    fixtures = ['language_all.json']

    def test_statement_samples_and_submission_scope(self):
        user = create_user('writer')
        self.client.force_login(user)
        problem = create_problem('workspace', is_public=True, description='Find the answer.', sample_input='<sample>')
        problem.translations.create(language='vi', name='Bài mẫu', description='Tìm kết quả.', sample_output='42')
        route = reverse('problem_submit', args=[problem.code])
        language = Language.get_python3()
        own = Submission.objects.create(user=user.profile, language=language, problem=problem)
        Submission.objects.create(user=create_user('another').profile, language=language, problem=problem)
        page = self.client.get(route, HTTP_ACCEPT_LANGUAGE='vi')
        self.assertContains(page, 'Tìm kết quả.')
        self.assertContains(page, '&lt;sample&gt;')
        samples = html.fromstring(page.content)
        self.assertEqual(samples.get_element_by_id('sample-output').text_content(), '42')
        self.assertEqual(samples.get_element_by_id('sample-input').text_content(), '<sample>')
        self.assertEqual(samples.xpath('//span[@data-sample-tools and @hidden]/button/@aria-controls'),
                         ['sample-input', 'sample-output'])
        self.assertContains(page, reverse('submission_status', args=[own.pk]))
        self.assertNotContains(self.client.get(route, {'overlay': 1}), 'class="solve-workspace"')
        contest = create_contest('workspacecontest', is_visible=True)
        create_contest_problem(contest, problem)
        profile = user.profile
        profile.current_contest = create_contest_participation(contest, profile)
        profile.save(update_fields=['current_contest'])
        self.assertNotContains(self.client.get(route), reverse('submission_status', args=[own.pk]))

    def test_output_comparison_is_optional_and_separate_from_submission(self):
        self.client.force_login(create_user('reader'))
        problem = create_problem('comparison', is_public=True, sample_input='10')
        route = reverse('problem_submit', args=(problem.code,))
        self.assertNotContains(self.client.get(route), 'id="sample-compare"')
        problem.sample_output = 'ten'
        problem.save(update_fields=['sample_output'])
        page = html.fromstring(self.client.get(route).content)
        compare = page.get_element_by_id('sample-compare')
        self.assertEqual(compare.xpath('.//textarea/@id'), ['sample-actual'])
        self.assertFalse(compare.xpath('ancestor::form | .//textarea/@name'))
        self.assertNotContains(self.client.get(route, {'overlay': 1}), 'id="sample-compare"')

    def test_private_problem(self):
        self.client.force_login(create_user('writer'))
        problem = create_problem('privateworkspace', is_public=False, description='Private statement')
        page = self.client.get(reverse('problem_submit', args=[problem.code]))
        self.assertEqual(page.status_code, 404)
        self.assertNotContains(page, 'Private statement', status_code=404)
