import errno
import os
import shutil
import tempfile
import zipfile
from contextlib import contextmanager, suppress
from gzip import open as gzip_open
from urllib.parse import unquote, urljoin, urlsplit

from django.conf import settings
from django.core.files.storage import default_storage

from judge.utils.iterator import chunk


class HashFileCache(object):
    def __init__(self, root, url, gzip=False):
        self.root = root
        self.url = url
        self.gzip = gzip

    def create(self, hash):
        try:
            os.makedirs(os.path.join(self.root, hash))
        except OSError as e:
            if e.errno != errno.EEXIST:
                raise

    def has_file(self, hash, file):
        return os.path.isfile(self.get_path(hash, file))

    def get_path(self, hash, file):
        return os.path.join(self.root, hash, file)

    def get_url(self, hash, file):
        return urljoin(self.url, '%s/%s' % (hash, file))

    def read_file(self, hash, file):
        return open(self.get_path(hash, file), 'rb')

    def read_data(self, hash, file):
        with self.read_file(hash, file) as f:
            return f.read()

    def cache_data(self, hash, file, data, url=True, gzip=True):
        if gzip and self.gzip:
            with gzip_open(self.get_path(hash, file + '.gz'), 'wb') as f:
                f.write(data)

        with open(self.get_path(hash, file), 'wb') as f:
            f.write(data)

        if url:
            return self.get_url(hash, file)


def export_filename(kind, object_id):
    return f'{kind}-{object_id}.zip'


@contextmanager
def export_archive(directory, name):
    directory = directory or '.'
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temp:
        path = temp.name
    try:
        with zipfile.ZipFile(path, 'w') as archive:
            yield archive
        if settings.FILE_UPLOAD_PERMISSIONS is not None:
            os.chmod(path, settings.FILE_UPLOAD_PERMISSIONS)
        os.replace(path, os.path.join(directory, name))
    finally:
        with suppress(FileNotFoundError):
            os.unlink(path)


def export_rows(queryset):
    # MySQL buffers result sets client-side. Fetch source bodies in bounded batches.
    ids = queryset.values_list('pk', flat=True).iterator()
    for group in chunk(ids, 64):
        yield from queryset.filter(pk__in=group)


def write_submission(archive, name, source, file_only, problem_code, user_id):
    if not file_only:
        archive.writestr(name, source)
        return
    filename = os.path.basename(unquote(urlsplit(source).path))
    path = os.path.join(settings.SUBMISSION_FILE_UPLOAD_MEDIA_DIR, problem_code, str(user_id), filename)
    with default_storage.open(path, 'rb') as uploaded, archive.open(name, 'w', force_zip64=True) as member:
        shutil.copyfileobj(uploaded, member)
