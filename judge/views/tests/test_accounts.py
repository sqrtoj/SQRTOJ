from types import SimpleNamespace

import pyotp
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core import mail
from django.core.cache import cache
from django.http import QueryDict
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils.translation import override
from lxml.html import fromstring

from judge.forms import ProfileForm
from judge.models import WebAuthnCredential
from judge.models.tests.util import create_organization, create_user
from judge.social_auth import get_username_password, make_profile


class AccountFlowTestCase(TestCase):
    fixtures = ['language_all.json']

    @override_settings(COMPRESS_ENABLED=False, INLINE_JQUERY=True)
    def test_basic_forms_defer_the_shared_scripts_in_dependency_order(self):
        for name in ('problem_list', 'auth_login', 'password_reset'):
            with self.subTest(name=name):
                page = self.client.get(reverse(name))
                doc = fromstring(page.content)
                scripts = doc.xpath('//head/script[@src]')
                self.assertEqual([node.get('src').split('/')[-1] for node in scripts[:5]], [
                    'jquery-3.4.1.min.js', 'jquery-cookie.js', 'preferences.js', 'scroll-regions.js', 'common.js',
                ])
                self.assertTrue(all('defer' in node.attrib for node in scripts))
                self.assertTrue(doc.xpath('//main//form//input[@name="csrfmiddlewaretoken" and @value]'))

    @override_settings(COMPRESS_ENABLED=False, INLINE_JQUERY=False, JQUERY_JS='/static/example.js')
    def test_custom_script_keeps_synchronous_dependencies(self):
        url = reverse('problem_list')
        self.assertContains(self.client.get(url), '<script src="/static/example.js" defer>')
        user = create_user('custom')
        user.profile.user_script = 'window.ready = !!window.jQuery;'
        user.profile.save(update_fields=['user_script'])
        self.client.force_login(user)
        page = self.client.get(url)
        self.assertContains(page, '<script src="/static/example.js"></script>')
        self.assertContains(page, '<script src="/static/common.js"></script>')
        self.assertContains(page, user.profile.user_script)

    def test_compact_mode_is_optional_and_scoped_to_the_viewer(self):
        guest = self.client.get('/')
        self.assertContains(guest, 'sqrtoj.density.guest')
        self.assertContains(guest, 'id="compact-toggle"', count=1)
        self.assertContains(guest, 'class="density-picker" hidden')
        self.assertEqual(fromstring(guest.content).xpath('//select[@id="compact-toggle"]/option/@value'),
                         ['default', 'compact', 'super-compact'])
        user = create_user('reader')
        self.client.force_login(user)
        for url in ['/', reverse('problem_list'), reverse('all_submissions')]:
            with self.subTest(url=url):
                page = self.client.get(url)
                self.assertContains(page, 'id="compact-toggle"', count=1)
                self.assertContains(page, 'sqrtoj.density.%s' % user.pk)
                self.assertNotContains(page, 'sqrtoj.density.guest')
                self.assertContains(page, 'value="super-compact"', count=1)

    def test_theme_toggle_uses_the_profile_palette_and_one_stylesheet(self):
        guest = self.client.get('/')
        self.assertContains(guest, 'id="theme-toggle"', count=1)
        self.assertContains(guest, 'data-theme="auto"')
        self.assertContains(guest, 'sqrtoj.theme.guest')
        user = create_user('solver')
        self.client.force_login(user)
        for palette, prefix in [('warm', ''), ('summer', 'summer/')]:
            for mode in ('auto', 'light', 'dark'):
                with self.subTest(palette=palette, mode=mode):
                    user.profile.site_palette = palette
                    user.profile.site_theme = mode
                    user.profile.save(update_fields=['site_palette', 'site_theme'])
                    page = self.client.get(reverse('user_list'))
                    self.assertContains(page, 'id="theme-toggle"', count=1)
                    self.assertContains(page, 'data-palette="%s" data-theme="%s"' % (palette, mode))
                    self.assertContains(page, 'sqrtoj.theme.%s' % user.pk)
                    expected = prefix + ('dark/' if mode == 'dark' else '') + 'style.css'
                    self.assertContains(page, 'href="/static/%s"' % expected)
                    self.assertContains(page, '/style.css"', count=1)

    def test_registration_retains_selected_organizations_after_validation(self):
        organization = create_organization('team', is_open=True, is_unlisted=False)
        create_organization('hidden', is_open=True, is_unlisted=True)
        response = self.client.post(reverse('registration_register'), {
            'username': 'invalid-name', 'timezone': 'Asia/Tokyo', 'organizations': [organization.id],
        })
        self.assertContains(response, 'aria-invalid="true"')
        self.assertContains(response, 'value="Asia/Tokyo" selected')
        self.assertContains(response, 'value="%d" id="id_organizations_0" checked' % organization.pk)
        self.assertNotContains(response, ' hidden</label>')
        self.assertNotContains(response, 'select2.js')

    @override_settings(TIMEZONE_MAP='/static/map.jpg')
    def test_optional_timezone_map_does_not_replace_the_native_field_or_preload_an_image(self):
        url = reverse('registration_register')
        body = fromstring(self.client.get(url).content)
        self.assertTrue(body.xpath('//select[@name="timezone" and not(@disabled)]'))
        picker, = body.xpath('//details[@data-zones and @hidden]')
        self.assertTrue(picker.xpath('.//img[@data-src="/static/map.jpg" and not(@src)]'))
        self.assertTrue(picker.xpath('.//*[@class="timezone-failure"]//button[@type="button"]'))
        with self.settings(TIMEZONE_MAP=None):
            self.assertNotContains(self.client.get(url), 'data-zones=')

    def test_account_forms_keep_the_return_path_and_optional_fields(self):
        path = '/problems/?search=tree&order=code'
        login = fromstring(self.client.get(reverse('auth_login'), {'next': path}).content)
        self.assertEqual(login.xpath('//main//input[@name="next"]/@value'), [path])
        self.assertTrue(login.xpath('//main//input[@autocomplete="current-password"]'))
        self.assertTrue(login.xpath('//main//a[@class="auth-recovery" and @href=$url]', url=reverse('password_reset')))
        signup = reverse('registration_register')
        blank = fromstring(self.client.get(signup).content)
        self.assertTrue(blank.xpath('//details[@class="optional-profile" and not(@open)]'))
        self.assertEqual(len(blank.xpath('//main//input[@autocomplete="new-password"]')), 2)
        bound = fromstring(self.client.post(signup, {'full_name': 'Lan', 'password1': 'discard-me'}).content)
        self.assertTrue(bound.xpath('//details[@open]//input[@name="full_name" and @value="Lan"]'))
        self.assertFalse(bound.xpath('//input[@type="password" and @value]'))

    def test_account_forms_expose_guarded_submit_state(self):
        for name in ('auth_login', 'registration_register', 'password_reset'):
            with self.subTest(name=name):
                page = fromstring(self.client.get(reverse(name)).content)
                forms = page.xpath('//main//form[contains(concat(" ", normalize-space(@class), " "), " auth-form ")]')
                self.assertTrue(forms)
                self.assertTrue(all(form.get('data-guard-submit') == '' for form in forms))

        self.assertContains(self.client.get('/admin/login/'), 'id="login-form"')
        self.assertContains(self.client.get('/admin/login/'), 'data-guard-submit')

    def test_recovery_and_registration_results_keep_the_account_entry_shell(self):
        pages = (
            ('password_reset', {}),
            ('password_reset_done', {}),
            ('password_reset_complete', {}),
            ('password_reset_confirm', {'uidb64': 'NA', 'token': 'bad'}),
            ('registration_activate', {'activation_key': 'not-valid'}),
            ('registration_activation_complete', {}),
            ('registration_disallowed', {}),
            ('registration_complete', {}),
        )
        for name, kwargs in pages:
            with self.subTest(name=name):
                page = fromstring(self.client.get(reverse(name, kwargs=kwargs)).content)
                self.assertEqual(len(page.xpath('//main//div[contains(@class, "account-entry")]')), 1)
                self.assertEqual(len(page.xpath('//main//img[contains(@src, "logo")]')), 1)
                self.assertTrue(page.xpath('//main//a[contains(@href, "%s")]' % reverse('auth_login')))

    def test_authenticated_security_pages_keep_the_account_entry_shell(self):
        user = create_user('security-shell')
        user.set_password('current-password')
        user.save(update_fields=['password'])
        self.client.force_login(user)

        password_page = fromstring(self.client.get(reverse('password_change')).content)
        self.assertEqual(len(password_page.xpath('//main//div[contains(@class, "account-entry")]')), 1)
        self.assertEqual(len(password_page.xpath('//main//img[contains(@src, "logo")]')), 1)
        self.assertEqual(password_page.xpath('//main//h1/text()'), ['Change your password'])
        self.assertTrue(password_page.xpath('//main//form[@class="auth-form"]//button[@type="submit"]'))
        self.assertEqual(
            password_page.xpath('//main//a[@href=$url]/text()', url=reverse('user_edit_profile')),
            ['Cancel'],
        )

        password_response = self.client.post(reverse('password_change'), {
            'old_password': 'current-password',
            'new_password1': 'new-password-123',
            'new_password2': 'new-password-123',
        })
        self.assertRedirects(password_response, reverse('password_change_done'), fetch_redirect_response=False)
        password_done = fromstring(self.client.get(reverse('password_change_done')).content)
        self.assertEqual(password_done.xpath('//main//a[contains(@class, "auth-primary-action")]/@href'),
                         [reverse('user_edit_profile')])
        self.assertEqual(password_done.xpath('//main//a[contains(@class, "auth-primary-action")]/text()'),
                         ['Return to profile settings'])

        user = create_user('security-shell-2')
        self.client.force_login(user)
        enable_response = self.client.get(reverse('enable_2fa'))
        self.assertEqual(enable_response.status_code, 200, enable_response.headers)
        enable_page = fromstring(enable_response.content)
        self.assertEqual(len(enable_page.xpath('//main//div[contains(@class, "account-entry")]')), 1)
        self.assertEqual(len(enable_page.xpath('//main//img[contains(@src, "logo")]')), 1)
        self.assertTrue(enable_page.xpath('//main//img[contains(@class, "totp-qr-code")]'))
        self.assertEqual(
            enable_page.xpath('//main//a[@href=$url]/text()', url=reverse('user_edit_profile')),
            ['Cancel'],
        )

        user.profile.totp_key = pyotp.random_base32()
        user.profile.is_totp_enabled = True
        user.profile.save(update_fields=['totp_key', 'is_totp_enabled'])
        login_page = fromstring(self.client.get(reverse('login_2fa')).content)
        self.assertEqual(len(login_page.xpath('//main//div[contains(@class, "account-entry")]')), 1)
        self.assertEqual(len(login_page.xpath('//main//img[contains(@src, "logo")]')), 1)
        self.assertTrue(login_page.xpath('//main//h1[text()="Two-factor authentication"]'))

    def test_profile_security_is_grouped_and_reports_two_factor_state(self):
        user = create_user('security-groups')
        self.client.force_login(user)
        page = fromstring(self.client.get(reverse('user_edit_profile')).content)
        security = page.xpath('//aside[contains(@class, "settings-security")]')[0]
        self.assertEqual(security.xpath('./h2/text()'), ['Account security'])
        expected_headings = ['Account actions', 'Two-factor authentication']
        if settings.WEBAUTHN_RP_ID:
            expected_headings.append('Security keys')
        self.assertEqual(security.xpath('.//h3/text()'), expected_headings)
        self.assertEqual(
            security.xpath('.//*[contains(@class, "settings-security-summary")]/text()')[0].strip(),
            'Two-factor authentication is not enabled.',
        )
        self.assertEqual(security.xpath('.//a[@href=$url]/text()', url=reverse('enable_2fa')), ['Enable'])
        self.assertFalse(security.xpath('.//a[@href=$url]/text()', url=reverse('disable_2fa')))

        user.profile.totp_key = pyotp.random_base32()
        user.profile.is_totp_enabled = True
        user.profile.save(update_fields=['totp_key', 'is_totp_enabled'])
        session = self.client.session
        session['2fa_passed'] = True
        session.save()
        enabled_response = self.client.get(reverse('user_edit_profile'))
        self.assertEqual(enabled_response.status_code, 200, enabled_response.headers)
        enabled_page = fromstring(enabled_response.content)
        enabled_security = enabled_page.xpath('//aside[contains(@class, "settings-security")]')[0]
        self.assertEqual(
            enabled_security.xpath('.//*[contains(@class, "settings-security-summary")]/text()')[0].strip(),
            'Two-factor authentication is enabled.',
        )
        self.assertEqual(enabled_security.xpath('.//a[@href=$url]/text()', url=reverse('refresh_2fa')), ['Refresh'])
        self.assertEqual(enabled_security.xpath('.//a[@href=$url]/text()', url=reverse('disable_2fa')), ['Disable'])

    def test_activation_links_use_the_site_and_configured_scheme_without_remote_images(self):
        key = 'sample-key'
        context = {'site': SimpleNamespace(name='Local Judge', domain='judge.example.test'),
                   'activation_key': key, 'expiration_days': 5}
        for scheme in (None, 'https', 'http'):
            with self.subTest(scheme=scheme):
                data = dict(context, DMOJ_SCHEME=scheme)
                activation_path = reverse('registration_activate', args=[key])
                link = '%s://%s%s' % (scheme or 'https', data['site'].domain, activation_path)
                plain = render_to_string('registration/activation_email.txt', data)
                html = fromstring(render_to_string('registration/activation_email.html', data))
                self.assertIn(link, plain)
                self.assertIn(data['site'].name, plain)
                self.assertEqual(html.xpath('//a/@href'), [link])
                self.assertFalse(html.xpath('//img'))
                self.assertEqual(html.xpath('//pre/text()'), [key])

    @override_settings(DMOJ_PASSWORD_RESET_LIMIT_COUNT=1)
    def test_reset_throttle_keeps_the_form_and_never_resends(self):
        address = '192.0.2.73'
        cache.delete('pwreset!' + address)
        self.addCleanup(cache.delete, 'pwreset!' + address)
        user = create_user('recovery')
        user.email = 'reader@example.test'
        user.set_password('test-only')
        user.save()
        path = reverse('password_reset')
        response = self.client.post(path, {'email': user.email}, secure=True, REMOTE_ADDR=address)
        self.assertRedirects(response, reverse('password_reset_done'), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        html = fromstring(mail.outbox[0].alternatives[0][0])
        link = html.xpath('//a/@href')[0]
        self.assertTrue(link.startswith('https://'))
        self.assertIn(link, mail.outbox[0].body)
        self.assertFalse(html.xpath('//img'))
        retry = self.client.post(path, {'email': user.email}, secure=True, REMOTE_ADDR=address)
        self.assertEqual(retry.status_code, 429)
        page = fromstring(retry.content)
        self.assertTrue(page.xpath('//main//form//*[@role="alert"]'))
        self.assertTrue(page.xpath('//main//input[@name="email" and @value=$address]', address=user.email))
        self.assertEqual(len(mail.outbox), 1)

    def test_invalid_activation_does_not_echo_key_in_feedback(self):
        response = self.client.get(reverse('registration_activate', args=['not-a-valid-link']))
        self.assertNotContains(response, 'not-a-valid-link is an invalid activation key')
        self.assertContains(response, 'href="%s"' % reverse('auth_login'))

    def test_two_factor_enrollment_renders_qr_and_associates_errors(self):
        self.client.force_login(create_user('enrollment'))
        url = reverse('enable_2fa')
        page = self.client.get(url)
        self.assertContains(page, 'src="data:image/png;base64,')
        form, = fromstring(page.content).xpath('//form[@id="totp-enable-form" and @data-guard-submit]')
        self.assertTrue(form.xpath('.//img[@width="256" and @height="256"]'))
        self.assertTrue(form.xpath('.//input[@inputmode="numeric" and not(@autofocus)]'))
        response = self.client.post(url, {'totp_or_scratch_code': 'bad'})
        doc = fromstring(response.content)
        self.assertTrue(doc.xpath('//input[@autofocus and @aria-describedby="verification-error"]'))
        self.assertContains(response, 'id="verification-error"')
        self.assertContains(response, 'href="%s"' % reverse('user_edit_profile'))

    def test_sign_in_and_password_forms_guard_interrupted_submissions(self):
        for action in ('auth_login', 'password_reset'):
            page = self.client.get(reverse(action))
            self.assertTrue(fromstring(page.content).xpath('//form[@class="auth-form" and @data-guard-submit]'))

    def test_second_factor_choices_match_remaining_codes(self):
        user = create_user('backup')
        user.profile.is_webauthn_enabled = True
        user.profile.save(update_fields=['is_webauthn_enabled'])
        self.client.force_login(user)
        url = reverse('login_2fa')
        for codes, offered in [('[]', False), ('["example"]', True)]:
            with self.subTest(codes=codes):
                user.profile.scratch_codes = codes
                user.profile.save(update_fields=['scratch_codes'])
                doc = fromstring(self.client.get(url).content)
                self.assertEqual(bool(doc.xpath('//input[@name="totp_or_scratch_code"]')), offered)
                self.assertFalse(doc.xpath('//input[@name="totp_or_scratch_code" and @inputmode="numeric"]'))
                self.assertTrue(doc.xpath('//button[@id="use-webauthn"]'))

    def test_two_factor_login_returns_to_requested_page(self):
        user = create_user('twofactor')
        user.profile.totp_key = pyotp.random_base32()
        user.profile.is_totp_enabled = True
        user.profile.save(update_fields=['totp_key', 'is_totp_enabled'])
        self.client.force_login(user)
        destination = reverse('problem_list')
        url = reverse('login_2fa') + '?next=' + destination
        page = self.client.get(url)
        self.assertNotContains(page, 'id="user-menu-toggle"')
        self.assertNotContains(page, 'security-key-login.js')
        code = pyotp.TOTP(user.profile.totp_key).now()
        response = self.client.post(url, {'totp_or_scratch_code': code})
        self.assertRedirects(response, destination)
        self.assertTrue(self.client.session['2fa_passed'])

    def test_security_key_prompt_keeps_code_fallback_and_cancel_outside_submit(self):
        user = create_user('keyuser')
        user.profile.is_webauthn_enabled = True
        user.profile.is_totp_enabled = True
        user.profile.save(update_fields=['is_webauthn_enabled', 'is_totp_enabled'])
        self.client.force_login(user)
        page = self.client.get(reverse('login_2fa'))
        self.assertContains(page, 'security-key-login.js', count=1)
        self.assertContains(page, 'data-url="%s"' % reverse('webauthn_assert'))
        form, = fromstring(page.content).xpath('//form[@id="2fa-form" and @data-guard-submit]')
        self.assertTrue(form.xpath('.//button[@type="button" and @id="cancel-webauthn" and @hidden]'))
        self.assertTrue(form.xpath('.//input[@name="totp_or_scratch_code" and @autocomplete="one-time-code"]'))
        self.assertTrue(form.xpath('.//input[@name="webauthn_response" and not(@value)]'))
        self.assertTrue(form.xpath('.//*[@role="status"]'))
        failed = self.client.post(reverse('login_2fa'), {'webauthn_response': 'invalid-test-response'})
        doc = fromstring(failed.content)
        self.assertTrue(doc.xpath('//*[@id="webauthn-feedback" and @role="alert"]'))
        self.assertTrue(doc.xpath('//button[@id="use-webauthn" and @aria-describedby="webauthn-feedback"]'))
        self.assertFalse(doc.xpath('//input[@name="totp_or_scratch_code" and @aria-invalid]'))
        self.assertNotContains(failed, 'invalid-test-response')
        self.assertFalse(self.client.session.get('2fa_passed'))

    def test_security_key_only_sign_in_has_a_recoverable_error_and_no_code_prompt(self):
        user = create_user('keyonly')
        user.profile.is_webauthn_enabled = True
        user.profile.save(update_fields=['is_webauthn_enabled'])
        self.client.force_login(user)
        path = reverse('login_2fa') + '?next=' + reverse('problem_list')
        page = self.client.post(path, {'webauthn_response': 'invalid-test-response'})
        self.assertEqual(page.status_code, 200)
        form, = fromstring(page.content).xpath('//form[@id="2fa-form"]')
        self.assertFalse(form.xpath('.//input[@name="totp_or_scratch_code"]'))
        self.assertTrue(form.xpath('.//button[@id="use-webauthn" and @type="button"]'))
        self.assertTrue(form.xpath('.//a[@id="reload-webauthn" and @href=$path]', path=path))
        self.assertTrue(form.xpath('.//noscript[normalize-space()]'))
        self.assertTrue(form.xpath('.//*[@role="alert" and normalize-space()]'))
        self.assertNotContains(page, 'invalid-test-response')
        self.assertFalse(self.client.session.get('2fa_passed'))


class SocialAccountTests(TestCase):
    fixtures = ['language_all.json']

    def setUp(self):
        self.reader = create_user('reader')
        self.settings = {
            'language': self.reader.profile.language_id, 'timezone': 'Asia/Tokyo', 'site_theme': 'dark',
            'site_palette': 'summer', 'ace_theme': 'auto', 'quick_submit_enabled': 'on',
        }

    @staticmethod
    def backend(data=None):
        factory = RequestFactory()
        request = factory.get('/') if data is None else factory.post('/', data)
        request.user = AnonymousUser()
        request.profile = None
        request.session = {}
        return SimpleNamespace(strategy=SimpleNamespace(request=request))

    def profile(self, data=None):
        return make_profile.__wrapped__(self.backend(data), self.reader, {}, is_new=True)

    @override_settings(AUTH_PASSWORD_VALIDATORS=[])
    def test_failed_social_registration_keeps_username_and_clears_both_passwords(self):
        credentials = {'username': 'reader', 'password': 'sample-input-a', 'password_confirm': 'sample-input-b'}
        with override('vi'):
            page = get_username_password.__wrapped__(self.backend(credentials), None)
        self.assertContains(page, 'value="reader"')
        self.assertContains(page, 'autocomplete="new-password"', count=2)
        self.assertContains(page, 'aria-describedby="id_password_confirm-error"')
        self.assertNotContains(page, 'sample-input')
        self.assertContains(page, 'Mật khẩu xác nhận không khớp.')

    def test_organization_choices_are_optional_and_preferences_are_saved(self):
        self.assertNotContains(self.profile(), 'name="organizations"')
        create_organization('open', is_open=True, is_unlisted=False)
        page = self.profile()
        self.assertContains(page, 'data-detect')
        self.assertContains(page, 'name="organizations"')
        for field in ('about', 'display_badge', 'newsletter', 'test_site'):
            self.assertNotContains(page, 'name="%s"' % field)
        self.assertIsNone(self.profile(self.settings))
        self.reader.profile.refresh_from_db()
        self.assertEqual(self.reader.profile.timezone, 'Asia/Tokyo')
        self.assertEqual(self.reader.profile.site_theme, 'dark')
        self.assertEqual(self.reader.profile.site_palette, 'summer')
        self.assertFalse(self.reader.profile.organizations.exists())

    def test_bound_timezone_and_checked_organization_survive_errors(self):
        team = create_organization('open', is_open=True, is_unlisted=False)
        hidden = create_organization('private', is_open=False)
        data = {**self.settings, 'organizations': [team.pk]}
        invalid = self.profile({**data, 'timezone': 'Unknown/Zone'})
        self.assertContains(invalid, 'data-entered="Unknown/Zone"')
        self.assertContains(invalid, 'data-unsaved', count=1)
        self.assertNotContains(invalid, 'data-detect')
        doc = fromstring(invalid.content)
        self.assertTrue(doc.xpath('//input[@name="organizations" and @value="%s" and @checked]' % team.pk))
        self.assertFalse(doc.xpath('//input[@name="organizations" and @value="%s"]' % hidden.pk))
        page = self.profile({**data, 'site_theme': 'unknown'})
        self.assertContains(page, 'value="Asia/Tokyo" selected')
        self.assertContains(page, 'aria-describedby="id_site_theme-error"')
        unavailable = self.profile({**data, 'organizations': [hidden.pk]})
        doc = fromstring(unavailable.content)
        self.assertTrue(doc.xpath('//fieldset[@aria-describedby="organizations-error"]'))
        self.assertTrue(doc.xpath('//input[@type="search" and @aria-describedby="organizations-error"]'))
        self.assertTrue(doc.xpath('//*[@id="organizations-error" and @role="alert"]'))
        self.assertTrue(doc.xpath('//*[@class="registration-choices" and @tabindex="-1"]//input[@type="checkbox"]'))
        self.assertIsNone(self.profile(data))
        self.assertEqual(list(self.reader.profile.organizations.all()), [team])


class ProfileOrganizationTests(TestCase):
    fixtures = ['language_all.json']

    def setUp(self):
        self.user = create_user('reader')
        self.first = create_organization('first', is_open=True, is_unlisted=False)
        self.second = create_organization('second', is_open=True, is_unlisted=False)
        self.hidden = create_organization('private')
        self.order = [str(self.second.pk), str(self.first.pk)]
        self.client.force_login(self.user)
        self.url = reverse('user_edit_profile')
        self.fields = {
            'language': self.user.profile.language_id, 'timezone': 'Asia/Tokyo', 'site_theme': 'dark',
            'site_palette': 'summer', 'ace_theme': 'auto', 'organizations': self.order,
        }

    def test_picker_preserves_selection_order_on_save_and_error(self):
        self.assertRedirects(self.client.post(self.url, self.fields), self.url)
        self.assertEqual(list(self.user.profile.organizations.all()), [self.second, self.first])
        saved = self.client.get(self.url)
        rejected = self.client.post(self.url, {**self.fields, 'timezone': 'bad'})
        self.assertNotContains(saved, 'data-unsaved')
        self.assertContains(rejected, 'data-unsaved', count=1)
        for page in (saved, rejected):
            self.assertContains(page, 'organization-picker.js', count=1)
            self.assertNotContains(page, 'sortedm2m/widget')
            select = fromstring(page.content).xpath('//select[@name="organizations" and @multiple]')[0]
            self.assertEqual(select.xpath('./option[@selected]/@value'), self.order)
            self.assertNotIn(str(self.hidden.pk), select.xpath('./option/@value'))

    def test_picker_accepts_legacy_values_and_keeps_membership_rules(self):
        form = ProfileForm(instance=self.user.profile)
        field = form.fields['organizations']
        for query in ('organizations=' + ','.join(self.order), 'organizations=' + '&organizations='.join(self.order)):
            data = field.widget.value_from_datadict(QueryDict(query), {}, 'organizations')
            self.assertEqual(field.clean(data), [self.second, self.first])
        self.assertEqual(field.widget.value_from_datadict(QueryDict(''), {}, 'organizations'), [])
        page = self.client.post(self.url, {**self.fields, 'organizations': [self.hidden.pk]})
        doc = fromstring(page.content)
        self.assertTrue(doc.xpath('//select[@name="organizations" and @aria-describedby="organizations-error"]'))
        self.assertTrue(doc.xpath('//*[@id="organizations-error" and @role="alert"]'))
        self.assertContains(page, 'One of the organizations is unavailable.')
        self.assertFalse(self.user.profile.organizations.exists())

    @override_settings(DMOJ_USER_MAX_ORGANIZATION_COUNT=1)
    def test_membership_errors_are_next_to_the_picker_and_keep_the_saved_memberships(self):
        self.first.admins.add(self.user.profile)
        self.user.profile.organizations.add(self.first)
        for selection, message in [(self.order, 'more than 1 public organization'), ([], 'cannot leave')]:
            with self.subTest(selection=selection):
                page = self.client.post(self.url, {**self.fields, 'organizations': selection})
                doc = fromstring(page.content)
                error, = doc.xpath('//fieldset/legend/following-sibling::*[1][@id="organizations-error"]')
                self.assertIn(message, error.text_content())
                selected = doc.xpath('//select[@name="organizations"]/option[@selected]/@value')
                self.assertEqual(selected, selection)
                self.assertEqual(list(self.user.profile.organizations.all()), [self.first])


@override_settings(WEBAUTHN_RP_ID='testserver', DMOJ_REQUIRE_STAFF_2FA=True)
class SecuritySettingsTests(TestCase):
    fixtures = ['language_all.json']

    def setUp(self):
        self.user = create_user('staff', is_staff=True)
        self.client.force_login(self.user)
        self.url = reverse('user_edit_profile')

    def enable_key(self):
        self.user.profile.is_webauthn_enabled = True
        self.user.profile.save(update_fields=['is_webauthn_enabled'])
        session = self.client.session
        session['2fa_passed'] = True
        session.save()
        return WebAuthnCredential.objects.create(user=self.user.profile, name='Desk <1>', cred_id='fixture',
                                                 public_key='unused', counter=0)

    def test_last_required_key_has_an_explanation_and_no_remove_button(self):
        key = self.enable_key()
        page = self.client.get(self.url)
        self.assertContains(page, 'Add another security key')
        self.assertNotContains(page, 'class="webauthn-delete')
        self.assertContains(page, 'id="dismiss-codes"')
        self.assertEqual(self.client.post(reverse('webauthn_delete', args=[key.pk])).status_code, 400)
        self.assertTrue(self.user.profile.webauthn_credentials.exists())

    def test_updated_list_after_removal_reflects_the_last_key_rule(self):
        self.enable_key()
        second = WebAuthnCredential.objects.create(user=self.user.profile, name='Another', cred_id='second',
                                                   public_key='unused', counter=0)
        for language in ('en', 'vi'):
            page = self.client.get(self.url, HTTP_ACCEPT_LANGUAGE=language)
            buttons = fromstring(page.content).xpath('//button[@data-delete-url]')
            self.assertEqual(len(buttons), 2)
            for button in buttons:
                self.assertNotIn('aria-label', button.attrib)
                self.assertTrue(button.text.strip())
                self.assertEqual(button.find('span').text, button.getparent().find('span').text)
        page = self.client.post(reverse('webauthn_delete', args=[second.pk]), HTTP_ACCEPT='application/json')
        data = page.json()
        self.assertTrue(data['webauthn'])
        self.assertFalse(data['totp'])
        self.assertNotIn('webauthn-delete', data['keys'])
        self.assertIn('Desk &lt;1&gt;', data['keys'])
        self.assertNotIn('fixture', data['keys'])

    def test_scratch_codes_are_hidden_until_enrollment(self):
        page = self.client.get(self.url)
        self.assertTrue(fromstring(page.content).xpath('//section[@id="scratch-tools" and @hidden]'))
        self.assertEqual(self.client.post(reverse('generate_scratch_codes')).status_code, 403)
