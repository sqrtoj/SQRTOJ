from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils.translation import override
from lxml.html import fromstring

from judge.contest_format.icpc import ICPCContestFormat
from judge.models import CombinedContestRanking, Contest
from judge.models.tests.util import create_contest, create_contest_participation, create_contest_problem, \
    create_organization, create_user


class RankingDisplayTestCase(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.contest = create_contest('round', is_visible=True, scoreboard_visibility=Contest.SCOREBOARD_HIDDEN)
        cls.task = create_contest_problem(cls.contest, 'ranges')
        cls.entry = create_contest_participation(cls.contest, 'contestant')
        cls.entry.format_data = {str(cls.task.pk): {
            'points': 100, 'time': 241, 'tries': 3, 'frozen_points': 0, 'frozen_tries': 1, 'is_frozen': True,
        }}

    def test_hidden_scoreboard_has_no_page_or_ajax_fragment_for_guest(self):
        url = reverse('contest_ranking', args=[self.contest.key])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(url, {'raw': 1}).status_code, 404)

    def test_lookup_stays_in_contest_and_totals_have_a_scope(self):
        contest = create_contest('visible', is_visible=True)
        create_contest_problem(contest, 'visible_task')
        create_contest_participation(contest, 'member')
        url = reverse('contest_ranking', args=[contest.key])
        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(response, 'hidden data-local="true"')
        self.assertContains(response, 'id="reveal-participant"')
        self.assertContains(response, '<noscript>Use your browser')
        self.assertNotContains(response, 'action="%s"' % reverse('user_ranking_redirect'))
        self.assertContains(response, 'data-no-organizations')
        self.assertContains(response, 'id="user-member"')
        fragment = self.client.get(url, {'raw': 1})
        self.assertContains(fragment, 'data-ranking-totals', count=1)
        self.assertNotContains(fragment, 'id="user-search"')

    def test_combined_groups_follow_visible_problem_order_and_keep_qualified_codes(self):
        first = create_contest('first', name='Opening round', is_visible=True)
        second = create_contest('second', name='Final round', is_visible=True, start_time=first.start_time)
        empty = create_contest('empty', name='Unused round', is_visible=True)
        create_contest_problem(first, 'repeat', order=2)
        create_contest_problem(first, 'start', order=1)
        create_contest_problem(second, 'repeat')
        create_contest_participation(second, 'member')
        ranking = CombinedContestRanking.objects.create(key='series', name='Series', is_visible=True)
        ranking.contests.add(second, self.contest, first, empty)
        response = self.client.get(ranking.get_absolute_url())
        self.assertContains(response, 'scope="colgroup"', count=2)
        self.assertContains(response, 'scope="colgroup" colspan="2"')
        self.assertContains(response, 'scope="colgroup" colspan="1"')
        self.assertNotContains(response, 'Unused round')
        self.assertNotContains(response, 'round / ranges')
        headings = response.content.decode().split('<thead>')[1].split('</thead>')[0]
        self.assertLess(headings.index('Opening round'), headings.index('Final round'))
        self.assertLess(headings.index('first / start'), headings.index('first / repeat'))
        self.assertLess(headings.index('first / repeat'), headings.index('second / repeat'))
        self.assertNotContains(response, 'data-my-handle')

    def test_cached_table_does_not_include_viewer_controls(self):
        contest = create_contest('visible', is_visible=True, scoreboard_cache_timeout=30)
        participant = create_contest_participation(contest, 'member')
        url = reverse('contest_ranking', args=[contest.key])
        self.client.force_login(participant.user.user)
        self.assertContains(self.client.get(url), 'data-my-handle="member"')
        self.assertNotContains(self.client.get(url, {'raw': 1}), 'data-my-handle')
        self.client.logout()
        self.assertNotContains(self.client.get(url), 'data-my-handle')

    def test_empty_standings_offer_an_exit_without_a_wide_table_or_totals(self):
        contest = create_contest('unused', is_visible=True, csv_ranking='Username,User,Global')
        create_contest_problem(contest, 'task')
        ranking = CombinedContestRanking.objects.create(key='empty', name='Series', is_visible=True)
        ranking.contests.add(contest)
        for route in ('contest_ranking', 'contest_official_ranking'):
            with self.subTest(route=route):
                url = reverse(route, args=[contest.key])
                fragment = self.client.get(url, {'raw': 1})
                self.assertContains(fragment, 'data-ranking-empty')
                self.assertContains(fragment, reverse('contest_view', args=[contest.key]))
                self.assertNotContains(fragment, '<table')
                self.assertNotContains(fragment, 'data-ranking-totals')
                page = self.client.get(url)
                if route == 'contest_ranking':
                    self.assertContains(page, 'show-virtual-participations-checkbox')
                else:
                    self.assertNotContains(page, 'show-virtual-participations-checkbox')
        page = self.client.get(ranking.get_absolute_url())
        self.assertContains(page, 'data-ranking-empty')
        self.assertNotContains(page, 'id="combined-ranking-table" class="users-table')

    def test_unknown_and_unlisted_handles_offer_the_same_retry(self):
        hidden = create_user('unlisted')
        hidden.profile.is_unlisted = True
        hidden.profile.save(update_fields=['is_unlisted'])
        for route, listing in [('user_ranking_redirect', 'user_list'),
                               ('user_contributor_redirect', 'contributors_list')]:
            doc = fromstring(self.client.get(reverse(listing)).content)
            form = doc.get_element_by_id('user-search')
            self.assertEqual(form.get('action'), reverse(route))
            fields = dict(form.form_values())
            self.assertEqual(fields['return_page'], '1')
            for handle in ('unlisted', 'missing', '', '<script>'):
                with self.subTest(route=route, handle=handle):
                    direct = self.client.get(reverse(route), {'handle': handle})
                    self.assertEqual(direct.status_code, 404)
                    retry, = fromstring(direct.content).xpath('//section[@class="message-page"]//a/@href')
                    response = self.client.get(reverse(route), {**fields, 'handle': handle}, follow=True)
                    self.assertEqual(response.redirect_chain, [(retry, 302)])
                    self.assertEqual(response.request['PATH_INFO'], reverse(listing))
                    self.assertContains(response, 'aria-describedby="search-feedback" aria-invalid="true"')
                    self.assertContains(response, 'action="%s"' % reverse(route))
                    self.assertNotContains(response, 'value="<script>"')
                    self.assertNotContains(response, 'id="user-unlisted"')
        response = self.client.get(reverse('user_search_select2_ajax'), {'term': 'unlisted'})
        self.assertEqual(response.json()['results'], [])

    @patch('judge.views.user.UserList.paginate_by', 1)
    @patch('judge.views.user.ContribList.paginate_by', 1)
    def test_retry_preserves_form_page_and_order_but_rejects_stale_pages(self):
        create_user('another')
        for listing, order in [('user_list', 'rating'), ('contributors_list', 'contribution_points')]:
            url = reverse(listing)
            doc = fromstring(self.client.get(url, {'page': 2, 'order': order}).content)
            form = doc.get_element_by_id('user-search')
            fields = dict(form.form_values(), handle='unknown')
            self.assertEqual(fields['return_page'], '2')
            response = self.client.get(form.get('action'), fields)
            self.assertRedirects(response, url + '?order=' + order + '&page=2&missing=unknown#search-handle')
            for raw in ('', '-1', '3', '9' * 100, '//example.org'):
                with self.subTest(listing=listing, page=raw):
                    response = self.client.get(form.get('action'), {**fields, 'return_page': raw})
                    self.assertEqual(response.url, url + '?order=' + order + '&missing=unknown#search-handle')

    def test_the_home_lookup_can_correct_an_unknown_handle_on_the_board(self):
        form = fromstring(self.client.get('/').content).get_element_by_id('user-search')
        fields = dict(form.form_values(), handle='absent')
        self.assertRedirects(self.client.get(form.get('action'), fields),
                             reverse('user_list') + '?missing=absent#search-handle')

    def test_my_rank_links_to_a_listed_profile_on_the_page_without_script(self):
        solver = create_user('Runner')
        for route in ('user_list', 'contributors_list'):
            self.assertNotContains(self.client.get(reverse(route)), 'class="my-rank"')
        self.client.force_login(solver)
        for route in ('user_list', 'contributors_list'):
            doc = fromstring(self.client.get(reverse(route)).content)
            self.assertEqual(doc.xpath('//a[@class="my-rank"]/@href'), ['#user-Runner'])
            self.assertEqual(doc.get_element_by_id('user-Runner').get('tabindex'), '-1')
        solver.profile.is_unlisted = True
        solver.profile.save(update_fields=['is_unlisted'])
        for route in ('user_list', 'contributors_list'):
            self.assertNotContains(self.client.get(reverse(route)), 'class="my-rank"')

    @patch('judge.views.user.UserList.paginate_by', 1)
    @patch('judge.views.user.ContribList.paginate_by', 1)
    def test_rank_shortcuts_preserve_sort_and_null_order_across_pages(self):
        solver = create_user('Runner')
        solver.profile.rating = 2100
        solver.profile.contribution_points = 20
        solver.profile.save(update_fields=['rating', 'contribution_points'])
        self.client.force_login(solver)
        for route, finder, field in [('user_list', 'user_ranking_redirect', 'rating'),
                                     ('contributors_list', 'user_contributor_redirect', 'contribution_points')]:
            path = reverse(route)
            doc = fromstring(self.client.get(path, {'order': field}).content)
            shortcut, = doc.xpath('//a[@class="my-rank"]/@href')
            self.assertEqual(shortcut, reverse(finder) + '?handle=Runner&order=' + field)
            self.assertEqual(doc.xpath('//form[@id="user-search"]/input[@name="order"]/@value'), [field])
            result = self.client.get(shortcut)
            self.assertEqual(result.url, path + '?order=' + field + '&page=2#user-Runner')
            self.assertContains(self.client.get(result.url), 'id="user-Runner"')
            fallback = self.client.get(reverse(finder), {'order': '--' + field, 'handle': 'Runner'})
            self.assertEqual(fallback.url, path + '#user-Runner')
        result = self.client.get(reverse('user_ranking_redirect'), {'order': 'rating', 'handle': 'contestant'})
        self.assertEqual(result.url, reverse('user_list') + '?order=rating#user-contestant')

    @patch('judge.views.user.UserList.paginate_by', 1)
    @patch('judge.views.user.ContribList.paginate_by', 1)
    def test_find_uses_the_canonical_handle_and_rank_order_for_ties(self):
        solver = create_user('NewSolver')
        for route, listing in [('user_ranking_redirect', 'user_list'),
                               ('user_contributor_redirect', 'contributors_list')]:
            response = self.client.get(reverse(route), {'handle': '  newsolver '})
            self.assertEqual(response.url, '%s?page=2#user-NewSolver' % reverse(listing))
            doc = fromstring(self.client.get(response.url).content)
            self.assertEqual(doc.get_element_by_id('user-NewSolver').xpath('td[@class="rank-cell"]/text()'), ['1'])
        solver.profile.rating = 0
        solver.profile.save(update_fields=['rating'])
        self.assertRedirects(self.client.get(reverse('user_ranking_redirect'), {'handle': 'NewSolver'}),
                             reverse('user_list') + '#user-NewSolver')

    @patch('judge.views.user.UserList.paginate_by', 2)
    def test_ties_carry_over_to_the_next_page_but_do_not_shift_the_next_score(self):
        hidden = create_user('hidden')
        hidden.profile.is_unlisted = True
        hidden.profile.save(update_fields=['is_unlisted'])
        create_user('tied')
        create_user('another')
        solver = create_user('rated')
        solver.profile.rating = 1800
        solver.profile.save(update_fields=['rating'])
        page = self.client.get(reverse('user_list'), {'page': 2, 'order': 'rating'}, HTTP_ACCEPT_LANGUAGE='en')
        doc = fromstring(page.content)
        self.assertEqual(doc.xpath('//td[@class="rank-cell"]/text()'), ['1', '4'])
        previous = doc.xpath('//a[@aria-label="Previous page"]/@href')
        self.assertEqual(previous, [reverse('user_list') + '?order=rating'] * 2)

    def test_icpc_frozen_cell_only_uses_visible_attempts(self):
        scoring = ICPCContestFormat(self.contest, None)
        with override('en'):
            frozen = scoring.display_user_problem(self.entry, self.task, {}, frozen=True)
            self.assertIn('Tried, pending', frozen)
            self.assertIn('1 try', frozen)
            self.assertNotIn('solving-time', frozen)
            self.assertNotIn('3 tries', frozen)
            first = scoring.display_user_problem(self.entry, self.task, {str(self.task.pk): self.entry.pk})
            self.assertIn('Solved first', first)
            self.assertIn('3 tries', first)
            self.assertIn('aria-hidden="true"', first)

    def test_sort_keeps_unlisted_memberships_out_of_public_table(self):
        solver = create_user('member')
        hidden = create_organization('unlisted', is_unlisted=True)
        solver.profile.organizations.add(hidden)
        blue = create_organization('blue', is_unlisted=False)
        amber = create_organization('amber', is_unlisted=False)
        url = reverse('organization_list')
        response = self.client.get(url, {'order': 'name'})
        self.assertEqual(list(response.context_data['organizations']), [amber, blue])
        self.assertNotContains(response, hidden.get_absolute_url())
        self.client.force_login(solver)
        response = self.client.get(url, {'order': '-name'})
        self.assertEqual(list(response.context_data['organizations']), [blue, amber])
        self.assertEqual(list(response.context_data['my_organizations']), [hidden])


class OrganizationRankingTestCase(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.outsider = create_user('elsewhere')
        cls.hidden = create_user('hidden')
        cls.hidden.profile.is_unlisted = True
        cls.hidden.profile.save(update_fields=['is_unlisted'])
        cls.owner = create_user('manager')
        cls.member = create_user('Runner')
        cls.member.profile.username_display_override = 'Run & learn'
        cls.member.profile.save(update_fields=['username_display_override'])
        cls.club = create_organization('club', admins=['manager'])
        cls.club.members.add(cls.member.profile, cls.hidden.profile)
        cls.roster = cls.club.get_users_url()
        cls.find = reverse('organization_member_find', args=[cls.club.slug])
        cls.suggest = reverse('organization_member_suggestions', args=[cls.club.slug])

    def test_only_members_and_managers_can_search_the_roster(self):
        for user in (None, self.outsider):
            if user:
                self.client.force_login(user)
            page = self.client.get(self.roster)
            self.assertContains(page, 'id="user-Runner"')
            self.assertNotContains(page, 'id="user-hidden"')
            self.assertNotContains(page, 'id="user-search"')
            for endpoint in (self.find, self.suggest):
                self.assertEqual(self.client.get(endpoint, {'term': 'Runner', 'handle': 'Runner'}).status_code, 403)
        staff = create_user('staff', user_permissions=['edit_all_organization'])
        for user in (self.owner, self.member, staff):
            self.client.force_login(user)
            page = self.client.get(self.roster)
            self.assertContains(page, 'data-url="%s"' % self.suggest)
            self.assertContains(page, 'action="%s"' % self.find)
            self.assertNotContains(page, reverse('user_search_select2_ajax'))
            self.assertContains(page, 'class="my-rank"', count=int(user != staff))
            self.assertContains(page, 'class="kick-form"', count=int(user != self.member))
            if user != self.member:
                self.assertContains(page, 'method="post" class="kick-form"')
                self.assertContains(page, 'data-confirm=')
            response = self.client.get(self.suggest, {'term': ' RuN '})
            self.assertEqual(response.json()['results'], [{'id': 'Runner', 'text': 'Run & learn'}])

    def test_search_cannot_return_outside_or_unlisted_profiles(self):
        self.client.force_login(self.owner)
        for handle in ('', 'hidden', 'elsewhere', '<other>'):
            self.assertEqual(self.client.get(self.suggest, {'term': handle}).json(), {'results': []})
            result = self.client.get(self.find, {'handle': handle, 'order': 'rating'})
            self.assertTrue(result.url.startswith(self.roster + '?order=rating&missing='))
            self.assertTrue(result.url.endswith('#search-handle'))
            doc = fromstring(self.client.get(result.url).content)
            self.assertEqual(doc.get_element_by_id('search-handle').get('value'), handle)
            self.assertEqual(doc.get_element_by_id('search-handle').get('aria-invalid'), 'true')
            self.assertEqual(doc.xpath('//form[@id="user-search"]/@action'), [self.find])
        self.client.force_login(self.hidden)
        self.assertNotContains(self.client.get(self.roster), 'class="my-rank"')
        self.club.members.remove(self.hidden.profile)
        self.assertEqual(self.client.get(self.suggest, {'term': 'Run'}).status_code, 403)

    @patch('judge.views.organization.OrganizationUsers.paginate_by', 2)
    def test_scoped_sort_includes_only_listed_members_in_ties_and_page_numbers(self):
        third = create_user('third')
        rated = create_user('rated')
        rated.profile.rating = 2100
        rated.profile.save(update_fields=['rating'])
        self.club.members.add(third.profile, rated.profile)
        self.client.force_login(third)
        doc = fromstring(self.client.get(self.roster, {'order': 'rating'}).content)
        self.assertEqual(doc.xpath('//a[@class="my-rank"]/@href'), [self.find + '?handle=third&order=rating'])
        result = self.client.get(self.find, {'handle': ' THIRD ', 'order': 'rating'})
        self.assertEqual(result.url, self.roster + '?order=rating&page=2#user-third')
        doc = fromstring(self.client.get(result.url, HTTP_ACCEPT_LANGUAGE='en').content)
        self.assertEqual(doc.xpath('//td[@class="rank-cell"]/text()'), ['1', '4'])
        self.assertEqual(doc.xpath('//a[@class="my-rank"]/@href'), ['#user-third'])
        self.assertEqual(doc.xpath('//a[@aria-label="Previous page"]/@href'), [self.roster + '?order=rating'] * 2)
        result = self.client.get(self.find, {'handle': 'runner', 'order': '-rating'})
        self.assertEqual(result.url, self.roster + '?order=-rating&page=2#user-Runner')
        doc = fromstring(self.client.get(result.url).content)
        self.assertEqual(doc.xpath('//td[@class="rank-cell"]/text()'), ['2', '2'])
        invalid = self.client.get(self.find, {'handle': 'Runner', 'order': '--rating'})
        self.assertEqual(invalid.url, self.roster + '#user-Runner')
