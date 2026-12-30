from datetime import datetime, timedelta
from unittest.mock import patch

from django.db import connection
from django.db.models.functions import TruncDate
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from judge.models import Judge, Language, Problem, RuntimeVersion, Submission
from judge.models.tests.util import create_contest, create_problem, create_user
from judge.views.stats import MAX_STATS_SPAN


class JudgeStatusTestCase(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.language = Language.objects.get(key='CPP17')
        cls.staff = create_user('operator', is_staff=True)

    def test_empty_status_and_runtime_pages(self):
        for name in ('status_all', 'status_table', 'runtime_list', 'version_matrix'):
            response = self.client.get(reverse(name), HTTP_ACCEPT_LANGUAGE='en')
            self.assertContains(response, 'no judges' if name.startswith('status_') else 'No runtime versions')

    def test_runtime_disclosures_keep_judge_visibility(self):
        judge = Judge.objects.create(name='public-node', online=True)
        Judge.objects.create(name='offline-node')
        judge.runtimes.add(self.language)
        RuntimeVersion.objects.create(judge=judge, language=self.language, name='g++', version='13.2')
        for name in ('status_all', 'status_table'):
            response = self.client.get(reverse(name))
            self.assertContains(response, 'public-node')
            self.assertContains(response, '<summary id="runtimes-%s"' % judge.pk)
            self.assertContains(response, 'g++ 13.2')
            self.assertNotContains(response, 'javascript:void')
            self.assertNotContains(response, 'offline-node')
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse('status_table')), 'offline-node')

    def test_versions_have_text_labels_for_outdated_runtimes(self):
        for name, version in [('first', '12.1'), ('second', '13.2')]:
            judge = Judge.objects.create(name=name, online=True)
            judge.runtimes.add(self.language)
            RuntimeVersion.objects.create(judge=judge, language=self.language, name='g++', version=version)
        response = self.client.get(reverse('version_matrix'), HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(response, 'Older version', count=1)
        self.assertContains(response, 'scope="row"')
        self.assertContains(response, 'data-scrollable')


class SiteStatisticsTestCase(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.user = create_user('admin', is_superuser=True, is_staff=True)
        cls.start = datetime(2025, 1, 1, 16, 59, 59, tzinfo=timezone.utc)
        cls.url = reverse('stats_data_all')
        cls.page = reverse('status_oj')

    def request_stats(self, duration=timedelta(seconds=1), offset=420):
        return self.client.post(self.url, {
            'start_date': self.start.isoformat(),
            'end_date': (self.start + duration).isoformat(),
            'utc_offset': offset,
        }, HTTP_ACCEPT_LANGUAGE='en')

    def test_restricted_page_and_json(self):
        for username in (None, 'staff'):
            if username:
                self.client.force_login(create_user(username, is_staff=True))
            self.assertContains(self.client.get(self.page), reverse('home'), status_code=403)
            self.assertEqual(self.request_stats().status_code, 403)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        page = self.client.get(self.page)
        self.assertContains(page, 'step="1"', count=2)
        self.assertContains(page, 'data-limit="%s"' % MAX_STATS_SPAN.days)
        self.assertNotContains(page, '<canvas')
        self.assertNotContains(page, 'daterangepicker')

    def test_bounds(self):
        self.client.force_login(self.user)
        self.assertEqual(self.request_stats(MAX_STATS_SPAN, -840).status_code, 200)
        self.assertEqual(self.request_stats(MAX_STATS_SPAN + timedelta(seconds=1)).status_code, 400)
        self.assertEqual(self.request_stats(timedelta(seconds=-1)).status_code, 400)
        self.assertEqual(self.request_stats(offset=841).status_code, 400)
        self.assertEqual(self.request_stats(offset='bad').status_code, 400)

    def test_daily_counts_include_pending_and_zero_queue_time(self):
        self.client.force_login(self.user)
        problem = create_problem('sample', is_organization_private=True)
        language = Language.objects.get(key='CPP17')
        for index, (status, result) in enumerate([('D', 'AC'), ('QU', None), ('D', 'WA')]):
            entry = Submission.objects.create(user=self.user.profile, problem=problem, language=language,
                                              result=result, status=status)
            date = self.start + timedelta(seconds=index)
            Submission.objects.filter(pk=entry.pk).update(date=date, judged_date=date if result else None)

        data = self.request_stats().json()
        for series in ('by_day', 'org_by_day'):
            self.assertEqual(data[series]['labels'], ['2025-01-01', '2025-01-02'])
            daily = {row['label']: row['data'] for row in data[series]['datasets']}
            self.assertEqual(daily['AC'], [1, 0])
            self.assertEqual(daily['Pending'], [0, 1])
            self.assertEqual(daily['WA'], [0, 0])
        self.assertEqual(sum(data['result']['datasets'][0]['data']), 2)
        self.assertEqual(sum(data['by_language']['datasets'][0]['data']), 2)
        self.assertEqual(data['queue_time']['datasets'][0]['data'][0], 1)

    def test_named_zone_uses_the_historical_offset_for_submissions_and_problems(self):
        self.client.force_login(self.user)
        date = datetime(2025, 6, 30, 4, 30, tzinfo=timezone.utc)
        problem = create_problem('summer', is_organization_private=True)
        Problem.objects.filter(pk=problem.pk).update(date=date)
        entry = Submission.objects.create(user=self.user.profile, problem=problem,
                                          language=Language.objects.get(key='CPP17'), status='D', result='WA')
        Submission.objects.filter(pk=entry.pk).update(date=date)
        params = {'start_date': (date - timedelta(hours=1)).isoformat(), 'end_date': date.isoformat(),
                  'utc_offset': -300, 'timezone': 'America/Toronto'}
        for tables in (connection.features.has_zoneinfo_database, False):
            with patch.object(connection.features, 'has_zoneinfo_database', tables):
                data = self.client.post(self.url, params).json()
                for key in ('by_day', 'org_by_day'):
                    self.assertEqual(data[key]['labels'], ['2025-06-29', '2025-06-30'])
                    rows = {row['code']: row['data'] for row in data[key]['datasets']}
                    self.assertEqual(rows['WA'], [0, 1])
                self.assertEqual(rows['PROBLEMS'], [0, 1])
        del params['timezone']
        self.assertEqual(self.client.post(self.url, params).json()['by_day']['labels'], ['2025-06-29'])

    def test_bad_zones_or_ambiguous_fields_never_silently_use_the_current_offset(self):
        self.client.force_login(self.user)
        params = {'start_date': self.start.isoformat(), 'end_date': self.start.isoformat(), 'utc_offset': 0}
        for invalid in [{'timezone': 'Unknown/City'}, {'timezone': ''}, {'timezone': ['UTC', 'Europe/London']},
                        {'start_date': [params['start_date']] * 2}, {'end_date': '2025-10-09T24:00:00Z'}]:
            self.assertEqual(self.client.post(self.url, {**params, **invalid}).status_code, 400)
        del params['utc_offset']
        self.assertEqual(self.client.post(self.url, {**params, 'timezone': 'Asia/Ho_Chi_Minh'}).status_code, 200)

    def test_missing_database_zone_keeps_the_report_and_all_breakdowns_consistent(self):
        self.client.force_login(self.user)
        params = {'start_date': self.start.isoformat(), 'end_date': (self.start + timedelta(seconds=1)).isoformat(),
                  'timezone': 'Asia/Ho_Chi_Minh'}
        with patch.object(connection.features, 'has_zoneinfo_database', True), \
                patch.object(TruncDate, 'get_tzname', return_value='Missing/City'):
            empty = self.client.post(self.url, params).json()
            self.assertEqual(empty['by_day']['labels'], ['2025-01-01', '2025-01-02'])
            self.assertFalse(empty['by_language']['labels'])
            problem = create_problem('sample', is_organization_private=True)
            Problem.objects.filter(pk=problem.pk).update(date=self.start)
            language = Language.objects.get(key='CPP17')
            for seconds, result in ((0, 'AC'), (1, 'WA'), (1, 'WA')):
                entry = Submission.objects.create(user=self.user.profile, problem=problem, language=language,
                                                  status='D', result=result)
                Submission.objects.filter(pk=entry.pk).update(date=self.start + timedelta(seconds=seconds))
            data = self.client.post(self.url, params).json()
        for key in ('by_day', 'org_by_day'):
            rows = {row['code']: row['data'] for row in data[key]['datasets']}
            self.assertEqual(rows['AC'], [1, 0])
            self.assertEqual(rows['WA'], [0, 2])
        self.assertEqual(rows['PROBLEMS'], [1, 0])
        self.assertEqual(data['by_language']['datasets'][0]['data'], [3])

    def test_verdict_breakdown_matches_history_and_ignores_stale_results(self):
        self.client.force_login(self.user)
        language = Language.objects.get(key='CPP17')
        problem = create_problem('public', is_public=True)
        contest = create_contest('team', is_organization_private=True)
        examples = [('D', 'AC', 100), ('D', 'AC', 50), ('D', 'WA', 50), ('G', 'AC', 100), ('P', 'WA', 0),
                    ('QU', None, 0), ('D', 'RTE', 10), ('CE', 'AC', 0), ('D', None, 0), ('D', 'SC', 0)]
        for index, (status, result, points) in enumerate(examples):
            attempt = Submission.objects.create(
                user=self.user.profile, problem=problem, language=language, status=status, result=result,
                case_points=points, case_total=100, contest_object=contest if index in (1, 3) else None,
            )
            Submission.objects.filter(pk=attempt.pk).update(date=self.start)
        report = self.request_stats().json()
        counts = {row['code']: sum(row['data']) for row in report['by_day']['datasets']}
        history = self.client.get(reverse('all_submissions'), {'problem': 'public', 'results': ''}).json()
        self.assertEqual(counts, {entry['code']: entry['count'] for entry in history['categories']})
        self.assertEqual(counts, {'AC': 1, 'PA': 1, 'WA': 1, 'PENDING': 3, 'ERR': 1, 'CE': 1, 'OTHER': 2, 'TLE': 0})
        self.assertEqual(sum(report['by_language']['datasets'][0]['data']), len(examples))
        result = report['result']
        self.assertIn('Partial score', result['labels'])
        self.assertIn('Runtime Error', result['labels'])
        for code, total in counts.items():
            parts = zip(result['groups'], result['datasets'][0]['data'])
            self.assertEqual(sum(value for key, value in parts if key == code), total)
        org = {row['code']: sum(row['data']) for row in report['org_by_day']['datasets']}
        self.assertEqual(sum(org.values()), 2)
        self.assertEqual((org['PA'], org['PENDING']), (1, 1))

    def test_queue_intervals_count_zero_and_boundaries_but_not_rejudges(self):
        self.client.force_login(self.user)
        language = Language.objects.get(key='CPP17')
        problem = create_problem('queue')
        for seconds in (-1, 0, 1, 1.000001, 2, 31, 600, 601, None):
            attempt = Submission.objects.create(user=self.user.profile, problem=problem, language=language)
            judged = self.start + timedelta(seconds=seconds) if seconds is not None else None
            Submission.objects.filter(pk=attempt.pk).update(
                date=self.start, judged_date=judged, rejudged_date=judged if seconds == 31 else None,
            )
        data = self.request_stats().json()
        self.assertEqual(data['queue_time']['datasets'][0]['data'], [2, 2, 0, 0, 0, 0, 0, 0, 1, 1])
