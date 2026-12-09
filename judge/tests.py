from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from django.test import SimpleTestCase, override_settings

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
