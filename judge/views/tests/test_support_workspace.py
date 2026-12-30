from datetime import datetime, timedelta
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from lxml.html import fromstring

from judge.models import Ticket, TicketMessage
from judge.models.tests.util import create_problem, create_user


class SupportWorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = create_user('staff', is_staff=True, is_superuser=True)
        cls.creator = create_user('reporter')
        cls.problem = create_problem('buses', is_public=True)
        cls.ticket = Ticket.objects.create(title='Sample mismatch', user=cls.creator.profile, linked_item=cls.problem)
        cls.ticket.assignees.add(cls.owner.profile)
        cls.message = TicketMessage.objects.create(
            ticket=cls.ticket, user=cls.creator.profile, body='Ví dụ <script>1</script>\n\nNext **line**.',
        )
        cls.queue = reverse('admin:judge_ticket_changelist')
        cls.change = reverse('admin:judge_ticket_change', args=[cls.ticket.pk])
        cls.add = reverse('admin:judge_ticket_add')
        cls.public = reverse('ticket', args=[cls.ticket.pk])

    def setUp(self):
        self.client.force_login(self.owner)

    def page(self, url, **query):
        response = self.client.get(url, query)
        self.assertEqual(response.status_code, 200)
        return fromstring(response.content)

    def results(self, **query):
        response = self.client.get(self.queue, query)
        self.assertEqual(response.status_code, 200)
        return list(response.context_data['cl'].result_list)

    def test_staff_queue_orders_open_tickets_first_and_keeps_links(self):
        closed = Ticket.objects.create(title='Archived', user=self.owner.profile, linked_item=self.problem,
                                       is_open=False)
        other = Ticket.objects.create(title='Newer', user=self.owner.profile, linked_item=self.problem)
        Ticket.objects.filter(pk=closed.pk).update(time=timezone.now() + timedelta(hours=1))
        Ticket.objects.filter(pk=other.pk).update(time=self.ticket.time)
        self.assertEqual(self.results(), [other, self.ticket, closed])
        page = self.page(self.queue)
        rows = page.xpath('//table[@id="result_list"]/tbody/tr')
        for row, ticket in zip(rows, (other, self.ticket, closed)):
            title, = row.xpath('./th/a')
            self.assertIn(f'#{ticket.pk}', title.text_content())
            self.assertIn(ticket.title, title.text_content())
            self.assertIn('Open' if ticket.is_open else 'Closed', title.text_content())
            self.assertIn(str(self.problem), row.text_content())
            self.assertTrue(row.xpath('.//input[@name="_selected_action"]'))
        sort, = page.xpath('//th[contains(@class,"column-created")]//a[1]/@href')
        ordered = list(self.client.get(self.queue + sort).context_data['cl'].result_list)
        self.assertEqual(ordered[-1], closed)
        self.assertEqual(self.results(o='-3')[0], closed)

    def test_number_title_handle_assignment_and_empty_recovery(self):
        closed = Ticket.objects.create(title=f'Help #{self.ticket.pk}', user=self.owner.profile,
                                       linked_item=self.problem, is_open=False)
        other = Ticket.objects.create(title='A <broken> link', user=self.owner.profile, linked_item=self.problem)
        self.assertEqual(self.results(q=f'#{self.ticket.pk}'), [self.ticket])
        self.assertIn(self.ticket, self.results(q=str(self.ticket.pk)))
        self.assertEqual(self.results(q='REPORTer'), [self.ticket])
        self.assertEqual(self.results(q='sample MIS'), [self.ticket])
        self.assertEqual(self.results(q='#' + '9' * 120), [])
        self.assertEqual(self.results(q='#0'), [])
        self.assertEqual(self.results(status='open'), [other, self.ticket])
        self.assertEqual(self.results(status='closed'), [closed])
        self.assertEqual(self.results(assignment='mine'), [self.ticket])
        self.assertEqual(self.results(assignment='unassigned', status='open'), [other])
        empty = self.page(self.queue, q='missing', assignment='mine')
        self.assertIn('No matches', empty.text_content())
        self.assertIn('assignment=mine', empty.xpath('//*[@id="changelist-search"]/a/@href')[0])
        page = self.page(self.queue, assignment='mine', q='sample')
        link, = page.xpath('//table[@id="result_list"]/tbody/tr/th/a/@href')
        self.assertIn('_changelist_filters=', link)
        self.assertIn('assignment%3Dmine', link)
        self.assertIn('q%3Dsample', link)

    def test_transcript_is_chronological_and_escapes_source_before_details(self):
        second = TicketMessage.objects.create(ticket=self.ticket, user=self.owner.profile, body='Earlier reply')
        TicketMessage.objects.filter(pk=second.pk).update(time=self.message.time - timedelta(minutes=1))
        page = self.page(self.change)
        first, last = page.xpath('//*[@id="messages-group"]//div[@class="message-source"]')
        self.assertEqual(first.text_content(), second.body)
        self.assertEqual(last.text_content(), self.message.body)
        self.assertFalse(last.xpath('.//script'))
        self.assertTrue(last.xpath('preceding-sibling::h3/time[@datetime]'))
        self.assertIn(self.creator.username, last.xpath('preceding-sibling::h3')[0].text_content())
        self.assertTrue(last.xpath('following::input[@name="title"]'))
        self.assertEqual(len(page.xpath('//details[@class="message-edit" and not(@open)]')), 2)
        self.assertTrue(page.xpath('//a[@href=$url]', url=self.public + '#ticket-reply'))
        self.assertTrue(page.xpath('//input[@name="messages-TOTAL_FORMS" and @value="3"]'))
        self.assertTrue(page.xpath('//*[@id="messages-2"]/details[not(@open)]'))
        for index in ('2', '__prefix__'):
            name = f'messages-{index}-user'
            self.assertTrue(page.xpath('//select[@name=$name]/option[@selected and @value=$id]',
                                       name=name, id=str(self.owner.profile.pk)))

    def test_new_ticket_and_empty_thread(self):
        page = self.page(self.add)
        self.assertTrue(page.xpath('//input[@name="title"]/following::textarea[@name="messages-0-body"]'))
        self.assertFalse(page.xpath('//a[contains(@href,"#ticket-reply")]'))
        self.message.delete()
        page = self.page(self.change)
        self.assertIn('No messages yet.', page.text_content())
        self.assertTrue(page.xpath('//textarea[@name="messages-0-body"]'))

    def test_permissions_for_reading_editing_and_adding_are_independent(self):
        for name, permissions, read, change, add, delete in (
            ('metadata', ['change_ticket'], False, False, False, False),
            ('viewer', ['view_ticket', 'view_ticketmessage'], True, False, False, False),
            ('recorder', ['change_ticket', 'add_ticketmessage'], False, False, True, False),
            ('editor', ['change_ticket', 'change_ticketmessage'], True, True, False, False),
            ('remover', ['change_ticket', 'view_ticketmessage', 'delete_ticketmessage'], True, False, False, True),
        ):
            with self.subTest(name=name):
                self.client.force_login(create_user(name, is_staff=True, user_permissions=permissions))
                page = self.page(self.change)
                self.assertEqual(bool(page.xpath('//*[@class="message-source"]')), read)
                self.assertEqual(self.message.body in page.text_content(), read)
                self.assertEqual(bool(page.xpath('//details[@class="message-edit"]//textarea')), change)
                self.assertEqual(bool(page.xpath('//textarea[@name="messages-__prefix__-body"]')), add)
                self.assertEqual(bool(page.xpath('//input[@name="messages-0-DELETE"]')), delete)
                self.assertEqual(bool(page.xpath('//*[@id="markdown-media"]')), change or add)
                self.assertEqual(bool(page.xpath('//a[@href=$url]', url=self.public + '#ticket-reply')),
                                 'change_ticket' in permissions)
        self.client.force_login(create_user('stranger', is_staff=True))
        self.assertEqual(self.client.get(self.queue).status_code, 403)
        self.assertEqual(self.client.get(self.change).status_code, 403)

    def test_muted_staff_can_open_conversation_without_missing_reply_target(self):
        self.owner.profile.mute = True
        self.owner.profile.save(update_fields=['mute'])
        page = self.page(self.change)
        self.assertTrue(page.xpath('//a[@href=$url]', url=self.public))
        self.assertFalse(page.xpath('//a[contains(@href,"#ticket-reply")]'))

    def test_missing_related_record_and_popup_keep_the_subject_accessible(self):
        Ticket.objects.filter(pk=self.ticket.pk).update(object_id=self.problem.pk + 1)
        page = self.page(self.queue, _popup='1')
        self.assertIn(self.ticket.title, page.text_content())
        self.assertTrue(page.xpath('//input[@name="_popup"]'))
        self.assertTrue(page.xpath('//th/a[@data-popup-opener]'))
        self.assertFalse(page.xpath('//input[@name="_selected_action"]'))
        page = self.page(self.change, _popup='1')
        self.assertTrue(page.xpath('//input[@name="_popup"]'))
        self.assertFalse(page.xpath('//a[contains(@href,"#ticket-reply")]'))

    def form_data(self):
        return {
            'title': self.ticket.title, 'user': self.creator.profile.pk, 'assignees': [self.owner.profile.pk],
            'content_type': self.ticket.content_type_id, 'object_id': self.problem.pk, 'notes': 'Check sample',
            'messages-TOTAL_FORMS': '2', 'messages-INITIAL_FORMS': '1',
            'messages-0-id': self.message.pk, 'messages-0-ticket': self.ticket.pk,
            'messages-0-user': self.creator.profile.pk, 'messages-0-body': self.message.body,
            'messages-1-id': '', 'messages-1-ticket': self.ticket.pk, 'messages-1-user': self.owner.profile.pk,
            'messages-1-body': '', '_save': 'Save',
        }

    @patch('judge.views.ticket.on_new_ticket_message.delay')
    def test_metadata_only_then_explicit_add_change_and_delete_without_script(self, notify):
        data = self.form_data()
        self.assertRedirects(self.client.post(self.change, data), self.queue, fetch_redirect_response=False)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.notes, data['notes'])
        self.assertEqual(list(self.ticket.messages.all()), [self.message])
        data.update({'messages-0-body': 'Updated', 'messages-1-body': 'Correction',
                     'messages-1-user': self.creator.profile.pk})
        self.assertRedirects(self.client.post(self.change, data), self.queue, fetch_redirect_response=False)
        self.message.refresh_from_db()
        self.assertEqual(self.message.body, 'Updated')
        reply = self.ticket.messages.exclude(pk=self.message.pk).get()
        self.assertEqual((reply.body, reply.user), ('Correction', self.creator.profile))
        data.update({'messages-INITIAL_FORMS': 2, 'messages-1-id': reply.pk, 'messages-1-DELETE': 'on'})
        self.assertRedirects(self.client.post(self.change, data), self.queue, fetch_redirect_response=False)
        self.assertEqual(list(self.ticket.messages.all()), [self.message])
        notify.assert_not_called()

    def test_failed_save_keeps_edits_errors_and_pending_deletion_exposed(self):
        data = self.form_data()
        data.update({'title': '', 'messages-0-body': 'Edited <example>', 'messages-1-user': self.creator.profile.pk})
        response = self.client.post(self.change, data)
        self.assertEqual(response.status_code, 200)
        page = fromstring(response.content)
        draft, = page.xpath('//details[@open]//textarea[@name="messages-0-body"]')
        self.assertEqual(draft.text.strip(), data['messages-0-body'])
        self.assertTrue(page.xpath('//*[@id="messages-1"]//*[contains(@class,"errorlist")]'))
        self.assertEqual(page.xpath('//*[@class="message-source"]')[0].text_content(), self.message.body)
        data.update({'messages-0-DELETE': 'on', 'messages-1-body': 'Reply 1', 'messages-TOTAL_FORMS': 3,
                     'messages-2-user': self.owner.profile.pk, 'messages-2-body': 'Reply 2'})
        page = fromstring(self.client.post(self.change, data).content)
        self.assertTrue(page.xpath('//details[@open]//input[@name="messages-0-DELETE" and @checked]'))
        for index in (1, 2):
            body, = page.xpath('//textarea[@name=$name]', name=f'messages-{index}-body')
            self.assertEqual(body.text.strip(), f'Reply {index}')
        self.assertEqual(list(self.ticket.messages.all()), [self.message])

    def test_read_only_and_record_permissions_on_post(self):
        viewer = create_user('viewer', is_staff=True, user_permissions=['view_ticket', 'view_ticketmessage'])
        self.client.force_login(viewer)
        self.assertEqual(self.client.post(self.change, self.form_data()).status_code, 403)
        self.ticket.refresh_from_db()
        self.assertFalse(self.ticket.notes)

        reviewer = create_user('reviewer', is_staff=True, user_permissions=['change_ticket', 'view_ticketmessage'])
        self.client.force_login(reviewer)
        data = self.form_data()
        data.update({'messages-0-body': 'Change', 'messages-0-DELETE': 'on', 'messages-1-body': 'New'})
        self.assertRedirects(self.client.post(self.change, data), self.queue, fetch_redirect_response=False)
        self.assertEqual(list(self.ticket.messages.values_list('body', flat=True)), [self.message.body])

        recorder = create_user('recorder', is_staff=True, user_permissions=['change_ticket', 'add_ticketmessage'])
        self.client.force_login(recorder)
        data = {key: value for key, value in data.items() if not key.startswith('messages-')}
        data.update({'messages-TOTAL_FORMS': 1, 'messages-INITIAL_FORMS': 0, 'messages-0-id': '',
                     'messages-0-user': recorder.profile.pk, 'messages-0-body': 'Recorded'})
        self.assertRedirects(self.client.post(self.change, data), self.queue, fetch_redirect_response=False)
        recorded = self.ticket.messages.get(body='Recorded')
        self.assertEqual(recorded.user, recorder.profile)

        remover = create_user('remover', is_staff=True, user_permissions=[
            'change_ticket', 'view_ticketmessage', 'delete_ticketmessage',
        ])
        self.client.force_login(remover)
        data = {key: value for key, value in data.items() if not key.startswith('messages-')}
        data.update({'messages-TOTAL_FORMS': 2, 'messages-INITIAL_FORMS': 2, 'messages-0-id': self.message.pk,
                     'messages-1-id': recorded.pk, 'messages-1-DELETE': 'on'})
        self.assertRedirects(self.client.post(self.change, data), self.queue, fetch_redirect_response=False)
        self.assertEqual(list(self.ticket.messages.all()), [self.message])

    def test_invalid_author_keeps_original_and_draft_together(self):
        data = self.form_data()
        data.update({'messages-0-user': '99999999', 'messages-0-body': 'Correction in progress'})
        response = self.client.post(self.change, data)
        self.assertEqual(response.status_code, 200)
        page = fromstring(response.content)
        self.assertTrue(page.xpath('//*[@id="messages-0"]/details[@open]//*[contains(@class,"errorlist")]'))
        self.assertEqual(page.xpath('//*[@class="message-source"]')[0].text_content(), self.message.body)
        self.assertEqual(page.xpath('//textarea[@name="messages-0-body"]')[0].text.strip(), data['messages-0-body'])
        self.assertEqual(self.ticket.messages.get().user, self.creator.profile)

    def test_concurrent_insert_does_not_relabel_a_rejected_draft(self):
        data = self.form_data()
        data.update({'title': '', 'messages-0-body': 'Correction in progress'})
        earlier = TicketMessage.objects.create(ticket=self.ticket, user=self.owner.profile, body='Extra context')
        TicketMessage.objects.filter(pk=earlier.pk).update(time=self.message.time - timedelta(minutes=1))
        page = fromstring(self.client.post(self.change, data).content)
        first, = page.xpath('//*[@id="messages-0"]')
        self.assertEqual(first.xpath('./div[@class="message-source"]')[0].text_content(), self.message.body)
        self.assertEqual(datetime.fromisoformat(first.xpath('./h3/time/@datetime')[0]), self.message.time)
        self.assertIn(str(self.message), first.xpath('./details/summary')[0].text_content())

    def test_concurrent_removal_keeps_the_unsaved_text_available(self):
        data = self.form_data()
        data.update({'messages-0-body': 'My changes', 'messages-1-body': 'Also keep this'})
        self.message.delete()
        response = self.client.post(self.change, data)
        self.assertEqual(response.status_code, 200)
        page = fromstring(response.content)
        errors = page.xpath('//*[@id="messages-0"]//*[contains(@class,"errorlist")]')
        self.assertIn('Copy your changes before reloading.', errors[0].text_content())
        for index in (0, 1):
            field = f'messages-{index}-body'
            draft, = page.xpath('//details[@open]//textarea[@name=$field]', field=field)
            self.assertEqual(draft.text.strip(), data[field])
        self.assertFalse(self.ticket.messages.exists())

    def test_query_count_is_independent_of_thread_and_queue_length(self):
        def count(url):
            with CaptureQueriesContext(connection) as queries:
                self.page(url)
            return len(queries)

        self.page(self.queue)
        self.page(self.change)
        before = {url: count(url) for url in (self.queue, self.change)}
        for index in range(5):
            user = create_user(f'reader{index}')
            TicketMessage.objects.create(ticket=self.ticket, user=user.profile, body='Comment')
            Ticket.objects.create(title='Issue', user=user.profile, linked_item=create_problem(f'bus{index}'))
        for url in before:
            with self.subTest(url=url):
                self.assertLessEqual(count(url), before[url])
