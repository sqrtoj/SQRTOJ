from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from lxml.html import fromstring
from reversion import revisions

from judge.models import Comment, CommentLock, CommentVote, Profile
from judge.models.tests.util import create_problem, create_user


@override_settings(VNOJ_CP_COMMENT=2)
class StaffCommentActionsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = create_user('moderator', is_staff=True, user_permissions=['change_comment'])
        cls.writer = create_user('writer').profile
        cls.reader = create_user('reader').profile
        cls.path = reverse('admin:judge_comment_changelist')
        with patch('judge.signals.on_new_comment.delay'):
            cls.comments = [
                Comment.objects.create(author=author, page='p:sample', body='Comment', score=score, hidden=hidden)
                for author, score, hidden in (
                    (cls.writer, 2, False), (cls.writer, 3, False), (cls.reader, 4, False),
                    (cls.reader, 7, True), (cls.writer, 1, False),
                )
            ]
        cls.writer.calculate_contribution_points()
        cls.reader.calculate_contribution_points()

    def setUp(self):
        self.client.force_login(self.staff)

    def moderate(self, action, selected, query=''):
        return self.client.post(self.path + query, {
            'action': action, '_selected_action': [comment.pk for comment in selected], 'index': '0',
        }, follow=True)

    def assert_contributions(self, writer, reader):
        self.writer.refresh_from_db()
        self.reader.refresh_from_db()
        self.assertEqual((self.writer.contribution_points, self.reader.contribution_points), (writer, reader))

    def test_visibility_actions_recount_each_affected_author_and_only_changed_rows(self):
        selected = self.comments[:4]
        page = self.moderate('hide_comment', selected, '?hidden__exact=0')
        self.assertContains(page, '3 comments successfully hidden.')
        self.assert_contributions(2, 0)
        self.assertEqual(list(Comment.objects.filter(hidden=False)), self.comments[4:])
        with patch.object(Profile, 'calculate_contribution_points') as recalculate:
            page = self.moderate('hide_comment', selected)
            self.assertContains(page, '0 comments successfully hidden.')
            recalculate.assert_not_called()
        page = self.moderate('unhide_comment', self.comments[:3], '?hidden__exact=1')
        self.assertContains(page, '3 comments successfully unhidden.')
        self.assert_contributions(12, 8)
        self.assertEqual(list(Comment.objects.filter(hidden=True)), [self.comments[3]])

    def test_failed_recount_keeps_visibility_and_scores_unchanged(self):
        recount = Profile.calculate_contribution_points

        def fail_second(profile):
            if profile.pk == self.reader.pk:
                raise RuntimeError('Recount failed')
            return recount(profile)

        with patch.object(Profile, 'calculate_contribution_points', fail_second):
            with self.assertRaisesMessage(RuntimeError, 'Recount failed'):
                self.moderate('hide_comment', self.comments[:3])
        self.assertEqual(list(Comment.objects.filter(hidden=True)), [self.comments[3]])
        self.assert_contributions(12, 8)

    def test_view_permission_does_not_grant_bulk_moderation(self):
        self.client.force_login(create_user('observer', is_staff=True, user_permissions=['view_comment']))
        listing = self.client.get(self.path)
        for action in ['hide_comment', 'unhide_comment']:
            self.assertNotContains(listing, 'value="%s"' % action)
            self.moderate(action, self.comments)
        self.assertEqual(list(Comment.objects.filter(hidden=True)), [self.comments[3]])


@override_settings(VNOJ_INTERACT_MIN_PROBLEM_COUNT=0)
class CommentJourneyTestCase(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.author = create_user('author')
        cls.reader = create_user('reader')
        cls.moderator = create_user('moderator', user_permissions=['change_comment', 'view_all_user_comment'])
        cls.problem = create_problem('sample', is_public=True)
        cls.url = reverse('problem_detail', args=[cls.problem.code])
        cls.history_url = reverse('user_comment', args=[cls.author.username])
        with patch('judge.signals.on_new_comment.delay'), revisions.create_revision():
            cls.comment = Comment.objects.create(author=cls.author.profile, page='p:sample', body='First version')
        cls.edit_url = reverse('comment_edit', args=[cls.comment.pk])

    def test_member_history_keeps_the_handle_and_only_offers_permitted_actions(self):
        self.author.profile.username_display_override = 'Writing team'
        self.author.profile.save(update_fields=['username_display_override'])
        blog = reverse('user_blog', args=[self.author.username])
        public = fromstring(self.client.get(blog).content)
        self.assertEqual(public.xpath('string(//main//h1)'), 'Writing team (@author)')
        self.assertFalse(public.xpath('//details[@class="section-tools"]'))
        self.assertEqual(self.client.get(self.history_url).status_code, 403)
        reader = create_user('viewer', user_permissions=['view_all_user_comment', 'change_profile'])
        self.client.force_login(reader)
        history = fromstring(self.client.get(self.history_url).content)
        self.assertEqual(history.xpath('string(//main//h1)'), 'Writing team (@author)')
        self.assertFalse(history.xpath('//details[@class="bulk-moderation" or @class="section-tools"]'))
        self.assertEqual(self.client.post(self.history_url).status_code, 403)
        self.client.force_login(self.moderator)
        page = fromstring(self.client.get(self.history_url).content)
        control, = page.xpath('//ul[@class="comments"]/following-sibling::details[@class="bulk-moderation"]')
        self.assertNotIn('open', control.attrib)
        self.assertTrue(control.xpath('.//form[@action=$url and @data-guard-submit and contains(@data-confirm, '
                                      '"author")]//button[@type="submit"]', url=self.history_url))

    def test_ban_and_unban_disclose_the_target_and_allow_cancellation(self):
        ban = reverse('user_ban', args=[self.author.username])
        unban = reverse('user_unban', args=[self.author.username])
        profile = self.author.profile.get_absolute_url()
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(ban).status_code, 403)
        self.assertEqual(self.client.get(unban).status_code, 403)
        staff = create_user('staff', is_staff=True, user_permissions=['ban_user', 'change_profile'])
        self.client.force_login(staff)
        page = fromstring(self.client.get(profile).content)
        menu, = page.xpath('//details[@class="section-tools"]')
        self.assertTrue(menu.xpath('.//a[@href=$path]', path=ban))
        edit_profile = reverse('admin:judge_profile_change', args=[self.author.profile.pk])
        self.assertTrue(menu.xpath('.//a[@href=$path]', path=edit_profile))
        self.assertFalse(menu.xpath('.//a[@href=$path]', path=reverse('admin:auth_user_change', args=[self.author.pk])))
        invalid = self.client.post(ban, {'ban_reason': ' '})
        self.assertContains(invalid, 'aria-invalid="true"')
        self.assertContains(invalid, 'Ban author?')
        self.assertContains(invalid, 'href="%s"' % profile)
        self.assertRedirects(self.client.post(ban, {'ban_reason': 'Repeated spam'}), profile,
                             fetch_redirect_response=False)
        form = fromstring(self.client.get(unban).content)
        self.assertIn('Repeated spam', form.text_content())
        self.assertTrue(form.xpath('//form[contains(@data-confirm, "Unban author?")]//a[@href=$path]', path=profile))
        self.assertFalse(form.xpath('//textarea[@name="ban_reason"]'))
        self.assertRedirects(self.client.post(unban), profile, fetch_redirect_response=False)
        self.author.refresh_from_db()
        self.assertTrue(self.author.is_active)

    def test_guest_can_read_but_editor_and_vote_controls_are_absent(self):
        page = self.client.get(self.url)
        self.assertContains(page, 'First version')
        self.assertContains(page, '%23comments')
        self.assertNotContains(page, 'class="comment-submit-form"')
        self.assertNotContains(page, 'data-vote=')
        self.assertNotContains(page, 'martor.js')
        self.assertNotContains(page, 'markdown-on-demand.js')

    def test_reading_defers_markdown_but_keeps_a_single_native_comment_field(self):
        self.client.force_login(self.reader)
        page = self.client.get(self.url)
        head = page.content.decode().split('</head>')[0]
        before, media = head.split('<template id="markdown-media">')
        media, after = media.split('</template>', 1)
        self.assertIn('markdown-on-demand.js', after)
        self.assertIn('<link ', media)
        self.assertIn('<script ', media)
        for asset in ('/ace.js', 'martor.js', 'martor-description.css'):
            self.assertNotIn(asset, before + after)
        form, = fromstring(page.content).xpath('//form[@class="comment-submit-form"]')
        field, = form.xpath('.//textarea[@name="body"]')
        self.assertEqual(field.get('data-markdownfy-url'), reverse('comment_preview'))
        self.assertFalse(field.xpath('ancestor-or-self::*[@hidden or @disabled or self::template]'))
        self.assertTrue(form.xpath('.//*[@data-deferred]//*[@hidden]/button[@data-preview]'))
        self.assertTrue(form.xpath('.//template[@class="markdown-tools"]//*[@role="tablist"]'))
        self.assertTrue(form.xpath('.//template[@class="markdown-tools"]//input[@data-markdown-upload]'))
        self.assertFalse(form.xpath('.//template[@class="markdown-tools"]//input[@name]'))
        self.assertFalse(form.xpath('.//*[@role="tablist" and not(ancestor::template)]'))
        self.client.force_login(self.author)
        edit = self.client.get(self.edit_url)
        self.assertNotContains(edit, 'data-deferred')
        self.assertContains(edit, 'martor.js')

    @override_settings(DMOJ_COMMENT_VOTE_HIDE_THRESHOLD=-5)
    def test_low_scoring_comment_can_be_disclosed_without_a_script(self):
        Comment.objects.filter(pk=self.comment.pk).update(score=-5)
        self.client.force_login(self.moderator)
        doc = fromstring(self.client.get(self.url).content)
        disclosure, = doc.xpath('//details[@class="comment-obscured"]')
        self.assertNotIn('open', disclosure.attrib)
        self.assertTrue(disclosure.xpath('./summary'))
        self.assertIn('First version', disclosure.text_content())
        self.assertFalse(doc.xpath('//button[(@data-reply or @data-hide or @data-votes) and not(@hidden)]'))

    def test_thread_actions_are_scoped_and_replies_name_the_displayed_author(self):
        self.author.profile.username_display_override = 'Writer & team'
        self.author.profile.save(update_fields=['username_display_override'])
        self.client.force_login(self.reader)
        reader = fromstring(self.client.get(self.url, HTTP_ACCEPT_LANGUAGE='en').content)
        self.assertFalse(reader.xpath('//details[@class="comment-tools"] | //dialog[@class="comment-votes"]'))
        reply, = reader.xpath('//button[@data-reply]')
        self.assertEqual(reply.get('data-reply'), 'Replying to Writer & team')
        self.assertTrue(reader.xpath('//form[@data-offline]//*[@class="comment-feedback" and @role="alert"]'))
        self.client.force_login(self.author)
        self.assertContains(self.client.get(self.url), 'href="%s"' % self.edit_url)
        self.client.force_login(self.moderator)
        doc = fromstring(self.client.get(self.url).content)
        menu, = doc.xpath('//details[@class="comment-tools"]')
        self.assertTrue(menu.xpath('./summary[@aria-label]'))
        self.assertTrue(menu.xpath('.//button[@data-hide and @data-draft and @hidden]'))
        self.assertTrue(menu.xpath('.//button[@data-votes and @aria-haspopup="dialog"]'))
        self.assertTrue(doc.xpath('//dialog[@class="comment-votes"]/button[@data-retry and @hidden]'))
        self.assertTrue(doc.xpath('//*[@class="no-comments-message" and @hidden]'))
        votes = self.client.get(reverse('comment_votes_ajax', args=[self.comment.pk]))
        table = fromstring(votes.content)
        self.assertEqual(table.get('class'), 'h-scrollable-table')
        self.assertEqual(len(table.xpath('.//th[@scope="col"]')), 2)
        self.assertTrue(table.xpath('.//td[@colspan="2"]'))

    def test_muted_and_locked_composers_do_not_offer_unavailable_actions(self):
        self.reader.profile.mute = True
        self.reader.profile.save(update_fields=['mute'])
        self.client.force_login(self.reader)
        page = self.client.get(self.url)
        for fragment in ['data-vote=', 'data-reply=', 'class="comment-submit-form"', 'martor.js']:
            self.assertNotContains(page, fragment)
        self.client.force_login(self.author)
        CommentLock.objects.create(page=self.comment.page)
        page = self.client.get(self.url)
        self.assertNotContains(page, 'data-reply=')
        self.assertNotContains(page, 'class="comment-submit-form"')
        self.assertEqual(self.client.post(self.url, {'body': 'Another message'}).status_code, 403)

    def test_invalid_reply_keeps_the_parent_and_associates_the_error(self):
        self.client.force_login(self.reader)
        response = self.client.post(self.url, {'body': ' ', 'parent': self.comment.pk})
        self.assertContains(response, 'aria-describedby="comment-errors"')
        self.assertNotContains(response, 'data-unsaved')
        self.assertEqual(response.context_data['comment_form'].data['parent'], str(self.comment.pk))
        rejected = self.client.post(self.url, {'body': 'A reply' + 'x' * 8192, 'parent': self.comment.pk})
        self.assertContains(rejected, 'data-unsaved', count=1)
        self.assertContains(rejected, 'A reply')
        self.assertFalse(self.comment.get_children().exists())

    @patch('judge.comments.LockModel')
    @patch('judge.signals.on_new_comment.delay')
    def test_reply_lands_on_posted_comment(self, notify, lock):
        # MySQL LOCK TABLES commits implicitly and would break TestCase's surrounding transaction.
        self.client.force_login(self.reader)
        response = self.client.post(self.url, {'body': 'A reply', 'parent': self.comment.pk})
        reply = Comment.objects.get(parent=self.comment)
        self.assertEqual(response.url, reply.get_absolute_url())
        self.assertEqual(reply.author, self.reader.profile)
        notify.assert_called_once_with(reply.pk)

    def test_edit_and_revision_navigation_are_permission_checked(self):
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(self.edit_url).status_code, 404)
        self.client.force_login(self.author)
        page = self.client.get(self.edit_url)
        self.assertContains(page, 'href="%s"' % self.comment.get_absolute_url())
        self.assertNotContains(self.client.get(self.url), 'data-vote=')
        response = self.client.post(self.edit_url, {'body': 'Current version'})
        self.assertEqual(response.url, self.comment.get_absolute_url())
        page = fromstring(self.client.get(self.url).content)
        history, = page.xpath('//div[@class="comment-edits"]')
        self.assertEqual(history.get('data-revision'), '1')
        self.assertEqual(history.xpath('.//*[@data-current]/text()'), ['2'])
        url = reverse('comment_revision_ajax', args=[self.comment.pk])
        self.assertContains(self.client.get(url, {'revision': 0}), 'First version')
        self.assertContains(self.client.get(url, {'revision': 1}), 'Current version')
        self.comment.hidden = True
        self.comment.save(update_fields=['hidden'])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_vote_state_belongs_to_viewer_on_both_comment_surfaces(self):
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(self.history_url).status_code, 403)
        self.assertEqual(self.client.get(reverse('comment_votes_ajax', args=[self.comment.pk])).status_code, 403)
        self.client.force_login(self.moderator)
        url = reverse('comment_upvote')
        Comment.objects.filter(pk=self.comment.pk).update(score=17)
        result = self.client.post(url, {'id': self.comment.pk})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.content, b'success')
        self.assertEqual(result['X-Comment-Score'], '18')
        self.assertEqual(self.client.post(url, {'id': self.comment.pk}).status_code, 400)
        self.assertEqual(CommentVote.objects.filter(comment=self.comment).count(), 1)
        for path in [self.url, self.history_url]:
            page = self.client.get(path)
            self.assertContains(page, 'aria-pressed="true" aria-disabled="true"', count=1)
            self.assertContains(page, 'aria-pressed="false" aria-disabled="true"', count=1)
        self.client.force_login(self.reader)
        self.assertContains(self.client.get(self.url), 'data-vote=', count=2)
