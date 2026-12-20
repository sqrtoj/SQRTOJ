from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.admin.models import ADDITION, DELETION, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.forms import Media
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from lxml.html import fromstring

from judge.models import ContestAnnouncement, ContestSubmission, Judge, Language, Submission, SubmissionSource, \
    Ticket, TicketMessage
from judge.models.tests.util import create_contest, create_contest_participation, create_contest_problem, \
    create_problem, create_user
from judge.templatetags.admin_navigation import admin_navigation, staff_media


class StaffWorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = create_user('owner', is_staff=True, is_superuser=True)
        cls.editor = create_user('editor', is_staff=True, user_permissions=['edit_own_problem'])
        cls.problem = create_problem('routes', authors=['editor'], is_public=True)
        cls.home = reverse('admin:index')
        cls.problems = reverse('admin:judge_problem_changelist')
        cls.change = reverse('admin:judge_problem_change', args=[cls.problem.pk])

    def setUp(self):
        self.client.force_login(self.owner)

    def test_signed_out_and_unprivileged_users_have_no_staff_shortcuts(self):
        self.client.logout()
        response = self.client.get(self.change, follow=True)
        self.assertContains(response, 'id="login-form"')
        self.assertContains(response, 'name="next" value="%s"' % self.change)
        self.assertNotContains(response, 'class="staff-links"')
        self.client.force_login(create_user('noaccess', is_staff=True))
        response = self.client.get(self.home)
        self.assertNotContains(response, 'data-model=')
        self.assertNotContains(response, 'class="directory-search"')
        self.assertNotContains(response, self.problems)

    def test_permissions_determine_links_and_add_actions(self):
        self.client.force_login(self.editor)
        response = self.client.get(self.home)
        self.assertContains(response, self.problems)
        self.assertNotContains(response, reverse('admin:judge_problem_add'))
        self.assertNotContains(response, reverse('admin:judge_contest_changelist'))
        self.assertNotContains(response, reverse('admin:auth_user_changelist'))
        listing = self.client.get(self.problems)
        self.assertNotContains(listing, 'class="addlink"')
        self.assertNotContains(listing, 'name="action"')
        self.assertNotContains(listing, 'id="action-toggle"')

    def test_ticket_editor_shows_the_subject_and_loads_inline_editors_immediately(self):
        ticket = Ticket.objects.create(user=self.editor.profile, title='Sample mismatch', linked_item=self.problem)
        message = TicketMessage.objects.create(ticket=ticket, user=self.editor.profile, body='Check example 2')
        self.assertEqual(str(ticket), f'#{ticket.pk} · Sample mismatch')
        self.assertEqual(str(message), f'#{message.pk}')
        response = self.client.get(reverse('admin:judge_ticket_change', args=[ticket.pk]))
        self.assertContains(response, 'martor/js/martor.js', count=1)
        self.assertContains(response, 'select-fields.js', count=1)
        self.assertNotContains(response, 'vendor/xregexp/')
        self.assertNotContains(response, 'admin/js/urlify.js')
        self.assertContains(response, 'admin/js/inlines.js')
        self.assertNotContains(response, 'markdown-on-demand.js')
        doc = fromstring(response.content)
        self.assertEqual(doc.xpath('string(//main/h1)'), str(ticket))
        self.assertTrue(doc.xpath('//head/link[@rel="preload" and @as="font" and contains(@href, "bricolage")]'))
        self.assertTrue(doc.xpath('//details[@class="section-picker" and @data-multiple]'))
        self.assertTrue(doc.xpath('//select[@name="assignees" and @multiple and @data-allow-clear="false"]'))
        field, = doc.xpath('//*[@data-field-name="messages-0-body" and not(@data-deferred)]'
                           '//textarea[@name="messages-0-body"]')
        self.assertEqual(field.text.removeprefix('\n'), message.body)

    def test_only_slug_forms_need_the_slug_libraries(self):
        for url in (self.change, self.problems, reverse('admin:judge_blogpost_changelist')):
            response = self.client.get(url)
            self.assertNotContains(response, 'vendor/xregexp/')
            self.assertNotContains(response, 'admin/js/urlify.js')
            self.assertNotContains(response, 'admin/js/prepopulate.js')
            self.assertContains(response, 'admin/js/core.js', count=1)
        for model in ('organization', 'blogpost'):
            response = self.client.get(reverse('admin:judge_%s_add' % model))
            self.assertContains(response, 'admin/js/urlify.js', count=1)
            self.assertContains(response, 'admin/js/prepopulate.js', count=1)
            self.assertContains(response, 'vendor/xregexp/', count=1)

    def test_media_preserves_other_widgets_inline_slugs_and_extensions(self):
        media = Media(js=['first.js', 'admin/js/vendor/xregexp/xregexp.min.js', 'last.js'],
                      css={'all': ['custom.css']})
        opts = SimpleNamespace(app_label='judge')
        rendered = str(staff_media(media, opts))
        self.assertNotIn('xregexp', rendered)
        self.assertIn('custom.css', rendered)
        self.assertLess(rendered.index('first.js'), rendered.index('last.js'))
        inline = SimpleNamespace(prepopulated_fields={'slug': ('name',)})
        self.assertIs(staff_media(media, opts, inlines=[inline]), media)
        self.assertIs(staff_media(media, SimpleNamespace(app_label='custom')), media)
        self.assertIn('xregexp.min.js', str(media))

    def test_directory_handles_third_party_apps_without_inventing_links(self):
        model = {'object_name': 'Example', 'name': 'Example items', 'add_url': '/example/add/'}
        navigation = admin_navigation([{'app_label': 'extension', 'models': [model]}])
        self.assertEqual(navigation['shortcuts'], [])
        self.assertEqual(navigation['groups'][0][1], [dict(model, label='Example items')])

    def test_activity_hides_other_staff_from_editors_and_never_links_a_deletion(self):
        content_type = ContentType.objects.get_for_model(self.problem)
        for user, label, action in ((self.editor, 'Removed item', DELETION), (self.owner, 'Created item', ADDITION)):
            LogEntry.objects.log_action(user_id=user.pk, content_type_id=content_type.pk, object_id=self.problem.pk,
                                        object_repr=label, action_flag=action)
        page = fromstring(self.client.get(self.home).content)
        self.assertTrue(page.xpath('//aside//a[@href=$url]', url=self.change))
        self.assertFalse(page.xpath('//aside//a[contains(., "Removed item")]'))
        self.client.force_login(self.editor)
        response = self.client.get(self.home)
        self.assertContains(response, 'Removed item')
        self.assertNotContains(response, 'Created item')

    def test_every_registered_list_uses_the_shared_shell_and_single_action_bar(self):
        page = fromstring(self.client.get(self.home).content)
        urls = page.xpath('//main//li[@data-model]/a[not(@class="directory-add")]/@href')
        self.assertIn(self.problems, urls)
        self.assertEqual(len(urls), len(set(urls)))
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, 'class="staff-header"', count=1)
                self.assertContains(response, 'administration.css')
                self.assertContains(response, 'administration.js')
                self.assertNotContains(response, 'wpadmin')
                doc = fromstring(response.content)
                self.assertEqual(len(doc.xpath('//main//h1')), 1)
                self.assertLessEqual(len(doc.xpath('//*[@id="action-toggle"]')), 1)
                self.assertLessEqual(len(doc.xpath('//select[@name="action"]')), 1)

    def test_filters_back_link_and_related_popup(self):
        page = fromstring(self.client.get(self.problems, {'q': 'routes'}).content)
        link = page.xpath('//tbody//a[starts-with(@href, $change)]/@href', change=self.change)[0]
        response = self.client.get(link)
        self.assertContains(response, self.problems + '?q=routes')
        self.assertContains(response, 'class="section-picker"')
        self.assertContains(response, 'name="_continue"')
        popup = self.client.get(self.change, {'_popup': '1'})
        self.assertContains(popup, 'name="_popup"')
        self.assertNotContains(popup, 'class="staff-header"')
        self.assertNotContains(popup, 'id="empty-action-form"')
        self.assertNotContains(popup, 'name="_continue"')

    def test_long_filter_retains_links_and_short_filters_stay_simple(self):
        for index in range(9):
            Language.objects.create(key='L%d' % index, name='Example %d' % index)
        path = reverse('admin:judge_profile_changelist')
        page = fromstring(self.client.get(path, {'q': 'owner'}).content)
        filters = page.xpath('//details[@class="list-filter"]')
        self.assertTrue(filters)
        for panel in filters:
            links = panel.xpath('.//li/a/@href')
            self.assertEqual(len(panel.xpath('.//label[@class="choice-search" and @hidden]')), int(len(links) > 8))
            self.assertTrue(all('q=owner' in link for link in links))
        self.assertTrue(page.xpath('//details[.//input[@type="search"]]//li/a[contains(., "Example")]'))
        self.assertTrue(page.xpath('//th[@class="column-show_public" and normalize-space()]'))

    def test_validation_keeps_the_editable_form_and_previous_values(self):
        response = self.client.post(reverse('admin:judge_problem_add'), {'code': 'kept', '_save': 'Save'})
        self.assertContains(response, 'class="errornote"')
        self.assertContains(response, 'value="kept"')
        self.assertContains(response, 'class="errorlist"')
        self.assertContains(response, 'name="_save"')


class StaffActionTests(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.owner = create_user('owner', is_staff=True, is_superuser=True)
        cls.editor = create_user('author', is_staff=True,
                                 user_permissions=['edit_own_contest', 'change_contestproblem'])
        cls.contest = create_contest('round', authors=['author'], push_announcements=True)
        cls.problem = create_contest_problem(cls.contest, 'routes')
        cls.notice = ContestAnnouncement.objects.create(contest=cls.contest, title='New rules', description='Rules')
        cls.judge = Judge.objects.create(name='server', online=True)
        cls.contest_url = reverse('admin:judge_contest_change', args=[cls.contest.pk])
        cls.judge_url = reverse('admin:judge_judge_change', args=[cls.judge.pk])
        cls.rejudge = reverse('admin:judge_contest_rejudge', args=[cls.contest.pk, cls.problem.pk])
        cls.rescore = reverse('admin:judge_contest_rescore', args=[cls.contest.pk, cls.problem.pk])
        cls.resend = reverse('admin:judge_contest_resend', args=[cls.contest.pk, cls.notice.pk])
        cls.disconnect = reverse('admin:judge_judge_disconnect', args=[cls.judge.pk])
        cls.terminate = reverse('admin:judge_judge_terminate', args=[cls.judge.pk])
        cls.disable = reverse('admin:judge_judge_disable', args=[cls.judge.pk])

    def setUp(self):
        self.client.force_login(self.owner)

    def test_native_independent_confirmations_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        for page, actions in (
            (self.contest_url, [self.rejudge, self.rescore, self.resend]),
            (self.judge_url, [self.disconnect, self.terminate, self.disable]),
            (reverse('admin:judge_contest_changelist'), [reverse('admin:judge_contest_rate_all')]),
        ):
            with self.subTest(url=page):
                doc = fromstring(client.get(page).content)
                self.assertEqual(doc.xpath('//form[@id="empty-action-form"]//input/@name'), ['csrfmiddlewaretoken'])
                self.assertTrue(doc.xpath('//form[@id="empty-action-form"]//noscript//input[@required]'))
                for url in actions:
                    self.assertTrue(doc.xpath('//button[@form="empty-action-form" and @formaction=$url and '
                                              '@data-confirm]', url=url))
                    self.assertNotIn(url, doc.xpath('//a/@href'))
                    self.assertEqual(client.get(url).status_code, 405)
                    rejected = client.post(url)
                    self.assertContains(rejected, 'Back to administration', status_code=403)
                    self.assertContains(rejected, reverse('admin:index'), status_code=403)
                    ajax = client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
                    self.assertEqual(ajax.status_code, 403)
                    self.assertIn('error', ajax.json())
                self.assertNotContains(client.get(page, {'_popup': '1'}), 'form="empty-action-form"')

    def test_author_cannot_rejudge_without_permission_or_control_judges(self):
        self.client.force_login(self.editor)
        response = self.client.get(self.contest_url)
        self.assertNotContains(response, self.rejudge)
        self.assertContains(response, self.rescore)
        for url in (self.rejudge, self.disconnect, self.terminate, self.disable):
            self.assertEqual(self.client.post(url).status_code, 403)

    @patch.object(ContestAnnouncement, 'send', autospec=True)
    def test_resend_uses_only_the_saved_announcement(self, send):
        self.assertRedirects(self.client.post(self.resend, {'title': 'Unsaved'}), self.contest_url,
                             fetch_redirect_response=False)
        send.assert_called_once_with(self.notice)
        self.notice.refresh_from_db()
        self.assertEqual(self.notice.title, 'New rules')
        self.contest.push_announcements = False
        self.contest.save(update_fields=['push_announcements'])
        self.assertNotContains(self.client.get(self.contest_url), self.resend)

    @patch.object(Judge, 'disconnect', autospec=True)
    def test_judge_controls_obey_online_state_and_do_not_save_the_edit(self, disconnect):
        self.assertEqual(self.client.post(self.terminate, {'name': 'Unsaved'}).status_code, 302)
        disconnect.assert_called_once_with(self.judge, force=True)
        self.judge.refresh_from_db()
        self.assertEqual(self.judge.name, 'server')
        self.judge.online = False
        self.judge.save(update_fields=['online'])
        response = self.client.get(self.judge_url)
        self.assertNotContains(response, self.disconnect)
        self.assertNotContains(response, self.terminate)
        self.assertContains(response, self.disable)

    @patch.object(Submission, 'judge', autospec=True, return_value=True)
    def test_contest_rejudge_skips_locked_pending_and_missing_sources(self, dispatch):
        participation = create_contest_participation(self.contest, self.editor.profile)
        language = Language.objects.get(key='CPP17')
        for index, overrides in enumerate(({'status': 'G'}, {'locked_after': timezone.now()}, {}, {})):
            fields = {'user': self.editor.profile, 'language': language, 'status': 'D', 'problem': self.problem.problem}
            submission = Submission.objects.create(**{**fields, **overrides})
            if index != 2:
                SubmissionSource.objects.create(submission=submission, source='int main() {}')
            ContestSubmission.objects.create(problem=self.problem, participation=participation, submission=submission)
        self.assertRedirects(self.client.post(self.rejudge), self.contest_url, fetch_redirect_response=False)
        dispatch.assert_called_once_with(submission, rejudge=True, rejudge_user=self.owner)
