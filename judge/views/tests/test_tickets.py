from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase
from django.urls import reverse
from lxml.html import fromstring

from judge.models import Ticket, TicketMessage
from judge.models.tests.util import create_problem, create_user


class TicketJourneyTestCase(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.reporter = create_user('reporter')
        cls.assignee = create_user('assignee')
        cls.outsider = create_user('outsider')
        cls.problem = create_problem('sample', is_public=True)
        cls.ticket = Ticket.objects.create(user=cls.reporter.profile, title='Wrong sample', linked_item=cls.problem,
                                           notes='Only staff and assignees can see this.')
        cls.ticket.assignees.add(cls.assignee.profile)
        cls.message = TicketMessage.objects.create(user=cls.reporter.profile, ticket=cls.ticket, body='Sample 2')
        cls.closed = Ticket.objects.create(user=cls.reporter.profile, title='Already fixed', linked_item=cls.problem,
                                           is_open=False)
        cls.unrelated = Ticket.objects.create(user=cls.reporter.profile, title='Another problem',
                                              linked_item=create_problem('other', is_public=True))
        cls.scoped_url = reverse('problem_ticket_list', args=[cls.problem.code])
        cls.detail_url = reverse('ticket', args=[cls.ticket.pk])
        cls.notes_url = reverse('ticket_notes', args=[cls.ticket.pk])

    def test_apply_and_reset_preserve_scope_and_clear_preferences(self):
        self.client.force_login(self.reporter)
        response = self.client.post(self.scoped_url, {
            'apply': '1', 'open': '1', 'own': '1', 'assignee': ['assignee', 'outsider'],
        })
        redirect = urlsplit(response.url)
        self.assertEqual(redirect.path, self.scoped_url)
        self.assertEqual(parse_qs(redirect.query)['assignee'], ['assignee', 'outsider'])
        self.assertEqual(list(self.client.get(response.url).context_data['tickets']), [self.ticket])
        self.assertEqual(list(self.client.get(self.scoped_url).context_data['tickets']), [self.ticket])
        response = self.client.post(response.url, {'reset': '1'})
        self.assertRedirects(response, self.scoped_url)
        page = self.client.get(self.scoped_url)
        self.assertFalse(page.context_data['filter_status']['own'])
        self.assertFalse(page.context_data['filter_status']['open'])
        self.assertEqual(list(page.context_data['tickets']), [self.closed, self.ticket])

    def test_unassigned_viewer_cannot_read_ticket_or_change_its_state(self):
        self.client.force_login(self.outsider)
        self.assertNotContains(self.client.get(self.scoped_url), self.ticket.title)
        self.assertEqual(self.client.get(self.detail_url).status_code, 403)
        self.assertEqual(self.client.get(reverse('ticket_ajax'), {'id': self.ticket.pk}).status_code, 403)
        self.assertEqual(self.client.post(reverse('ticket_close', args=[self.ticket.pk])).status_code, 403)
        self.ticket.refresh_from_db()
        self.assertTrue(self.ticket.is_open)

    def test_missing_linked_item_does_not_block_the_author_from_replying(self):
        self.client.force_login(self.reporter)
        Ticket.objects.filter(pk=self.ticket.pk).update(object_id=self.unrelated.object_id + 1)
        page = self.client.get(self.detail_url)
        self.assertContains(page, 'Unavailable')
        self.assertContains(page, self.message.body)
        self.assertContains(page, 'id="ticket-reply"')

    def test_only_reading_a_ticket_defers_the_editor_and_muted_readers_get_no_composer(self):
        self.client.force_login(self.reporter)
        thread = self.client.get(self.detail_url)
        self.assertContains(thread, 'id="markdown-media"', count=1)
        self.assertContains(thread, 'markdown-on-demand.js', count=1)
        reply, = fromstring(thread.content).xpath('//form[@id="ticket-reply"]')
        field, = reply.xpath('.//textarea[@name="body"]')
        self.assertEqual(field.get('data-markdownfy-url'), reverse('ticket_preview'))
        self.assertIn('required', field.attrib)
        self.assertFalse(field.xpath('ancestor-or-self::*[@hidden or @disabled or self::template]'))
        new = self.client.get(reverse('new_problem_ticket', args=[self.problem.code]))
        self.assertNotContains(new, 'data-deferred')
        self.assertContains(new, 'martor.js')
        self.reporter.profile.mute = True
        self.reporter.profile.save(update_fields=['mute'])
        muted = self.client.get(self.detail_url)
        self.assertNotContains(muted, 'markdown-on-demand.js')
        self.assertNotContains(muted, 'id="ticket-reply"')
        self.assertContains(muted, self.message.body)

    @patch('judge.views.ticket.event.real', False)
    def test_author_can_close_ticket_but_cannot_read_notes_or_vote(self):
        self.client.force_login(self.reporter)
        page = self.client.get(self.detail_url)
        self.assertNotContains(page, self.ticket.notes)
        self.assertNotContains(page, 'id="edit-ticket-notes"')
        self.assertContains(page, 'id="message-%d"' % self.message.pk)
        self.assertEqual(self.client.post(self.notes_url, {'notes': 'Edited'}).status_code, 403)
        self.assertEqual(self.client.post(reverse('ticket_good', args=[self.ticket.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('ticket_close', args=[self.ticket.pk])).status_code, 204)
        self.ticket.refresh_from_db()
        self.assertFalse(self.ticket.is_open)
        self.assertFalse(self.ticket.is_contributive)
        self.assertNotEqual(self.ticket.notes, 'Edited')

    def test_notes_have_a_standalone_form_without_scripting(self):
        self.client.force_login(self.assignee)
        self.assertContains(self.client.get(self.detail_url), 'href="%s"' % self.notes_url)
        self.assertContains(self.client.get(self.notes_url), '<main')
        page = self.client.post(self.notes_url, {'notes': 'Recheck'}, HTTP_ACCEPT='text/html,application/xhtml+xml')
        self.assertRedirects(page, self.detail_url + '#ticket-notes', fetch_redirect_response=False)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.notes, 'Recheck')
        self.client.force_login(self.reporter)
        self.assertEqual(self.client.get(self.notes_url).status_code, 403)

    def test_notes_are_text_and_can_be_cleared(self):
        self.client.force_login(self.assignee)
        self.assertContains(self.client.get(self.detail_url), 'id="edit-ticket-notes"')
        for value in ['<b>sample</b> & note', '']:
            with self.subTest(value=value):
                response = self.client.post(self.notes_url, {'notes': value}, HTTP_ACCEPT='application/json')
                self.assertEqual(response.json(), {'notes': value})
                self.ticket.refresh_from_db()
                self.assertEqual(self.ticket.notes, value)
                self.assertNotContains(self.client.get(self.detail_url), '<b>sample</b>')

    def test_live_fragments_respect_scope_and_message_ownership(self):
        self.client.force_login(self.reporter)
        data = self.client.get(reverse('ticket_ajax'), {'id': self.closed.pk}).json()
        self.assertEqual(data['problem'], self.problem.code)
        self.assertFalse(data['open'])
        self.assertIn('id="ticket-%d"' % self.closed.pk, data['row'])
        params = {'message': self.message.pk}
        url = reverse('ticket_message_ajax', args=[self.closed.pk])
        self.assertEqual(self.client.get(url, params).status_code, 400)
        url = reverse('ticket_message_ajax', args=[self.ticket.pk])
        self.assertIn('id="message-%d"' % self.message.pk, self.client.get(url, params).json()['message'])

    @patch('judge.template_context.event.last', return_value=42)
    def test_live_views_keep_filters_and_only_offer_optional_alerts_on_the_list(self, last):
        self.client.force_login(self.reporter)
        page = self.client.get(self.scoped_url, {'open': '1', 'own': '1', 'assignee': self.assignee.username})
        self.assertContains(page, 'data-problem="sample"')
        self.assertContains(page, 'data-only-open="1"')
        self.assertContains(page, 'data-assignees="[%d]"' % self.assignee.profile.pk)
        self.assertContains(page, 'data-own="%d"' % self.reporter.profile.pk)
        self.assertContains(page, 'aria-describedby="notification-status"')
        self.assertContains(page, 'id="ticket-retry"')
        self.assertContains(page, 'ticket-alerts.js', count=1)
        detail = self.client.get(self.detail_url)
        self.assertContains(detail, 'ticket-alerts.js', count=1)
        self.assertContains(detail, 'id="message-reload"')
        self.assertContains(detail, 'role="log"')
        self.assertContains(detail, 'href="#ticket-reply"')
        self.assertNotContains(detail, 'id="notification"')
        self.assertNotContains(self.client.get(reverse('problem_detail', args=[self.problem.code])), 'ticket-alerts.js')
        last.return_value = 0
        for path in (self.scoped_url, self.detail_url):
            response = self.client.get(path)
            self.assertNotContains(response, 'ticket-alerts.js')
            self.assertNotContains(response, 'ticket-disconnected')

    def test_thread_and_fragment_show_each_message_once_and_only_staff_get_an_admin_link(self):
        second = TicketMessage.objects.create(user=self.assignee.profile, ticket=self.ticket, body='Checking')
        admin_url = reverse('admin:judge_ticket_change', args=[self.ticket.pk])
        editor = create_user('editor', user_permissions=('change_ticket', 'change_ticketmessage'))
        self.client.force_login(editor)
        self.assertNotContains(self.client.get(self.detail_url), admin_url)
        editor.is_staff = True
        editor.save(update_fields=['is_staff'])
        page = self.client.get(self.detail_url)
        self.assertContains(page, 'href="%s"' % admin_url, count=1)
        self.assertEqual(list(page.context_data['ticket_messages']), [self.message, second])
        url = reverse('ticket_message_ajax', args=[self.ticket.pk])
        for message in (self.message, second):
            self.assertContains(page, 'id="message-%d"' % message.pk, count=1)
            fragment = self.client.get(url, {'message': message.pk}).json()['message']
            self.assertIn('<article id="message-%d"' % message.pk, fragment)
            self.assertNotIn(admin_url, fragment)
            self.assertNotIn(self.ticket.notes, fragment)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(url, {'message': second.pk}).status_code, 403)

    @patch('judge.views.ticket.event.real', False)
    @patch('judge.views.ticket.on_new_ticket_message.delay')
    def test_reply_returns_to_message_and_invalid_input_stays_in_place(self, notify):
        self.client.force_login(self.reporter)
        page = self.client.post(self.detail_url, {'body': ' '})
        self.assertContains(page, 'aria-describedby="id_body-error"')
        notify.assert_not_called()
        response = self.client.post(self.detail_url, {'body': 'More context'})
        message = self.ticket.messages.get(body='More context')
        self.assertEqual(response.url, '%s#message-%d' % (self.detail_url, message.pk))
        notify.assert_called_once_with(message.pk, self.ticket.pk, message.body)
