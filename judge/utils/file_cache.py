import os
import tempfile
from gzip import open as gzip_open
from urllib.parse import urljoin


class HashFileCache(object):
    def __init__(self, root, url, gzip=False):
        self.root = root
        self.url = url.rstrip('/') + '/' if url else ''
        self.gzip = gzip

    def create(self, hash):
        os.makedirs(os.path.join(self.root, hash), exist_ok=True)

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

    def _write_atomic(self, path, data, compress=False):
        directory = os.path.dirname(path)
        os.makedirs(directory, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=directory)
        try:
            if compress:
                with os.fdopen(fd, 'wb') as raw_file:
                    with gzip_open(raw_file, 'wb') as gzip_file:
                        gzip_file.write(data)
            else:
                with os.fdopen(fd, 'wb') as raw_file:
                    raw_file.write(data)
            os.chmod(tmp_path, 0o644)
            os.replace(tmp_path, path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def cache_data(self, hash, file, data, url=True, gzip=True):
        if gzip and self.gzip:
            self._write_atomic(self.get_path(hash, file + '.gz'), data, compress=True)

        self._write_atomic(self.get_path(hash, file), data, compress=False)

        if url:
            return self.get_url(hash, file)
