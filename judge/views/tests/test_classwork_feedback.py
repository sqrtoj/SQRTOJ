from django.test import TestCase
from django.urls import reverse
from lxml import html

from judge.models import ClassworkFeedback
from judge.models.tests.util import create_contest, create_organization, create_user


class PrivateFeedbackTests(TestCase):
    fixtures = ['language_all.json']

    def setUp(self):
        self.teacher = create_user('teacher')
        self.student = create_user('learner')
        self.peer = create_user('classmate')
        self.org = create_organization('calculus', admins=['teacher'])
        self.org.members.add(self.student.profile, self.peer.profile, self.teacher.profile)
        self.contest = create_contest('worksheet', is_visible=True, is_organization_private=True,
                                      organizations=[self.org.name], authors=['teacher'])
        self.route = reverse('classwork_feedback', args=[self.org.slug, self.contest.key, self.student.profile.pk])
        self.client.force_login(self.teacher)

    def test_teacher_sends_note_once_and_only_recipient_reads_it(self):
        page = self.client.get(self.route)
        self.assertEqual(page.status_code, 200)
        token, = html.fromstring(page.content).xpath('//input[@name="request_id"]/@value')
        data = {'request_id': token, 'body': 'Review <loop> bounds.'}
        for _ in range(2):
            self.assertRedirects(self.client.post(self.route, data), self.route)
        self.assertEqual(ClassworkFeedback.objects.count(), 1)
        self.assertEqual(self.client.post(self.route, dict(data, body='Changed')).status_code, 409)
        self.client.force_login(self.student)
        page = self.client.get(self.route)
        self.assertContains(page, 'Review &lt;loop&gt; bounds.')
        self.assertIn('no-store', page['Cache-Control'])
        self.assertNotContains(page, 'name="body"')
        self.assertEqual(self.client.post(self.route, data).status_code, 403)
        listing = self.client.get(reverse('contest_list_organization', args=[self.org.slug]))
        self.assertContains(listing, self.route)
        self.client.force_login(self.peer)
        self.assertEqual(self.client.get(self.route).status_code, 404)

    def test_revoked_membership_and_invitation(self):
        self.contest.is_private = True
        self.contest.save(update_fields=['is_private'])
        self.assertEqual(self.client.get(self.route).status_code, 404)
        self.contest.private_contestants.add(self.student.profile)
        self.assertContains(self.client.get(self.route), 'name="body"')
        self.client.force_login(self.student)
        self.org.members.remove(self.student.profile)
        self.assertEqual(self.client.get(self.route).status_code, 404)

    def test_reject_empty_message(self):
        page = self.client.post(self.route, {'body': '   '})
        self.assertEqual(page.status_code, 400)
        self.assertFalse(ClassworkFeedback.objects.exists())
