from functools import lru_cache

from compressor.cache import get_hexdigest, simple_cachekey
from compressor.conf import settings


@lru_cache(maxsize=8)
def _bundle_namespace(root, directory, url):
    return get_hexdigest(f'{root}\0{directory}\0{url}', 16)


def compressor_cache_key(key):
    # Releases share Redis but each serves its own collected files.
    namespace = _bundle_namespace(settings.COMPRESS_ROOT, settings.COMPRESS_OUTPUT_DIR, settings.COMPRESS_URL)
    return simple_cachekey(f'{namespace}.{key}')
