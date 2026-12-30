from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser
from django.db import DatabaseError
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils.functional import SimpleLazyObject
from django.utils.translation import override

from judge.utils.views import generic_message
from judge.views import error, widgets


class ErrorPageTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().get('/private/123456/?action=private-action')
        self.request.user = AnonymousUser()

    def test_error_pages_do_not_need_database_or_reflect_private_links(self):
        for code in (400, 403, 404, 500):
            with self.subTest(code=code):
                response = getattr(error, 'error%d' % code)(self.request)
                self.assertEqual(response.status_code, code)
                self.assertEqual(response['Referrer-Policy'], 'no-referrer')
                self.assertIn('no-store', response['Cache-Control'])
                self.assertIn(b'href="/"', response.content)
                self.assertNotIn(b'/private/', response.content)
                self.assertNotIn(b'private-action', response.content)
                self.assertNotIn(b'<form', response.content)
                self.assertNotIn(b'http-equiv="refresh"', response.content)
                self.assertIn(b'sqrtoj.theme.guest', response.content)
                self.assertEqual(b'href="/submissions/"' in response.content, code == 500)
                self.assertEqual(reverse('auth_login').encode() in response.content, code == 403)

    def test_recovery_uses_the_site_default_or_the_signed_in_profile_without_context_processors(self):
        with self.settings(DMOJ_DEFAULT_SITE_PALETTE='summer'):
            response = error.error403(self.request)
            self.assertContains(response, 'data-palette="summer" data-theme="auto"', status_code=403)
        self.request.user = SimpleNamespace(is_authenticated=True, pk=42, is_superuser=False)
        self.request.profile = SimpleNamespace(site_palette='summer', site_theme='light')
        for code in (400, 403, 404, 500):
            with self.subTest(code=code):
                response = getattr(error, 'error%d' % code)(self.request)
                self.assertContains(response, 'data-palette="summer" data-theme="light"', status_code=code)
                self.assertContains(response, 'sqrtoj.density.42', status_code=code)

    def test_error_before_authentication_is_still_readable(self):
        del self.request.user
        self.assertContains(error.error400(self.request), 'HTTP 400', status_code=400)

    def test_database_failure_does_not_require_a_session_or_expose_diagnostics(self):
        def unavailable():
            raise DatabaseError('test failure')

        self.request.user = SimpleLazyObject(unavailable)
        try:
            raise RuntimeError('unavailable details')
        except RuntimeError:
            page = error.error500(self.request)
        self.assertNotContains(page, 'unavailable details', status_code=500)
        self.assertContains(page, 'HTTP 500', status_code=500)

    def test_diagnostics_require_superuser_and_are_escaped(self):
        for superuser, impersonating in ((False, False), (True, True), (True, False)):
            with self.subTest(superuser=superuser, impersonating=impersonating):
                self.request.user = SimpleNamespace(is_authenticated=True, pk=42, is_superuser=superuser,
                                                    is_impersonate=impersonating)
                self.request.profile = SimpleNamespace(site_palette='summer', site_theme='dark')
                try:
                    raise RuntimeError('diagnostic <test-tag>')
                except RuntimeError:
                    page = error.error500(self.request)
                self.assertNotIn(b'<test-tag>', page.content)
                self.assertEqual(b'&lt;test-tag&gt;' in page.content, superuser and not impersonating)
                self.assertIn(b'data-palette="summer" data-theme="dark"', page.content)
                self.assertIn(b'sqrtoj.theme.42', page.content)

    def test_failed_csrf_does_not_redirect_to_post_only_url(self):
        request = RequestFactory().post('/post-only/', {'text': 'private-input'})
        request.resolver_match = None
        with override('en'):
            response = widgets.csrf_failure(request, reason='details')
        self.assertContains(response, 'copy any unsaved changes', status_code=403)
        self.assertNotIn('Location', response)
        self.assertNotIn(b'private-input', response.content)
        ajax = RequestFactory().post('/post-only/', HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        result = widgets.csrf_failure(ajax)
        self.assertEqual(result.status_code, 403)
        self.assertEqual(result['Content-Type'], 'application/json')


class GenericMessageTests(TestCase):
    fixtures = ['language_all.json']

    def test_public_page_preserves_the_host_and_return_links(self):
        response = self.client.get(reverse('home'))
        self.assertContains(response, 'property="og:image" content="http://testserver/')
        self.assertContains(response, 'rel="canonical"')
        self.assertContains(response, '?issue_url=')

    def test_token_pages_use_only_safe_navigation_and_metadata(self):
        for path in (reverse('registration_activate', args=['private-key']),
                     reverse('password_reset_confirm', args=['NA', 'private-key'])):
            with self.subTest(path=path):
                page = self.client.get(path, {'key': 'private-query'}, secure=True)
                self.assertNotContains(page, 'private-key')
                self.assertNotContains(page, 'private-query')
                self.assertNotContains(page, 'property="og:')
                self.assertNotContains(page, 'rel="canonical"')
                self.assertNotContains(page, '?issue_url=')
                self.assertContains(page, 'name="referrer" content="strict-origin"')
                self.assertContains(page, 'id="set_language" data-private')
                self.assertContains(page, 'name="next" value="/"')

    def test_permission_error_has_no_unsafe_return_path(self):
        response = self.client.get('/')
        request = response.wsgi_request
        request.path = '/private/path/'
        page = generic_message(request, 'Access denied', 'Private item', status=403)
        self.assertContains(page, 'id="message-title"', status_code=403)
        self.assertContains(page, 'href="%s"' % reverse('auth_login'), status_code=403)
        self.assertNotContains(page, '/private/path/', status_code=403)
        self.assertNotContains(page, 'rel="canonical"', status_code=403)
        self.assertNotContains(page, '?issue_url=', status_code=403)
        self.assertNotContains(page, 'property="og:', status_code=403)
