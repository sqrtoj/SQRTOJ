from datetime import date

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse
from lxml.html import fromstring

from judge.models import OrganizationMonthlyUsage, OrganizationRequest
from judge.models.tests.util import create_blogpost, create_organization, create_user


class OrganizationJourneyTestCase(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.owner = create_user('owner')
        cls.member = create_user('member')
        cls.visitor = create_user('visitor')
        cls.club = create_organization('club', admins=['owner'], is_unlisted=False)
        cls.other = create_organization('other', is_open=True)
        cls.member.profile.organizations.add(cls.club)
        cls.application = reverse('request_organization', args=[cls.club.slug])
        cls.pending = reverse('organization_requests_pending', args=[cls.club.slug])
        cls.log = reverse('organization_requests_log', args=[cls.club.slug])
        cls.usage = reverse('organization_monthly_usage', args=[cls.club.slug])
        cls.kick = reverse('organization_user_kick', args=[cls.club.slug])

    def submit_request(self, reason='Study group'):
        self.client.force_login(self.visitor)
        response = self.client.post(self.application, {'reason': reason})
        entry = self.club.requests.get(user=self.visitor.profile, state='P')
        path = reverse('request_organization_detail', args=[self.club.slug, entry.pk])
        self.assertRedirects(response, path)
        return entry, path

    def test_rename_keeps_the_saved_destination_until_the_organization_is_valid(self):
        self.client.force_login(self.owner)
        url = reverse('edit_organization', args=[self.club.slug])
        data = {'name': 'Study group', 'slug': 'study', 'admins': [self.owner.profile.pk]}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context_data['form'].errors), ['about'])
        doc = fromstring(response.content)
        self.assertEqual(doc.xpath('//div[@class="editor-actions"]/a/@href'), [self.club.get_absolute_url()])
        self.assertEqual(doc.xpath('//form[@data-unsaved]//input[@name="slug"]/@value'), ['study'])
        self.assertIn(self.club.name, doc.xpath('string(//main//h1)'))
        data['about'] = 'A study group'
        saved = self.client.post(url, data)
        self.club.refresh_from_db()
        self.assertEqual(self.club.slug, 'study')
        self.assertRedirects(saved, self.club.get_absolute_url(), fetch_redirect_response=False)
        self.assertEqual(list(self.club.admins.all()), [self.owner.profile])

    def decide(self, entry, state, delete=False):
        self.client.force_login(self.owner)
        fields = {
            'form-TOTAL_FORMS': '1', 'form-INITIAL_FORMS': '1',
            'form-0-id': str(entry.pk), 'form-0-state': state,
        }
        if delete:
            fields['form-0-DELETE'] = 'on'
        return self.client.post(self.pending, fields, HTTP_ACCEPT_LANGUAGE='en')

    @override_settings(VNOJ_ORGANIZATION_ADMIN_LIMIT=1)
    def test_creation_limit_links_only_managed_organizations_at_and_above_the_limit(self):
        creator = create_user('creator', user_permissions=['add_organization'])
        self.client.force_login(creator)
        path = reverse('organization_create')
        self.assertEqual(self.client.get(path).status_code, 200)
        for name in ('first', 'second'):
            organization = create_organization(name, admins=['creator'])
            page = self.client.get(path, HTTP_ACCEPT_LANGUAGE='en')
            self.assertContains(page, '<h1 id="message-title">', count=1, status_code=403)
            self.assertContains(page, 'limit of 1 organization.', status_code=403)
            self.assertContains(page, 'href="%s"' % organization.get_absolute_url(), status_code=403)
            self.assertNotContains(page, self.club.get_absolute_url(), status_code=403)
            self.assertContains(page, 'href="%s"' % reverse('organization_list'), status_code=403)

    @override_settings(VNOJ_ORGANIZATION_ADMIN_LIMIT=0)
    def test_zero_limit_keeps_an_exit_without_an_empty_list(self):
        self.client.force_login(create_user('creator', user_permissions=['add_organization']))
        path = reverse('organization_create')
        page = self.client.get(path, HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(page, 'Organization creation is disabled', status_code=403)
        self.assertNotContains(page, 'Organizations you manage', status_code=403)
        self.assertContains(page, 'href="%s"' % reverse('organization_list'), status_code=403)
        self.client.force_login(create_user('exempt', user_permissions=['add_organization', 'spam_organization']))
        self.assertEqual(self.client.get(path).status_code, 200)

    def test_staff_edit_link_requires_access_to_this_organization(self):
        staff = create_user('staff', is_staff=True, user_permissions=['change_organization'])
        self.client.force_login(staff)
        url = self.club.get_absolute_url()
        change = reverse('admin:judge_organization_change', args=[self.club.pk])
        self.assertNotContains(self.client.get(url), change)
        self.club.admins.add(staff.profile)
        self.assertContains(self.client.get(url), change)
        self.assertEqual(self.client.get(change).status_code, 200)
        staff.is_staff = False
        staff.save(update_fields=['is_staff'])
        public = self.client.get(url)
        self.assertNotContains(public, change)
        self.assertContains(public, reverse('edit_organization', args=[self.club.slug]))

    def test_navigation_and_direct_urls_have_the_same_visibility(self):
        article = create_blogpost('members', visible=True, organization=self.club)
        draft = create_blogpost('draft', visible=False, organization=self.club)
        editor = create_user('editor', user_permissions=['see_organization_problem'])
        for user in (None, self.visitor, editor, self.member, self.owner):
            if user:
                self.client.force_login(user)
            member = user in (self.member, self.owner)
            page = self.client.get(self.club.get_absolute_url())
            self.assertContains(page, 'href="%s"' % article.get_absolute_url(), count=int(member))
            self.assertNotContains(page, draft.get_absolute_url())
            for section in ('problem', 'contest', 'submission'):
                with self.subTest(user=user, section=section):
                    path = reverse(section + '_list_organization', args=[self.club.slug])
                    allowed = member or (user == editor and section == 'problem')
                    self.assertContains(page, 'href="%s"' % path, count=int(allowed))
                    self.assertEqual(self.client.get(path).status_code, 200 if allowed else 403)

    def test_member_links_start_with_the_visible_count_and_identify_the_list(self):
        club = self.club
        club.refresh_from_db()
        for path, label in ((reverse('organization_list'), 'Members · club'),
                            (club.get_absolute_url(), 'Members')):
            with self.subTest(path=path):
                page = self.client.get(path, HTTP_ACCEPT_LANGUAGE='en')
                self.assertContains(
                    page, '<a href="%s">%s <span class="visually-hidden">%s</span></a>' %
                    (club.get_users_url(), club.member_count, label), html=True,
                )

    def test_empty_lists_offer_a_return_to_this_organization_and_reset_in_scope(self):
        self.client.force_login(self.member)
        for section in ('problem', 'contest'):
            with self.subTest(section=section):
                url = reverse(section + '_list_organization', args=[self.club.slug])
                empty = self.client.get(url, HTTP_ACCEPT_LANGUAGE='en')
                self.assertContains(empty, 'This organization has no %ss yet.' % section, count=1)
                self.assertContains(empty, 'Back to organization')
                filtered = self.client.get(url, {'search': 'absent'}, HTTP_ACCEPT_LANGUAGE='en')
                self.assertNotContains(filtered, 'This organization has no')
                self.assertContains(filtered, 'Clear filters' if section == 'problem' else 'Reset')
                self.assertContains(filtered, 'action="%s"' % url)

    def test_request_keeps_long_text_private_and_avoids_duplicates(self):
        reason = 'Long line\n' + 'a' * 400 + '<description>'
        self.assertRedirects(self.client.get(self.application), reverse('auth_login') + '?next=' + self.application)
        self.client.force_login(self.visitor)
        self.assertContains(self.client.post(self.application, {'reason': ' '}), 'aria-invalid="true"')
        entry, path = self.submit_request(reason)
        self.assertEqual(str(entry), '@visitor · club')
        self.assertContains(self.client.get(path), 'a' * 400 + '&lt;description&gt;')
        self.assertContains(self.client.get(self.club.get_absolute_url()), path)
        self.assertRedirects(self.client.get(self.application), path)
        self.assertRedirects(self.client.post(self.application, {'reason': 'Again'}), path)
        self.assertEqual(self.club.requests.count(), 1)
        entry.refresh_from_db()
        self.assertEqual(entry.reason, reason)
        for url in (self.log, self.pending, self.usage):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.get(reverse('request_organization_detail', args=['other', entry.pk])).status_code,
                         404)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(path), self.pending + '#request-%s' % entry.pk)

    def test_approval_is_final_when_an_old_form_is_submitted(self):
        entry, path = self.submit_request()
        self.assertRedirects(self.decide(entry, 'A'), self.pending)
        self.assertIn(self.visitor.profile, self.club)
        self.assertContains(self.client.get(self.log), path)
        response = self.decide(entry, 'R')
        self.assertContains(response, 'review the current', status_code=200)
        self.assertNotContains(response, 'data-unsaved')
        entry.refresh_from_db()
        self.assertEqual(entry.state, 'A')
        self.assertIn(self.visitor.profile, self.club)

    def test_approval_checks_capacity_and_excludes_deleted_entries(self):
        entry, path = self.submit_request()
        self.club.slots = self.club.members.count()
        self.club.save(update_fields=['slots'])
        rejected = self.decide(entry, 'A')
        self.assertContains(rejected, 'cannot approve')
        self.assertContains(rejected, 'data-unsaved', count=1)
        self.assertContains(rejected, 'data-confirm-delete=')
        self.assertNotIn(self.visitor.profile, self.club)
        self.assertRedirects(self.decide(entry, 'A', delete=True), self.pending)
        self.assertFalse(OrganizationRequest.objects.filter(pk=entry.pk).exists())
        self.assertNotIn(self.visitor.profile, self.club)
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_rejected_request_can_be_replaced_without_editing_history(self):
        entry, path = self.submit_request()
        self.assertRedirects(self.decide(entry, 'R'), self.pending)
        self.assertContains(self.client.get(reverse('organization_requests_rejected', args=['club'])), path)
        replacement, _ = self.submit_request('New reason')
        self.assertNotEqual(replacement.pk, entry.pk)
        self.assertEqual(self.club.requests.count(), 2)

    def test_join_leave_and_admin_removal(self):
        join = reverse('join_organization', args=['other'])
        leave = reverse('leave_organization', args=['other'])
        self.client.force_login(self.visitor)
        self.assertEqual(self.client.get(join).status_code, 405)
        self.assertRedirects(self.client.post(join), self.other.get_absolute_url())
        self.assertIn(self.visitor.profile, self.other)
        self.assertRedirects(self.client.post(leave), self.other.get_absolute_url())
        self.assertNotIn(self.visitor.profile, self.other)
        self.assertEqual(self.client.post(self.kick, {'user': self.member.profile.pk}).status_code, 403)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(self.kick, {'user': 'invalid'}).status_code, 400)
        self.assertEqual(self.client.post(self.kick, {'user': self.owner.profile.pk}).status_code, 400)
        self.client.post(reverse('leave_organization', args=['club']))
        self.assertIn(self.owner.profile, self.club)
        self.assertRedirects(self.client.post(self.kick, {'user': self.member.profile.pk}), self.club.get_users_url())
        self.assertNotIn(self.member.profile, self.club)

    @override_settings(ALLOWED_HOSTS=['.example.org', 'testserver'],
                       MIDDLEWARE=(*settings.MIDDLEWARE, 'judge.middleware.OrganizationSubdomainMiddleware'),
                       VNOJ_IGNORED_ORGANIZATION_SUBDOMAINS=['testserver'])
    def test_membership_routes_preserve_subdomain_scope(self):
        entry, path = self.submit_request()
        self.assertEqual(self.client.get(path, HTTP_HOST='club.example.org').status_code, 200)
        for url in (self.application, path):
            self.assertEqual(self.client.get(url, HTTP_HOST='other.example.org').status_code, 403)
        self.client.force_login(self.owner)
        for url in (self.pending, self.log, self.usage, self.club.get_absolute_url()):
            self.assertEqual(self.client.get(url, HTTP_HOST='other.example.org').status_code, 403)
        self.assertEqual(self.client.post(self.pending, HTTP_HOST='other.example.org').status_code, 403)
        entry.refresh_from_db()
        self.assertEqual(entry.state, 'P')

    @override_settings(VNOJ_MONTHLY_FREE_CREDIT=3600, VNOJ_PRICE_PER_HOUR=12)
    def test_usage_displays_historical_calendar_months_and_current_period(self):
        self.client.force_login(self.owner)
        for month, seconds in [(1, 0), (2, 5400)]:
            OrganizationMonthlyUsage.objects.create(organization=self.club, time=date(2025, month, 1),
                                                    consumed_credit=seconds)
        OrganizationMonthlyUsage.objects.create(organization=self.other, time=date(2024, 11, 1), consumed_credit=5000)
        page = self.client.get(self.usage, HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(page, 'datetime="2025-02-01">02/2025')
        self.assertNotContains(page, '11/2024')
        self.assertEqual([m['cost'] for m in page.context_data['months']], [0, 6, 0])
        self.assertEqual(page.context_data['peak_hours'], 1.5)
