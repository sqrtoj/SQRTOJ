from gzip import decompress
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from compressor.storage import GzipCompressorFileStorage
from django.core.cache.backends.locmem import LocMemCache
from django.template import Context, Template
from django.test import SimpleTestCase, override_settings


@override_settings(COMPRESS_ENABLED=True, COMPRESS_OFFLINE=False, COMPRESS_OUTPUT_DIR='cache', COMPRESS_URL='/static/')
class CompressedAssetTests(SimpleTestCase):
    def test_bundles_follow_the_static_root_across_release_and_rollback(self):
        template = Template(
            '{% load compress %}'
            '{% compress js %}<script>window.previewLabel = "{{ label }}";</script>{% endcompress %}'
            '{% compress css %}<style>.preview { display: block; }</style>{% endcompress %}',
        )
        shared = LocMemCache('release-cache-test', {})
        self.addCleanup(shared.clear)
        with TemporaryDirectory() as folder, patch('compressor.cache.cache', shared):
            rendered = []
            for release in ('previous', 'current', 'previous'):
                root = Path(folder, release, 'static')
                storage = GzipCompressorFileStorage(location=root, base_url='/static/')
                with self.settings(COMPRESS_ROOT=str(root)), patch('compressor.storage.default_storage', storage):
                    outputs = [template.render(Context({'label': label})) for label in ('Read more', 'Đọc thêm')]
                rendered.append(outputs)
                with self.subTest(release=release):
                    self.assertNotEqual(*outputs)
                    for extension, count in [('js', 2), ('css', 1)]:
                        bundles = list((root / 'cache' / extension).glob(f'*.{extension}'))
                        self.assertEqual(len(bundles), count)
                        for bundle in bundles:
                            url = '/static/' + bundle.relative_to(root).as_posix()
                            self.assertIn(url, ''.join(outputs))
                            compressed = bundle.with_suffix(f'.{extension}.gz')
                            self.assertEqual(decompress(compressed.read_bytes()), bundle.read_bytes())
            self.assertEqual(rendered[0], rendered[1])
            self.assertEqual(rendered[0], rendered[2])
