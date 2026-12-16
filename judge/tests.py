from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from django.contrib.auth.models import User
from django.core import mail
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from lxml import html

from judge.utils.file_cache import export_archive, export_filename, write_submission


class ExportArchiveTests(SimpleTestCase):
    def test_failed_refresh_preserves_published_archive(self):
        with TemporaryDirectory() as root:
            name = export_filename('contest', 1)
            with export_archive(root, name) as archive:
                archive.writestr('source', b'first')
            with self.assertRaises(OSError), export_archive(root, name) as archive:
                archive.writestr('source', b'second')
                raise OSError('storage unavailable')
            self.assertEqual([path.name for path in Path(root).iterdir()], [name])
            with ZipFile(Path(root, name)) as archive:
                self.assertEqual(archive.read('source'), b'first')
            self.assertNotEqual(name, export_filename('user', 1))

    def test_export_includes_uploaded_bytes(self):
        with TemporaryDirectory() as root, override_settings(MEDIA_ROOT=root, SUBMISSION_FILE_UPLOAD_MEDIA_DIR='files'):
            upload = Path(root, 'files', 'sum', '4', 'program.bin')
            upload.parent.mkdir(parents=True)
            upload.write_bytes(bytes(range(256)))
            with export_archive(root, 'user-3.zip') as archive:
                write_submission(archive, 'program.bin', '/uploads/sum/4/program.bin', True, 'sum', 4)
            with ZipFile(Path(root, 'user-3.zip')) as archive:
                self.assertEqual(archive.read('program.bin'), upload.read_bytes())


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class PasswordResetEmailTests(TestCase):
    def test_reset_message_uses_an_absolute_site_logo_and_keeps_the_reset_link(self):
        account = User.objects.create_user('reset_reader', email='reset@example.org', password='test-password')
        for static_url, expected in [('/assets/', 'https://testserver/assets/'),
                                     ('https://static.example.org/ui/', 'https://static.example.org/ui/')]:
            with self.subTest(static_url=static_url), self.settings(STATIC_URL=static_url):
                response = self.client.post(reverse('password_reset'), {'email': account.email},
                                            secure=True, REMOTE_ADDR='192.0.2.43')
                self.assertEqual(response.status_code, 302)
                email = mail.outbox[-1]
                content, mimetype = email.alternatives[0]
                self.assertEqual(mimetype, 'text/html')
                doc = html.fromstring(content)
                self.assertEqual(doc.xpath('//img/@src'), [expected + 'icons/apple-touch-icon-180x180.png'])
                self.assertTrue(doc.xpath('//img/@alt')[0])
                reset_url, = doc.xpath('//a/@href')
                self.assertIn(reset_url, email.body)
