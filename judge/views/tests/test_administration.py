from types import SimpleNamespace
from unittest.mock import patch

from django.contrib import admin
from django.contrib.admin.models import ADDITION, DELETION, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.forms import Media
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from lxml.html import fromstring
from reversion import revisions
from reversion.models import Version

from judge.admin.contest import ContestAdmin
from judge.admin.interface import BlogPostAdmin
from judge.models import BlogPost, ContestAnnouncement, ContestSubmission, Judge, Language, ProblemGroup, ProblemType, \
    Submission, SubmissionSource, SubmissionTestCase, Ticket, TicketMessage, WebAuthnCredential
from judge.models.tests.util import create_blogpost, create_contest, create_contest_participation, \
    create_contest_problem, create_problem, create_user
from judge.templatetags.admin_navigation import admin_choice, admin_navigation, staff_media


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

    def test_admin_sign_in_identifies_the_account_without_staff_access(self):
        self.client.force_login(create_user('student'))
        response = self.client.get(self.change, follow=True, HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(response, 'authenticated as student')
        self.assertContains(response, 'name="next" value="%s"' % self.change)
        self.assertContains(response, 'id="login-form"')
        self.assertNotContains(response, 'class="staff-links"')

    def test_date_controls_only_load_with_django_shortcuts(self):
        page = self.client.get(self.change)
        self.assertContains(page, 'admin/js/admin/DateTimeShortcuts.js', count=1)
        self.assertContains(page, 'pages/staff-datetime.css', count=1)
        self.assertContains(page, 'staff-datetime.js', count=1)
        self.assertContains(page, 'data-previous="Previous month"')
        for url in (self.problems, reverse('admin:judge_problemgroup_add')):
            self.assertNotContains(self.client.get(url), 'staff-datetime')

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

    def test_ticket_editor_shows_the_subject_and_shares_deferred_tools(self):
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
        self.assertContains(response, 'markdown-on-demand.js', count=1)
        self.assertContains(response, 'class="martor-toolbar"', count=1)
        doc = fromstring(response.content)
        self.assertEqual(doc.xpath('string(//main/h1)'), str(ticket))
        self.assertTrue(doc.xpath('//head/template[@id="markdown-media"]//script[contains(@src,"plugins/js/ace.js")]'))
        self.assertFalse(doc.xpath('//script[contains(@src,"plugins/js/ace.js") and not(ancestor::template)]'))
        self.assertTrue(doc.xpath('//head/link[@rel="preload" and @as="font" and contains(@href, "bricolage")]'))
        self.assertTrue(doc.xpath('//details[@class="section-picker" and @data-multiple]'))
        self.assertTrue(doc.xpath('//select[@name="assignees" and @multiple and @data-allow-clear="false"]'))
        field, = doc.xpath('//*[@data-field-name="messages-0-body" and @data-deferred]'
                           '//textarea[@name="messages-0-body"]')
        self.assertEqual(field.text.removeprefix('\n'), message.body)

    def test_taxonomy_search_distinguishes_records_with_the_same_title(self):
        for model in (ProblemGroup, ProblemType):
            with self.subTest(model=model):
                first = model.objects.create(name='first', full_name='Dynamic programming')
                second = model.objects.create(name='second', full_name=first.full_name)
                path = reverse('admin:judge_%s_changelist' % model._meta.model_name)
                listing = fromstring(self.client.get(path, {'q': 'dynamic'}).content)
                identifiers = listing.xpath('//td[@class="field-identifier"]/text()')
                self.assertCountEqual(identifiers, [first.name, second.name])
                filtered = fromstring(self.client.get(path, {'q': first.name}).content)
                self.assertEqual(filtered.xpath('//td[@class="field-identifier"]/text()'), [first.name])
                link = reverse('admin:judge_%s_change' % model._meta.model_name, args=[first.pk])
                self.assertEqual(filtered.xpath('//th[@class="field-title"]/a/@href'),
                                 [link + '?_changelist_filters=q%3Dfirst'])

    def test_redirect_site_has_one_label_and_related_controls(self):
        page = fromstring(self.client.get(reverse('admin:redirects_redirect_add')).content)
        site, = page.xpath('//select[@name="site"]')
        self.assertEqual(len(page.xpath('//label[@for=$id]', id=site.get('id'))), 1)
        self.assertTrue(page.xpath('//a[@id="add_id_site"]'))
        self.assertTrue(page.xpath('//a[@id="change_id_site"]'))

    def test_staff_editor_uses_the_viewers_live_theme_unless_overridden(self):
        url = reverse('admin:judge_profile_change', args=[self.editor.profile.pk])
        viewer = self.owner.profile
        viewer.site_theme = 'dark'
        for choice, expected in [('auto', None), ('github', 'github'), ('twilight', 'twilight')]:
            with self.subTest(choice=choice):
                viewer.ace_theme = choice
                viewer.save(update_fields=['site_theme', 'ace_theme'])
                widget, = fromstring(self.client.get(url).content).xpath('//*[@id="ace_user_script"]')
                self.assertEqual(widget.get('data-theme'), expected)
                self.assertTrue(widget.get('data-exit-hint'))
                self.assertTrue(widget.get('data-default-light-theme'))
                self.assertTrue(widget.get('data-default-dark-theme'))

    def test_security_keys_keep_management_fields_without_an_empty_table(self):
        url = reverse('admin:judge_profile_change', args=[self.editor.profile.pk])
        group = '//*[@id="webauthn_credentials-group"]'
        empty, = fromstring(self.client.get(url).content).xpath(group)
        self.assertIn('No security keys registered.', empty.text_content())
        self.assertFalse(empty.xpath('.//table'))
        self.assertTrue(empty.xpath('.//input[@name="webauthn_credentials-TOTAL_FORMS" and @value="0"]'))
        key = WebAuthnCredential.objects.create(user=self.editor.profile, name='Desk', cred_id='fixture',
                                                public_key='unused', counter=0)
        filled, = fromstring(self.client.get(url).content).xpath(group)
        self.assertNotIn('No security keys registered.', filled.text_content())
        self.assertTrue(filled.xpath('.//table//input[@name="webauthn_credentials-0-name" and @value=$name]',
                                     name=key.name))
        self.assertTrue(filled.xpath('.//input[@name="webauthn_credentials-TOTAL_FORMS" and @value="1"]'))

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

    def test_change_lists_label_the_local_column_navigation(self):
        page = self.client.get(self.problems)
        self.assertContains(page, 'class="column-scroll"')
        self.assertContains(page, 'role="group"')
        self.assertContains(page, 'aria-label="Table columns"')
        self.assertContains(page, 'class="column-scroll-label"')
        self.assertContains(page, 'More columns')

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
        add = reverse('admin:judge_problem_add')
        self.assertContains(self.client.get(add), 'admin/js/change_form.js')
        response = self.client.post(add, {'code': 'kept', '_save': 'Save'})
        self.assertNotContains(response, 'admin/js/change_form.js')
        self.assertContains(response, 'class="errornote"')
        self.assertContains(response, 'value="kept"')
        self.assertContains(response, 'class="errorlist"')
        self.assertContains(response, 'name="_save"')


class StaffReviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = create_user('owner', is_staff=True, is_superuser=True)
        cls.reader = create_user('reader', is_staff=True, user_permissions=['view_profile', 'view_blogpost'])
        cls.posts = reverse('admin:judge_blogpost_changelist')
        cls.deleted = reverse('admin:judge_blogpost_recoverlist')
        with revisions.create_revision():
            cls.post = create_blogpost('training', authors=['owner'])
            revisions.set_user(cls.owner)
            revisions.set_comment('Opening notes')
        cls.version = Version.objects.get_for_object(cls.post).first()
        cls.history = reverse('admin:judge_blogpost_history', args=[cls.post.pk])
        cls.change = reverse('admin:judge_blogpost_change', args=[cls.post.pk])
        cls.delete = reverse('admin:judge_blogpost_delete', args=[cls.post.pk])
        cls.query = '?_changelist_filters=visible__exact%3D0'

    def setUp(self):
        self.client.force_login(self.owner)

    def test_history_shows_revision_dates_and_review_leaves_the_current_version_intact(self):
        BlogPost.objects.filter(pk=self.post.pk).update(title='New title')
        revision = reverse('admin:judge_blogpost_revision', args=[self.post.pk, self.version.pk])
        page = self.client.get(self.history + self.query)
        self.assertContains(page, 'Opening notes')
        self.assertContains(page, 'href="%s"' % (self.change + self.query))
        self.assertContains(page, 'href="%s"' % (revision + self.query))
        review = self.client.get(revision + self.query)
        self.assertContains(review, 'href="%s"' % (self.history + self.query))
        self.assertContains(review, 'value="training"')
        self.assertContains(review, 'Saving replaces the current record')
        self.assertContains(review, 'name="_save"')
        self.assertNotContains(review, 'name="_continue"')
        self.assertNotContains(review, 'class="deletelink"')
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, 'New title')

    def test_empty_and_ordinary_history_do_not_offer_a_revision(self):
        path = reverse('admin:auth_user_history', args=[self.reader.pk])
        self.assertContains(self.client.get(path), 'No changes recorded')
        user_type = ContentType.objects.get_for_model(self.reader)
        LogEntry.objects.log_action(user_id=self.owner.pk, content_type_id=user_type.pk, object_id=self.reader.pk,
                                    object_repr='reader', action_flag=ADDITION, change_message='Created reader')
        page = self.client.get(path)
        self.assertContains(page, 'Created reader')
        self.assertFalse(fromstring(page.content).xpath('//*[@id="change-history"]//a'))
        self.assertNotContains(page, 'Select a date')

    def test_recovery_keeps_only_changelist_filters_and_does_not_restore_on_get(self):
        recover = reverse('admin:judge_blogpost_recover', args=[self.version.pk])
        self.assertContains(self.client.get(self.deleted), 'There are no deleted objects')
        BlogPost.objects.filter(pk=self.post.pk).delete()
        page = self.client.get(self.deleted + self.query + '&unrelated=discard')
        self.assertContains(page, 'href="%s?visible__exact=0"' % self.posts)
        self.assertContains(page, 'href="%s"' % (recover + self.query))
        self.assertFalse(fromstring(page.content).xpath('//main//a[contains(@href, "unrelated=")]'))
        review = self.client.get(recover + self.query)
        self.assertContains(review, 'Save to restore this deleted record.')
        self.assertContains(review, 'href="%s"' % (self.deleted + self.query))
        self.assertContains(review, 'name="_save"')
        self.assertNotContains(review, 'name="_addanother"')
        self.assertFalse(BlogPost.objects.filter(pk=self.post.pk).exists())

    def test_delete_review_preserves_filters_popup_and_selection(self):
        page = self.client.get(self.delete + self.query)
        self.assertContains(page, 'training')
        self.assertContains(page, 'href="%s"' % (self.change + self.query))
        self.assertContains(page, 'href="%s?visible__exact=0"' % self.posts)
        self.assertContains(page, 'name="post" value="yes"')
        popup = self.client.get(self.delete, {'_popup': '1', '_to_field': 'id'})
        self.assertContains(popup, 'name="_popup" value="1"')
        self.assertContains(popup, 'name="_to_field" value="id"')
        self.assertContains(popup, 'cancel-link')
        self.assertNotContains(popup, 'class="staff-header"')
        ids = [str(self.post.pk), str(create_blogpost('second').pk)]
        url = self.posts + '?visible__exact=0'
        bulk = self.client.post(url, {'action': 'delete_selected', '_selected_action': ids, 'index': '0'})
        self.assertContains(bulk, 'href="%s"' % url)
        self.assertContains(bulk, 'name="action" value="delete_selected"')
        self.assertCountEqual(fromstring(bulk.content).xpath('//input[@name="_selected_action"]/@value'), ids)
        self.assertEqual(BlogPost.objects.filter(pk__in=ids).count(), 2)

    def test_protected_items_and_missing_permissions_have_no_confirm_action(self):
        for missing, protected in [({'linked record'}, []), (set(), ['linked record'])]:
            with self.subTest(missing=missing), patch.object(
                BlogPostAdmin, 'get_deleted_objects', return_value=([], {}, missing, protected),
            ):
                page = self.client.get(self.delete)
                self.assertContains(page, 'linked record')
                self.assertContains(page, 'href="%s"' % self.change)
                self.assertNotContains(page, 'name="post"')
                self.assertNotContains(page, 'Confirm deletion')

    def test_extension_labels_follow_locale_without_changing_values(self):
        self.client.cookies['django_language'] = 'vi'
        sessions = self.client.get(reverse('admin:impersonate_impersonationlog_changelist'), {'session': 'incomplete'})
        self.assertContains(sessions, 'Trạng thái phiên')
        self.assertContains(sessions, 'Bắt đầu phiên')
        self.assertContains(sessions, 'Chưa hoàn tất')
        self.assertContains(sessions, 'session=complete')
        self.assertEqual(admin_choice('Complete', SimpleNamespace(parameter_name='provider')), 'Complete')
        for model, title, label in (
            ('registration_registrationprofile', 'hồ sơ đăng ký', 'Đã kích hoạt'),
            ('social_django_association', 'liên kết xác thực', 'Loại liên kết'),
            ('social_django_nonce', 'mã dùng một lần', 'Mốc thời gian'),
            ('social_django_usersocialauth', 'tài khoản mạng xã hội', 'Nhà cung cấp'),
            ('judge_taggroup', 'nhóm thẻ', 'Tên nhóm thẻ'),
        ):
            with self.subTest(model=model):
                response = self.client.get(reverse('admin:%s_add' % model))
                page = fromstring(response.content.decode())
                self.assertIn(title, page.xpath('string(//h1)'))
                self.assertIn(title, page.xpath('string(//title)'))
                self.assertTrue(page.xpath('//label[contains(., $label)]', label=label))
        self.client.cookies['django_language'] = 'en'
        social = self.client.get(reverse('admin:social_django_usersocialauth_add'))
        self.assertContains(social, 'Provider')
        self.assertContains(social, 'name="provider"')
        self.assertContains(social, 'class="vForeignKeyRawIdAdminField"')
        self.assertNotContains(social, 'name="created"')
        self.assertNotContains(social, 'name="modified"')

    def test_add_user_and_profile_fieldsets_respect_permissions(self):
        page = self.client.get(reverse('admin:auth_user_add'))
        self.assertContains(page, 'id="save-options"', count=1)
        self.assertContains(page, 'name="_addanother"')
        profile = reverse('admin:judge_profile_change', args=[self.reader.profile.pk])
        edit = self.client.get(profile)
        self.assertContains(edit, 'organization-picker.js', count=1)
        self.assertNotContains(edit, 'sortedm2m/widget')
        self.assertContains(edit, 'id="add_id_organizations"')
        self.assertContains(edit, 'name="totp_key"')
        self.assertContains(edit, 'name="scratch_codes"')
        self.client.force_login(self.reader)
        view = self.client.get(profile)
        self.assertContains(view, 'Public profile')
        self.assertContains(view, 'Moderation')
        self.assertContains(view, 'class="closelink"')
        self.assertNotContains(view, 'organization-picker.js')
        for field in ('_save', 'totp_key', 'scratch_codes', 'display_badge'):
            self.assertNotContains(view, 'name="%s"' % field)
        self.assertNotContains(self.client.get(self.posts), 'class="recoverlink"')
        self.assertEqual(self.client.get(self.deleted).status_code, 403)
        self.assertNotContains(self.client.get(self.history), 'Save to restore')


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

    @patch('judge.tasks.rescore_contest.s')
    def test_admin_refreshes_standings_after_a_schedule_change_on_commit(self, signature):
        editor = ContestAdmin(type(self.contest), admin.site)
        for field in ('start_time', 'end_time', 'frozen_last_minutes', 'points_precision', 'time_limit', 'name'):
            with self.subTest(field=field):
                signature.reset_mock()
                form = SimpleNamespace(changed_data=[field], cleaned_data={})
                with self.captureOnCommitCallbacks(execute=True):
                    editor.save_model(SimpleNamespace(user=self.owner), self.contest, form, True)
                    signature.return_value.delay.assert_not_called()
                if field == 'name':
                    signature.assert_not_called()
                else:
                    signature.assert_called_once_with(self.contest.key)
                    signature.return_value.delay.assert_called_once_with()

    def test_language_checklist_preserves_native_group_validation_and_popup(self):
        problem = create_problem('languages')
        language = Language.objects.first()
        problem.allowed_languages.add(language)
        path = reverse('admin:judge_problem_change', args=[problem.pk])
        page = self.client.get(path)
        group, = fromstring(page.content).xpath('//fieldset[@data-field="allowed_languages"]')
        self.assertEqual(group.xpath('string(legend)'), 'allowed languages')
        self.assertTrue(group.xpath('.//*[@hidden]//input[@data-select-all and not(@name)]'))
        self.assertFalse(group.xpath('.//script|.//style|.//input[@required]'))
        choices = group.xpath('.//input[@name="allowed_languages"]')
        self.assertEqual(len(choices), Language.objects.count())
        self.assertEqual([item.get('value') for item in choices if 'checked' in item.attrib], [str(language.pk)])
        self.assertContains(page, 'id="add_id_allowed_languages"')
        self.assertContains(page, 'staff-checklist.js', count=1)
        self.assertNotContains(self.client.get(self.contest_url), 'staff-checklist.js')
        field = page.context['adminform'].form.fields['allowed_languages']
        self.assertTrue(field.required)
        self.assertEqual(list(field.clean([str(language.pk)])), [language])

    def test_staff_submission_distinguishes_missing_results_from_an_editable_test_case(self):
        submission = Submission.objects.create(user=self.editor.profile, problem=self.problem.problem,
                                               language=Language.objects.get(key='CPP17'), status='D')
        url = reverse('admin:judge_submission_change', args=[submission.pk])
        group = '//*[@id="test_cases-group"]'
        empty, = fromstring(self.client.get(url).content).xpath(group)
        self.assertIn('No test results available.', empty.text_content())
        self.assertFalse(empty.xpath('.//table'))
        self.assertEqual(empty.xpath('.//input[@name="test_cases-TOTAL_FORMS"]/@value'), ['0'])
        self.assertEqual(empty.xpath('.//input[@name="test_cases-INITIAL_FORMS"]/@value'), ['0'])

        case = SubmissionTestCase.objects.create(submission=submission, case=17, status='WA', points=5, total=10)
        filled, = fromstring(self.client.get(url).content).xpath(group)
        self.assertNotIn('No test results available.', filled.text_content())
        self.assertEqual(filled.xpath('.//input[@name="test_cases-TOTAL_FORMS"]/@value'), ['1'])
        self.assertEqual(filled.xpath('.//table//input[@name="test_cases-0-id"]/@value'), [str(case.pk)])
        self.assertEqual(filled.xpath('.//select[@name="test_cases-0-status"]/option[@selected]/@value'), ['WA'])
        self.assertFalse(filled.xpath('.//input[@name="test_cases-0-DELETE"]'))
        self.assertEqual(filled.xpath('normalize-space(.//td[@class="field-case_number"])'), '#17')
        self.assertFalse(filled.xpath('.//td[@class="field-case_number"]//small'))
        headings = [title.text_content().strip() for title in filled.xpath('.//thead//th')]
        for heading in ('Result', 'Execution time (s)', 'Memory (KiB)', 'Points'):
            self.assertIn(heading, headings)

        case.batch = 0
        case.save(update_fields=['batch'])
        batched, = fromstring(self.client.get(url).content).xpath(group)
        self.assertEqual(batched.xpath('.//td[@class="field-case_number"]//small/text()'), ['Batch 0'])
        self.assertFalse(batched.xpath('.//input[@name="test_cases-0-case" or @name="test_cases-0-batch"]'))

    def test_contest_choices_distinguish_attempts_without_fetching_each_label(self):
        submission = Submission.objects.create(user=self.editor.profile, problem=self.problem.problem,
                                               language=Language.objects.get(key='CPP17'), status='D')
        participation = create_contest_participation(self.contest, self.editor.profile)
        ContestSubmission.objects.create(problem=self.problem, participation=participation, submission=submission)
        for key, virtual in (('replay', 2), ('observer', -1)):
            contest = create_contest(key, name='Winter programming challenge')
            create_contest_problem(contest, self.problem.problem)
            create_contest_participation(contest, self.editor.profile, virtual=virtual)
        create_contest_participation(self.contest, self.owner.profile)

        response = self.client.get(reverse('admin:judge_submission_change', args=[submission.pk]))
        inline, = [item for item in response.context['inline_admin_formsets'] if item.formset.prefix == 'contest']
        fields = inline.formset.forms[0].fields
        with self.assertNumQueries(2):
            problems, attempts = [
                {label for value, label in fields[name].choices if value} for name in ('problem', 'participation')
            ]
        self.assertEqual(problems, {'routes in round', 'routes in replay', 'routes in observer'})
        self.assertEqual(attempts, {
            'round',
            'replay (virtual 2) · Winter programming challenge',
            'observer (spectating) · Winter programming challenge',
        })

    def test_saved_problem_code_stays_with_permitted_grade_actions(self):
        for viewer, expected in ((self.owner, [self.rejudge, self.rescore]), (self.editor, [self.rescore])):
            with self.subTest(viewer=viewer):
                self.client.force_login(viewer)
                page = fromstring(self.client.get(self.contest_url).content)
                group, = page.xpath('//*[@id="contest_problems-group"]//*[@class="problem-actions"]')
                code = self.problem.problem.code
                self.assertEqual(group.xpath('string(code)'), code)
                self.assertEqual(group.xpath('.//button/@formaction'), expected)
                for button in group.xpath('.//button'):
                    self.assertIn(code, button.get('aria-label'))
                    self.assertEqual(button.get('form'), 'empty-action-form')
                    self.assertTrue(button.get('data-confirm'))
                self.assertFalse(page.xpath('//*[contains(@class, "empty-form")]//*[@class="problem-actions"]'))

    def test_sorting_scripts_only_load_for_contest_problem_inlines(self):
        for url in (reverse('admin:judge_contest_changelist'),
                    reverse('admin:judge_contest_delete', args=[self.contest.pk])):
            self.assertNotContains(self.client.get(url), 'adminsortable2/')
        for url in (self.contest_url, reverse('admin:judge_contest_add')):
            doc = fromstring(self.client.get(url).content)
            scripts = doc.xpath('//script[contains(@src, "adminsortable2/")]')
            self.assertTrue(all('defer' in script.attrib for script in scripts))
            paths = [script.get('src').split('/')[-1] for script in scripts]
            self.assertEqual(paths[-2:], ['inline-sortable.js', 'inline-tabular.js'])
            self.assertTrue(any(path.startswith('jquery.ui.core-') for path in paths))
            self.assertEqual(len(paths), len(set(paths)))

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
