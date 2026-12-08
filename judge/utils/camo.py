import hmac
from hashlib import sha1
from urllib.parse import urlparse

from django.conf import settings

from judge.utils.unicode import utf8bytes


def _parse_origin_rule(raw_url):
    parsed = urlparse(raw_url.strip())
    return parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip('/')


def _matches_origin(parsed_url, rule):
    scheme, netloc, path = rule
    if not netloc:
        return False
    if scheme and parsed_url.scheme.lower() != scheme:
        return False
    if parsed_url.netloc.lower() != netloc:
        return False
    if not path:
        return True
    target_path = parsed_url.path or ''
    return target_path == path or target_path.startswith(path + '/')


class CamoClient(object):
    """Based on https://github.com/sionide21/camo-client"""

    def __init__(self, server, key, excluded=(), https=False):
        self.server = server.rstrip('/')
        self.key = key
        self.https = https
        self.excluded = (excluded,) if isinstance(excluded, str) else tuple(excluded)
        self._server_rule = _parse_origin_rule(self.server)
        self._excluded_rules = tuple(_parse_origin_rule(item) for item in self.excluded)

    def image_url(self, url):
        return '%s/%s/%s' % (self.server,
                             hmac.new(utf8bytes(self.key), utf8bytes(url), sha1).hexdigest(),
                             utf8bytes(url).hex())

    def rewrite_url(self, url):
        if not url:
            return url
        cleaned = url.strip()
        if cleaned.startswith('//'):
            cleaned = ('https:' if self.https else 'http:') + cleaned
        parsed = urlparse(cleaned)
        scheme = parsed.scheme.lower()
        if scheme not in ('http', 'https') or not parsed.netloc:
            return url
        if _matches_origin(parsed, self._server_rule):
            return cleaned
        if any(_matches_origin(parsed, rule) for rule in self._excluded_rules):
            return cleaned
        return self.image_url(cleaned)

    def update_tree(self, doc):
        for img in doc.xpath('.//img'):
            for attr in ('src', 'data-src'):
                if img.get(attr):
                    img.set(attr, self.rewrite_url(img.get(attr)))
        for obj in doc.xpath('.//object'):
            if obj.get('data'):
                obj.set('data', self.rewrite_url(obj.get('data')))


if settings.DMOJ_CAMO_URL and settings.DMOJ_CAMO_KEY:
    client = CamoClient(settings.DMOJ_CAMO_URL, key=settings.DMOJ_CAMO_KEY,
                        excluded=settings.DMOJ_CAMO_EXCLUDE,
                        https=settings.DMOJ_CAMO_HTTPS)
else:
    client = None
