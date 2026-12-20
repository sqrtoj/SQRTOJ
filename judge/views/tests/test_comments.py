from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from lxml.html import fromstring
from reversion import revisions

from judge.models import Comment, CommentLock, CommentVote
from judge.models.tests.util import create_problem, create_user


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
        self.assertEqual(response.context_data['comment_form'].data['parent'], str(self.comment.pk))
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
