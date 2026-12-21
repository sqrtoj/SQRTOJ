from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import Mock, patch

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.contrib.messages.storage.cookie import CookieStorage
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import resolve, reverse


@skipUnless('newsletter' in settings.INSTALLED_APPS, 'Optional newsletter backend is disabled')
@override_settings(ROOT_URLCONF='dmoj.urls')
class NewsletterTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = SimpleNamespace(is_authenticated=True)

    def dispatch(self, name, method='get', signed_in=True):
        url = reverse('newsletter_' + name, args=['rounds'])
        request = getattr(self.factory, method)(url)
        request.user = self.user if signed_in else AnonymousUser()
        request._messages = CookieStorage(request)
        match = resolve(url)
        return match.func(request, **match.kwargs)

    def test_bookmarks_and_expired_sessions_return_to_review(self):
        for action in ('subscribe', 'unsubscribe'):
            for method, signed_in in (('get', True), ('head', True), ('post', False)):
                with self.subTest(action=action, method=method, signed_in=signed_in):
                    response = self.dispatch(action + '_confirm', method, signed_in)
                    self.assertEqual(response.status_code, 302)
                    self.assertEqual(response.url, reverse('newsletter_%s_request' % action, args=['rounds']))

    @patch('newsletter.views.get_object_or_404')
    @patch('newsletter.models.Subscription.objects')
    def test_review_uses_membership_and_never_creates_a_subscription(self, subscriptions, get_newsletter):
        get_newsletter.return_value = SimpleNamespace(slug='rounds')
        for action in ('subscribe', 'unsubscribe'):
            for subscribed in (False, True):
                with self.subTest(action=action, subscribed=subscribed):
                    subscriptions.filter.return_value.exists.return_value = subscribed
                    response = self.dispatch(action + '_request')
                    self.assertEqual(response.context_data['already_applied'], subscribed == (action == 'subscribe'))
                    subscriptions.filter.assert_called_with(newsletter=get_newsletter.return_value, user=self.user,
                                                            subscribed=True)
        subscriptions.get_or_create.assert_not_called()

    @patch('newsletter.views.get_object_or_404')
    @patch('newsletter.models.Subscription.objects')
    def test_explicit_confirmation_returns_to_detail_without_replaying_post(self, subscriptions, get_newsletter):
        for action in ('subscribe', 'unsubscribe'):
            with self.subTest(action=action):
                subscription = Mock(subscribed=action == 'unsubscribe')
                subscriptions.get_or_create.return_value = (subscription, False)
                subscriptions.get.return_value = subscription
                response = self.dispatch(action + '_confirm', 'post')
                subscription.save.assert_called_once_with()
                self.assertEqual(subscription.subscribed, action == 'subscribe')
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, reverse('newsletter_detail', args=['rounds']))
