import base64
import logging

import requests
from django.conf import settings
from django.template.loader import get_template
from django.utils import translation
from django.utils.translation import gettext

from judge.utils.problems import statement_context

logger = logging.getLogger('judge.problem.pdf')


PDFOID_URL = settings.DMOJ_PDF_PDFOID_URL
PDF_RENDERING_ENABLED = PDFOID_URL is not None


def render_statement_pdf(problem, language, base_url):
    with translation.override(language):
        translated = problem.translations.filter(language=language).first()
        context = statement_context(problem, translated, language)
        if problem.pdf_url and not context['description'].strip():
            raise RuntimeError('Use the original PDF statement')
        context.update(problem=problem, base_url=base_url, LANGUAGE_CODE=language)
        html = get_template('problem/raw.html').render(context)
        html = html.replace('"//', '"https://').replace("'//", "'https://")
        return render_pdf(title=context['problem_name'], html=html)


def render_pdf(*, title: str, html: str, footer: bool = False) -> bytes:
    if not PDF_RENDERING_ENABLED:
        raise RuntimeError("pdfoid is not configured, can't render PDFs")

    if footer:
        footer_template = (
            '<center style="margin: 0 auto; font-family: Segoe UI; font-size: 10px">' +
            gettext('Page {page_number} of {total_pages}') +
            '</center>')
    else:
        footer_template = None

    try:
        response = requests.post(
            PDFOID_URL,
            data={
                'html': html,
                'title': title,
                'footer-template': footer_template,
                'wait-for-class': 'math-loaded',
                'wait-for-duration-secs': 15,
            },
            timeout=getattr(settings, 'DMOJ_PDF_PDFOID_TIMEOUT', 30),
        )
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.exception('Failed to render PDF via pdfoid')
        raise RuntimeError('Failed to render PDF via pdfoid') from exc

    if not isinstance(data, dict) or not data.get('success'):
        error = data.get('error', 'Unknown pdfoid error') if isinstance(data, dict) else 'Invalid pdfoid response'
        raise RuntimeError(error)

    try:
        return base64.b64decode(data['pdf'])
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError('Invalid PDF data in pdfoid response') from exc
