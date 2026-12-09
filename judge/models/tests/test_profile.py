import base64
import hmac
import struct
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from lxml import html

from judge.models import ContestParticipation, ContestSubmission, Language, Profile, Submission
from judge.models.tests.util import CommonDataMixin, create_contest, create_contest_participation, \
    create_contest_problem, create_organization, create_user


class OrganizationTestCase(CommonDataMixin, TestCase):
    @classmethod
    def setUpTestData(self):
        super().setUpTestData()
        self.profile = self.users['normal'].profile
        self.profile.organizations.add(self.organizations['open'])

    def test_contains(self):
        self.assertIn(self.profile, self.organizations['open'])
        self.assertIn(self.profile.id, self.organizations['open'])

        self.assertNotIn(self.users['superuser'].profile, self.organizations['open'])
        self.assertNotIn(self.users['superuser'].profile.id, self.organizations['open'])

        with self.assertRaisesRegex(TypeError, 'Organization membership test'):
            'aaaa' in self.organizations['open']

    def test_str(self):
        self.assertEqual(str(self.organizations['open']), 'open')


class LeaderboardSearchTests(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        for name, rating, points in [('Hòa', None, 4), ('An', 1500, 2), ('Lan', None, 2), ('Minh', 1500, 1)]:
            Profile.objects.update_or_create(user=User.objects.create_user(name), defaults={
                'rating': rating, 'performance_points': points, 'contribution_points': points,
            })
        Profile.objects.update_or_create(user=User.objects.create_user('unlisted'), defaults={'is_unlisted': True})

    @patch('judge.views.user.UserList.paginate_by', 2)
    @patch('judge.views.user.ContribList.paginate_by', 2)
    def test_lookup_lands_on_the_matching_row_of_the_sorted_board(self):
        for view, route, orders in [
            ('user_list', 'user_ranking_redirect', ['rating', '-rating', 'performance_points', '-problem_count']),
            ('contributors_list', 'user_contributor_redirect', ['contribution_points', '-contribution_points']),
        ]:
            for order in orders:
                for handle in ('An', 'Lan', 'Hòa', 'Minh'):
                    with self.subTest(view=view, order=order, handle=handle):
                        params = {'order': order, 'handle': ' ' + handle.lower() + ' '}
                        response = self.client.get(reverse(route), params)
                        location = urlsplit(response.url)
                        self.assertEqual(location.path, reverse(view))
                        self.assertEqual(unquote(location.fragment), 'user-' + handle)
                        page = self.client.get(location.path + '?' + location.query)
                        self.assertEqual(page.context_data['view'].order, order)
                        self.assertContains(page, 'id="user-' + handle + '"')

    def test_native_forms_and_unlisted_handles(self):
        for view, route in [('user_list', 'user_ranking_redirect'), ('contributors_list', 'user_contributor_redirect')]:
            form_page = self.client.get(reverse(view))
            self.assertContains(form_page, 'action="' + reverse(route) + '"')
            self.assertContains(form_page, 'type="search" name="handle"')
            self.assertEqual(self.client.get(reverse(route), {'handle': 'unlisted'}).status_code, 404)
            self.assertEqual(self.client.get(reverse(route), {'handle': 'unknown'}).status_code, 404)
        redirect = self.client.get(reverse('user_ranking_redirect'), {'handle': 'AN', 'order': '--rating'})
        self.assertEqual(redirect.url, reverse('user_list') + '#user-An')


class ProfileTestCase(CommonDataMixin, TestCase):
    @classmethod
    def setUpTestData(self):
        super().setUpTestData()
        self.profile = self.users['normal'].profile
        self.profile.organizations.add(self.organizations['open'])

    def setUp(self):
        # We are doing a LOT of field modifications in this test case.
        # This is to prevent cryptic error messages when a test fails due
        # to modifications in another test. In theory, no two tests should
        # touch the same field, but who knows.
        self.profile.refresh_from_db()

    def test_username(self):
        self.assertEqual(str(self.profile), self.profile.username)

    def test_organization(self):
        self.assertIsNone(self.users['superuser'].profile.organization)
        self.assertEqual(self.profile.organization, self.organizations['open'])

    def test_calculate_points(self):
        self.profile.calculate_points()

        # Test saving
        for attr in ('points', 'problem_count', 'performance_points'):
            with self.subTest(attribute=attr):
                setattr(self.profile, attr, -1000)
                self.assertEqual(getattr(self.profile, attr), -1000)
                self.profile.calculate_points()
                self.assertEqual(getattr(self.profile, attr), 0)

    def test_generate_api_token(self):
        token = self.profile.generate_api_token()

        self.assertIsInstance(token, str)
        self.assertIsInstance(self.profile.api_token, str)

        user_id, raw_token = struct.unpack('>I32s', base64.urlsafe_b64decode(token))

        self.assertEqual(self.users['normal'].id, user_id)
        self.assertEqual(len(raw_token), 32)

        self.assertTrue(
            hmac.compare_digest(
                hmac.new(force_bytes(settings.SECRET_KEY), msg=force_bytes(raw_token), digestmod='sha256').hexdigest(),
                self.profile.api_token,
            ),
        )

    def test_update_contest(self):
        _now = timezone.now()
        for contest in (
            create_contest(
                key='finished_contest',
                start_time=_now - timezone.timedelta(days=100),
                end_time=_now - timezone.timedelta(days=10),
                is_visible=True,
            ),
            create_contest(
                key='inaccessible_contest',
                start_time=_now - timezone.timedelta(days=100),
                end_time=_now + timezone.timedelta(days=10),
            ),
        ):
            with self.subTest(name=contest.name):
                self.profile.current_contest = create_contest_participation(
                    contest=contest,
                    user=self.profile,
                )
                self.assertIsNotNone(self.profile.current_contest)
                self.profile.update_contest()
                self.assertIsNone(self.profile.current_contest)

    def test_css_class(self):
        self.assertEqual(self.profile.css_class, 'rating rate-none user')

    def test_get_user_css_class(self):
        self.assertEqual(
            Profile.get_user_css_class(display_rank='abcdef', rating=None, rating_colors=True),
            'rating rate-none abcdef',
        )
        self.assertEqual(
            Profile.get_user_css_class(display_rank='admin', rating=1300, rating_colors=True),
            'rating rate-pupil admin',
        )
        self.assertEqual(
            Profile.get_user_css_class(display_rank=1111, rating=1700, rating_colors=True),
            'rating rate-expert 1111',
        )
        self.assertEqual(
            Profile.get_user_css_class(display_rank='random', rating=1299, rating_colors=False),
            'random',
        )


class ClassworkProgressTests(TestCase):
    fixtures = ['language_all.json']

    def setUp(self):
        self.teacher = create_user('teacher')
        self.student = create_user('learner')
        self.org = create_organization('classroom', admins=['teacher'])
        self.org.members.add(self.teacher.profile, self.student.profile, create_user('waiting').profile)
        self.contest = create_contest('lesson', is_visible=True, is_organization_private=True,
                                      organizations=[self.org.name], authors=['teacher'])
        self.route = reverse('classwork_progress', args=[self.org.slug, self.contest.key])
        self.client.force_login(self.teacher)

    def test_roster_counts_official_attempts_only(self):
        problem = create_contest_problem(self.contest, 'exercise')
        for virtual in (0, 1):
            participation = ContestParticipation.objects.create(user=self.student.profile,
                                                                contest=self.contest, virtual=virtual)
            for _ in range(2):
                submission = Submission.objects.create(user=self.student.profile, language=Language.get_python3(),
                                                       problem=problem.problem)
                ContestSubmission.objects.create(submission=submission, participation=participation, problem=problem)
        self.contest.is_private = True
        self.contest.save(update_fields=['is_private'])
        self.contest.private_contestants.add(self.student.profile, create_user('waiting').profile)
        page = self.client.get(self.route)
        self.assertEqual(page.status_code, 200)
        rows = html.fromstring(page.content).xpath('//table[caption]/tbody/tr')
        self.assertEqual([row.xpath('./th/text() | ./td/text()') for row in rows],
                         [['learner', '1 / 1', '2'], ['waiting', '0 / 1', '0']])
        listing = self.client.get(reverse('contest_list_organization', args=[self.org.slug]))
        self.assertContains(listing, self.route)

    def test_only_class_and_contest_managers(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(self.route).status_code, 403)
        self.client.force_login(self.teacher)
        self.contest.authors.clear()
        self.assertEqual(self.client.get(self.route).status_code, 404)
        other = create_organization('anotherclass', admins=['teacher'])
        self.assertEqual(self.client.get(reverse('classwork_progress', args=[other.slug, self.contest.key]))
                         .status_code, 404)

    def review(self, **params):
        return self.client.get(reverse('classwork_problem_review', args=[self.org.slug, self.contest.key]), params)

    def attempt(self, participant, problem, result, status='D', points=0, submission_pretest=False, pretest=False):
        submission = Submission.objects.create(user=participant.user, problem=problem.problem, status=status,
                                               result=result, language=Language.get_python3(), case_points=points,
                                               case_total=10, is_pretested=submission_pretest)
        return ContestSubmission.objects.create(submission=submission, problem=problem, participation=participant,
                                                is_pretest=pretest)

    def test_review_counts_distinct_learners_and_all_tied_verdicts(self):
        earlier = create_contest_problem(self.contest, 'earlier', order=1)
        harder = create_contest_problem(self.contest, 'harder', order=2)
        easier = create_contest_problem(self.contest, 'easier', order=3)
        student = create_contest_participation(self.contest, self.student.profile)
        peer = create_contest_participation(self.contest, Profile.objects.get(user__username='waiting'))
        for result in ('WA', 'WA', 'TLE'):
            self.attempt(student, harder, result)
        self.attempt(peer, harder, None, status='CE')
        self.attempt(student, earlier, 'WA')
        self.attempt(student, earlier, 'AC', points=10)
        self.attempt(student, earlier, 'WA')
        self.attempt(peer, earlier, 'AC', points=5)
        self.attempt(student, easier, 'WA')
        roster = list(self.org.members.values_list('pk', flat=True))
        with self.assertNumQueries(2):
            rows = self.contest.classwork_problem_review(roster, 'en')
        self.assertEqual([(r['code'], r['unresolved'], r['solved'], r['ungraded']) for r in rows],
                         [('harder', 2, 0, 1), ('earlier', 1, 1, 1), ('easier', 1, 0, 2)])
        self.assertEqual([r['common_issues'] for r in rows],
                         [[('CE', 1), ('TLE', 1), ('WA', 1)], [('_AC', 1)], [('WA', 1)]])
        page = self.review()
        self.assertContains(page, 'Partial credit')
        self.assertContains(page, 'Compile Error')

    def test_review_ignores_ungraded_virtual_and_out_of_roster_submissions(self):
        problem = create_contest_problem(self.contest, 'exercise')
        learner = self.student.profile
        live = create_contest_participation(self.contest, learner)
        self.contest.is_private = True
        self.contest.save(update_fields=['is_private'])
        disqualified = create_user('disqualified').profile
        outside = create_user('outside').profile
        self.org.members.add(disqualified)
        self.contest.private_contestants.add(learner, disqualified, outside)
        for status, result in (('D', 'IE'), ('D', 'AB'), ('D', None), ('D', ''), ('IE', None), ('AB', None),
                               ('QU', None), ('P', None), ('G', 'WA')):
            self.attempt(live, problem, result, status=status)
        self.attempt(live, problem, 'AC', points=10, submission_pretest=True)
        self.attempt(live, problem, 'AC', points=10, pretest=True)
        for participant in (ContestParticipation.objects.create(contest=self.contest, user=learner, virtual=1),
                            ContestParticipation.objects.create(contest=self.contest, user=learner, virtual=-1),
                            create_contest_participation(self.contest, disqualified, is_disqualified=True),
                            create_contest_participation(self.contest, self.teacher.profile),
                            create_contest_participation(self.contest, outside)):
            self.attempt(participant, problem, 'WA')
        other = create_contest('otherlesson')
        self.attempt(create_contest_participation(other, learner), create_contest_problem(other, problem.problem), 'WA')
        page = self.review()
        counts = html.fromstring(page.content).xpath('//dl[@class="classwork-review-counts"]//dd/text()')
        self.assertEqual(counts, ['0', '0', '2'])
        self.assertNotContains(page, 'classwork-verdicts')
        detail = self.client.get(self.learners_url(problem))
        self.assertContains(detail, 'No assigned student has an unresolved graded attempt')
        self.assertNotContains(detail, 'classwork-learner-list')

    def test_review_permissions_navigation_and_links(self):
        hidden = create_contest_problem(self.contest, 'hidden')
        public = create_contest_problem(self.contest, 'public')
        public.problem.translations.create(language='vi', name='Đường đi ngắn nhất')
        public.problem.is_public = True
        public.problem.save(update_fields=['is_public'])
        page = self.review()
        self.assertContains(page, hidden.problem.name)
        self.assertNotContains(page, reverse('problem_detail', args=[hidden.problem.code]))
        self.assertContains(page, reverse('problem_detail', args=[public.problem.code]))
        localized = self.client.get(page.wsgi_request.path, HTTP_ACCEPT_LANGUAGE='vi')
        self.assertContains(localized, 'Đường đi ngắn nhất')
        self.assertIn('no-store', page['Cache-Control'])
        document = html.fromstring(page.content)
        link = document.xpath('//nav[@class="classwork-views"]/a[@aria-current="page"]')[0]
        self.assertContains(self.client.get(self.route), link.get('href'))
        self.assertEqual(link.text.strip(), 'By problem')
        self.client.force_login(self.student)
        self.assertEqual(self.review().status_code, 403)
        self.client.logout()
        self.assertEqual(self.review().status_code, 403)
        self.client.force_login(self.teacher)
        other = create_organization('different', admins=['teacher'])
        self.assertEqual(self.client.get(reverse('classwork_problem_review', args=[other.slug, self.contest.key]))
                         .status_code, 404)
        self.contest.authors.clear()
        self.assertEqual(self.review().status_code, 404)

    def test_review_empty_states_and_pagination(self):
        self.assertContains(self.review(), 'No problems assigned yet.')
        for index in range(51):
            create_contest_problem(self.contest, 'p%02d' % index, order=index)
        roster = list(self.org.members.values_list('pk', flat=True))
        with self.assertNumQueries(2):
            self.assertEqual(len(self.contest.classwork_problem_review(roster, 'en')), 51)
        first = html.fromstring(self.review().content)
        self.assertEqual(len(first.xpath('//ol[@class="classwork-review-list"]/li')), 50)
        page = self.review(page=2)
        self.assertContains(page, 'p50')
        self.assertNotContains(page, 'p49')
        self.assertEqual(self.review(page=3).status_code, 404)
        self.contest.is_private = True
        self.contest.save(update_fields=['is_private'])
        page = self.review()
        self.assertContains(page, 'No students assigned yet.')
        self.assertNotContains(page, 'classwork-review-list')

    def learners_url(self, task):
        return reverse('classwork_review_learners', args=[self.org.slug, self.contest.key, task.pk])

    def test_learner_detail_prioritizes_attempts_and_shows_latest_graded_result(self):
        task = create_contest_problem(self.contest, 'exercise')
        peer = create_contest_participation(self.contest, Profile.objects.get(user__username='waiting'))
        student = create_contest_participation(self.contest, self.student.profile)
        first = self.attempt(peer, task, 'WA')
        last = self.attempt(peer, task, 'AC', points=4)
        Submission.objects.filter(pk=first.submission_id).update(date=last.submission.date)
        self.attempt(peer, task, 'WA', status='G')
        self.attempt(student, task, None, status='CE')
        other = create_contest_problem(self.contest, 'otherproblem')
        self.attempt(student, other, 'AC', points=10)
        url = self.learners_url(task)
        self.assertContains(self.review(), url)
        roster = self.org.members.values('pk')
        with self.assertNumQueries(2):
            rows = list(ContestSubmission.learners_to_review(self.contest, task.pk, roster))
            outcomes = ContestSubmission.latest_classwork_outcomes(self.contest, task.pk, rows)
        self.assertEqual([(r['username'], r['attempts'], outcomes[r['participation_id']]) for r in rows],
                         [('waiting', 2, '_AC'), ('learner', 1, 'CE')])
        earlier = create_contest_problem(self.contest, 'earlier', order=0)
        for learner in (peer, student):
            self.attempt(learner, earlier, 'WA')
        with patch('judge.views.organization.ClassworkProblemReview.paginate_by', 1):
            overview = html.fromstring(self.review(page=2).content)
            link = overview.xpath('//a[starts-with(@aria-label, "View students still working")]/@href')[0]
            self.assertEqual(link, url + '?from_page=2')
        with patch('judge.views.organization.ClassworkReviewLearners.paginate_by', 1):
            page = self.client.get(link)
            self.assertIn('no-store', page['Cache-Control'])
            document = html.fromstring(page.content)
            cards = document.xpath('//ul[@class="classwork-learner-list"]/li')
            self.assertEqual([card.xpath('.//h4/text()') for card in cards], [['waiting']])
            self.assertEqual(cards[0].xpath('.//dd/text()'), ['2', 'Partial credit'])
            self.assertIn('?page=2#task-%d' % task.pk, document.xpath('//a[contains(@href, "#task-")]/@href')[0])
            feedback_link = cards[0].xpath('./a/@href')[0]
            feedback_args = [self.org.slug, self.contest.key, peer.user_id]
            self.assertEqual(feedback_link, reverse('classwork_feedback', args=feedback_args))
            self.assertEqual(self.client.get(feedback_link).status_code, 200)
            next_page = document.xpath('//ul[@class="pagination"]/li[last()]/a/@href')[0]
            self.assertContains(self.client.get(next_page), 'Compile Error')
            self.assertIn('from_page=2', next_page)
        self.attempt(peer, task, 'AC', points=10)
        self.assertNotContains(self.client.get(url), feedback_link)

    def test_learner_detail_requires_both_managers_and_scopes_task_to_assignment(self):
        task = create_contest_problem(self.contest, 'exercise')
        task.problem.translations.create(language='vi', name='Đề bài tiếng Việt')
        url = self.learners_url(task)
        page = self.client.get(url, HTTP_ACCEPT_LANGUAGE='vi')
        self.assertContains(page, 'Đề bài tiếng Việt')
        self.assertNotContains(page, reverse('problem_detail', args=[task.problem.code]))
        other = create_contest('otherlesson')
        elsewhere = create_contest_problem(other, task.problem)
        self.assertEqual(self.client.get(self.learners_url(elsewhere)).status_code, 404)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.teacher)
        self.contest.authors.clear()
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_paged_verdicts_match_each_learners_timestamp_during_regrading(self):
        task = create_contest_problem(self.contest, 'exercise')
        student = create_contest_participation(self.contest, self.student.profile)
        peer = create_contest_participation(self.contest, Profile.objects.get(user__username='waiting'))
        latest = self.attempt(student, task, 'TLE')
        peer_attempt = self.attempt(peer, task, 'WA')
        backdated = self.attempt(student, task, 'WA')
        earlier = latest.submission.date - timezone.timedelta(minutes=1)
        Submission.objects.filter(pk__in=[peer_attempt.submission_id, backdated.submission_id]).update(date=earlier)
        rows = list(ContestSubmission.learners_to_review(self.contest, task.pk, self.org.members.values('pk')))
        self.assertEqual(ContestSubmission.latest_classwork_outcomes(self.contest, task.pk, rows),
                         {student.pk: 'TLE', peer.pk: 'WA'})
        Submission.objects.filter(pk=latest.submission_id).update(status='G')
        self.assertEqual(ContestSubmission.latest_classwork_outcomes(self.contest, task.pk, rows), {peer.pk: 'WA'})
        with self.assertNumQueries(0):
            self.assertEqual(ContestSubmission.latest_classwork_outcomes(self.contest, task.pk, []), {})
