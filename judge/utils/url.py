import urllib.parse

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

URL_VALIDATOR = URLValidator(schemes=['http', 'https'])


def get_absolute_url(url, host):
    if not url:
        return url
    cleaned = url.strip()
    if cleaned.startswith('//'):
        raise ValidationError('Protocol-relative URLs are not allowed.')
    try:
        URL_VALIDATOR(cleaned)
        return cleaned
    except ValidationError:
        if not host:
            return cleaned
        return urllib.parse.urljoin(host.rstrip('/') + '/', cleaned)


def get_absolute_submission_file_url(source):
    return get_absolute_url(source, settings.SITE_FULL_URL)


def get_absolute_pdf_url(pdf_url):
    return get_absolute_url(pdf_url, settings.SITE_FULL_URL)
