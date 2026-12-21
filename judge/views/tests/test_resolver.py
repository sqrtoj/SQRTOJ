from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from judge.models import ContestParticipation
from judge.models.tests.util import create_contest, create_contest_participation, create_contest_problem, create_user
from judge.utils.resolver import build_resolver_standings
from judge.views.contests import base_contest_frozen_ranking_queryset


class ResolverViewTests(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.staff = create_user('staff', is_staff=True)
        cls.editor = create_user('author', user_permissions=['edit_own_contest'])
        cls.member = create_user('member')
        cls.contest = create_contest(
            'frozen', is_visible=True, format_name='icpc', end_time=timezone.now() - timedelta(days=1),
            frozen_last_minutes=60, authors=['author'],
        )
        cls.problem = create_contest_problem(cls.contest, 'squares', points=1)
        cls.saved = {str(cls.problem.pk): {
            'points': 1, 'time': 5105, 'tries': 3, 'frozen_points': 0, 'frozen_time': 5105,
            'frozen_tries': 2, 'is_frozen': True,
        }}
        cls.entry = create_contest_participation(
            cls.contest, 'one', score=1, cumtime=125, tiebreaker=85, format_data=cls.saved,
        )
        cls.page = reverse('contest_resolver', args=[cls.contest.key])
        cls.data = reverse('contest_resolver_data', args=[cls.contest.key])

    def setUp(self):
        self.client.force_login(self.staff)

    def assert_access(self, status):
        for path, query in [(self.page, {}), (self.data, {}), (self.data, {'view': 'standings', 'reveal': '1'})]:
            with self.subTest(path=path, query=query):
                response = self.client.get(path, query)
                self.assertEqual(response.status_code, status)
                self.assertIn('no-store', response['Cache-Control'])
                if path == self.data and status != 200:
                    self.assertEqual(list(response.json()), ['error'])

    def test_page_and_both_payloads_share_access_rules(self):
        self.assert_access(200)
        self.client.logout()
        self.assert_access(403)
        self.client.force_login(self.member)
        self.assert_access(403)
        self.client.force_login(self.staff)
        self.contest.is_private = True
        self.contest.save(update_fields=['is_private'])
        self.assert_access(403)
        self.contest.is_private = False
        self.contest.is_visible = False
        self.contest.save(update_fields=['is_private', 'is_visible'])
        self.assert_access(404)

    def test_only_editors_can_preview_before_end(self):
        self.contest.end_time = timezone.now() + timedelta(minutes=10)
        self.contest.save(update_fields=['end_time'])
        self.assert_access(403)
        self.client.force_login(self.editor)
        self.assert_access(200)

    def test_official_file_and_unsupported_format_keep_distinct_denials(self):
        self.contest.csv_ranking = 'Official file'
        self.contest.save(update_fields=['csv_ranking'])
        self.assert_access(409)
        self.contest.csv_ranking = ''
        self.contest.format_name = 'ioi'
        self.contest.save(update_fields=['csv_ranking', 'format_name'])
        self.assert_access(404)

    def test_legacy_payload_and_safe_page(self):
        response = self.client.get(self.page, {'code': 'example-private-token'}, HTTP_ACCEPT_LANGUAGE='vi')
        self.assertContains(response, 'id="next"')
        self.assertContains(response, 'resolver-screen.css')
        self.assertContains(response, 'id="theme-toggle"')
        self.assertContains(response, 'lang="vi"')
        self.assertNotContains(response, 'example-private-token')
        self.assertNotContains(response, 'fonts.googleapis.com')
        self.assertNotContains(response, '5105')
        original = self.client.get(self.data).json()
        self.assertEqual(set(original), {'contest', 'problems', 'contestants', 'submissions'})
        self.assertEqual(original['submissions'], [])
        self.assertEqual(original['contestants'][0]['name'], 'one')
        self.assertRedirects(self.client.get(reverse('resolver', args=[self.contest.key])), self.page)

    def test_first_response_does_not_expose_pending_solution(self):
        response = self.client.get(self.data, {'view': 'standings'})
        initial = response.json()
        self.assertNotIn('results', initial)
        self.assertEqual(initial['rows'][0]['standing'], {
            'points': 0, 'penalty': 0, 'tie': 0, 'cells': [{'pending': True, 'points': 0}],
        })
        self.assertNotContains(response, '5105')
        revealed = self.client.get(self.data, {'view': 'standings', 'reveal': 1}).json()
        final = revealed.pop('results')
        self.assertEqual(revealed, initial)
        self.assertEqual(final, [{
            'points': 1, 'penalty': 125, 'tie': 85, 'order': 0,
            'cells': [{'first': True, 'points': 1, 'tries': 3, 'time': 5105}],
        }])
        self.entry.refresh_from_db()
        self.assertEqual((self.entry.format_data, self.entry.score, self.entry.cumtime), (self.saved, 1, 125))

    def test_excludes_virtual_spectators_and_disqualified_and_distinguishes_names(self):
        for i, flags in enumerate([{'virtual': 1}, {'virtual': ContestParticipation.SPECTATE},
                                   {'is_disqualified': True}]):
            create_contest_participation(self.contest, 'excluded%d' % i, **flags)
        second = create_contest_participation(self.contest, 'two')
        for profile in (second.user, self.entry.user):
            profile.username_display_override = 'Same name'
            profile.save(update_fields=['username_display_override'])
        data = self.client.get(self.data, {'view': 'standings', 'show_virtual': 'true'}).json()
        self.assertCountEqual([row['name'] for row in data['rows']], ['Same name (one)', 'Same name (two)'])

    def test_vnoj_lso_uses_saved_seconds_and_partial_scores(self):
        self.contest.format_name = 'vnoj'
        self.contest.format_config = {'LSO': True, 'penalty': 5}
        self.contest.save(update_fields=['format_name', 'format_config'])
        self.entry.score, self.entry.cumtime, self.entry.tiebreaker = 0.875, 4300, 4000
        self.entry.frozen_score, self.entry.frozen_cumtime, self.entry.frozen_tiebreaker = 0.25, 300, 300
        self.entry.format_data = {str(self.problem.pk): {
            'points': 0.875, 'time': 4000, 'penalty': 1, 'pending': 2,
            'frozen_points': 0.25, 'frozen_time': 300, 'frozen_penalty': 0,
        }}
        self.entry.save()
        data = self.client.get(self.data, {'view': 'standings', 'reveal': 1}).json()
        self.assertEqual(data['format'], 'vnoj')
        self.assertEqual(data['rows'][0]['standing'], {
            'points': 0.25, 'penalty': 300, 'tie': 300, 'cells': [{'pending': True, 'points': 0.25}],
        })
        self.assertEqual(data['results'][0], {
            'points': 0.875, 'penalty': 4300, 'tie': 4000, 'order': 0,
            'cells': [{'first': False, 'points': 0.875, 'time': 4000, 'penalty': 1}],
        })

    def test_unfrozen_contest_ignores_old_pending_flags(self):
        self.contest.frozen_last_minutes = 0
        self.contest.save(update_fields=['frozen_last_minutes'])
        data = self.client.get(self.data, {'view': 'standings'}).json()
        self.assertEqual(data['rows'][0]['standing']['points'], 1)
        self.assertNotIn('pending', data['rows'][0]['standing']['cells'][0])

    def test_multiple_pending_cells_and_tied_first_solves_use_consistent_order(self):
        second = create_contest_problem(self.contest, 'triangles', points=1, order=2)
        problem = str(self.problem.pk)
        solved = dict(self.saved[problem], is_frozen=False, frozen_points=1, frozen_tries=3)
        self.entry.format_data = {problem: solved, str(second.pk): self.saved[problem]}
        self.entry.frozen_score = 1
        self.entry.score = 2
        self.entry.save()
        create_contest_participation(
            self.contest, 'two', score=1, frozen_score=1, format_data={problem: solved},
        )
        create_contest_participation(self.contest, 'three', format_data={
            problem: self.saved[problem], str(second.pk): self.saved[problem],
        })
        with self.assertNumQueries(2):
            data = build_resolver_standings(
                self.contest, base_contest_frozen_ranking_queryset(self.contest), reveal=True,
            )
        self.assertEqual([row['name'] for row in data['rows']], ['one', 'two', 'three'])
        self.assertEqual([result['order'] for result in data['results']], [0, 1, 2])
        self.assertEqual(data['rows'][2]['standing']['cells'], [{'pending': True, 'points': 0}] * 2)
        self.assertEqual([cell['first'] for cell in data['results'][0]['cells']], [True, True])
        self.assertFalse(data['results'][1]['cells'][0]['first'])

    def test_frozen_vnoj_requires_an_explicit_pending_count(self):
        self.contest.format_name = 'vnoj'
        self.contest.save(update_fields=['format_name'])
        record = {'time': 5105, 'points': 1, 'penalty': 1}
        for value in [None, -1, '0', False]:
            with self.subTest(pending=value):
                self.entry.format_data = {str(self.problem.pk): dict(record, pending=value)}
                self.entry.save(update_fields=['format_data'])
                response = self.client.get(self.data, {'view': 'standings'})
                self.assertNotContains(response, '5105', status_code=409)

    def test_missing_frozen_score_never_falls_back_to_final_score(self):
        self.entry.format_data = {str(self.problem.pk): {'time': 5105, 'points': 1, 'tries': 3}}
        self.entry.save(update_fields=['format_data'])
        response = self.client.get(self.data, {'view': 'standings'})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(list(response.json()), ['error'])
        self.assertNotContains(response, '5105', status_code=409)

    def test_empty_contest_is_valid(self):
        ended = timezone.now() - timedelta(days=1)
        empty = create_contest('empty', is_visible=True, format_name='icpc', end_time=ended)
        url = reverse('contest_resolver_data', args=[empty.key])
        data = self.client.get(url, {'view': 'standings'}).json()
        self.assertEqual(data['rows'], [])
        self.assertEqual(data['problems'], [])
