import json
import logging
import os
import re
import uuid
from urllib.parse import urljoin

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest, HttpResponseForbidden, \
    HttpResponseRedirect, HttpResponseServerError
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST
try:
    from django.utils.http import url_has_allowed_host_and_scheme as is_safe_url
except ImportError:
    from django.utils.http import is_safe_url
from martor.api import imgur_uploader

from judge.models import Submission
from judge.utils.upload_security import validate_image_upload
from judge.utils.views import generic_message
from judge.views.error import error_response

__all__ = ['rejudge_submission']

logger = logging.getLogger('judge.views.widgets')
SAFE_SUBMISSION_EXT_RE = re.compile(r'^\.[a-z0-9]{1,10}$')


@login_required
@require_POST
def rejudge_submission(request):
    try:
        submission_id = int(request.POST['id'])
    except (KeyError, ValueError):
        return HttpResponseBadRequest()
    if submission_id <= 0:
        return HttpResponseBadRequest()

    try:
        submission = Submission.objects.select_related('problem', 'source').get(id=submission_id)
    except Submission.DoesNotExist:
        return HttpResponseBadRequest()

    if not submission.problem.is_rejudgeable_by(request.user):
        return HttpResponseForbidden()

    if submission.is_locked or not submission.is_graded or not hasattr(submission, 'source'):
        return generic_message(request, _('Rejudge'), _('This submission cannot be rejudged right now.'), status=409)
    if not submission.judge(rejudge=True, rejudge_user=request.user):
        return generic_message(request, _('Rejudge'),
                               _('The judge did not accept the submission. Rejudging stopped.'), status=503)

    redirect = request.POST.get('path', None)
    if redirect and is_safe_url(redirect, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return HttpResponseRedirect(redirect)
    return HttpResponse('success', content_type='text/plain')


def django_uploader(image, user_id=None, validate=True):
    if validate:
        validate_image_upload(image, user_id=user_id)
    ext = os.path.splitext(image.name)[1].lower()
    name = str(uuid.uuid4()) + ext
    default_storage.save(os.path.join(settings.MARTOR_UPLOAD_MEDIA_DIR, name), image)
    url_base = getattr(settings, 'MARTOR_UPLOAD_URL_PREFIX',
                       urljoin(settings.MEDIA_URL, settings.MARTOR_UPLOAD_MEDIA_DIR))
    if not url_base.endswith('/'):
        url_base += '/'
    image_name = getattr(image, 'name', '') or ''
    return json.dumps({
        'status': 200,
        'name': image_name,
        'link': urljoin(url_base, name),
    })


def pdf_statement_uploader(statement):
    ext = os.path.splitext(statement.name)[1].lower()
    name = str(uuid.uuid4()) + ext
    default_storage.save(os.path.join(settings.PDF_STATEMENT_UPLOAD_MEDIA_DIR, name), statement)
    url_base = getattr(settings, 'PDF_STATEMENT_UPLOAD_URL_PREFIX',
                       urljoin(settings.MEDIA_URL, settings.PDF_STATEMENT_UPLOAD_MEDIA_DIR))
    if not url_base.endswith('/'):
        url_base += '/'
    return urljoin(url_base, name)


def submission_uploader(submission_file, problem_code, user_id):
    ext = os.path.splitext(submission_file.name)[1].lower()
    if ext and not SAFE_SUBMISSION_EXT_RE.match(ext):
        raise ValidationError('Invalid submission file extension.')
    name = str(uuid.uuid4()) + ext
    storage_path = os.path.join(
        settings.SUBMISSION_FILE_UPLOAD_MEDIA_DIR,
        str(problem_code),
        str(user_id),
        name,
    )
    default_storage.save(storage_path, submission_file)
    url_base = getattr(settings, 'SUBMISSION_FILE_UPLOAD_URL_PREFIX',
                       urljoin(settings.MEDIA_URL, settings.SUBMISSION_FILE_UPLOAD_MEDIA_DIR))
    if not url_base.endswith('/'):
        url_base += '/'
    return urljoin(url_base, f'{problem_code}/{user_id}/{name}')


@login_required
def martor_image_uploader(request):
    is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest' or (
        callable(getattr(request, 'is_ajax', None)) and request.is_ajax()
    )
    if request.method != 'POST' or not is_ajax or 'markdown-image-upload' not in request.FILES:
        return HttpResponseBadRequest(
            json.dumps({'status': 400, 'error': 'Invalid request'}),
            content_type='application/json',
        )

    image = request.FILES['markdown-image-upload']
    try:
        validate_image_upload(image, user_id=request.user.pk)
        if request.user.is_staff or request.user.has_perm('judge.can_upload_image'):
            data = django_uploader(image, user_id=request.user.pk, validate=False)
        else:
            data = imgur_uploader(image)
    except ValidationError as error:
        error_msg = error.messages[0] if getattr(error, 'messages', None) else str(error)
        return HttpResponseBadRequest(
            json.dumps({'status': 400, 'error': error_msg}),
            content_type='application/json',
        )
    except Exception:
        logger.exception('Martor image upload failed')
        return HttpResponseServerError(
            json.dumps({'status': 500, 'error': 'Upload failed'}),
            content_type='application/json',
        )

    status_code = 200
    try:
        payload = json.loads(data)
        if isinstance(payload, dict) and 'status' in payload:
            raw_status = int(payload['status'])
            if 100 <= raw_status <= 599:
                status_code = raw_status
    except (ValueError, TypeError):
        pass

    return HttpResponse(data, content_type='application/json', status=status_code)


def csrf_failure(request: HttpRequest, reason=''):
    is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest' or (
        callable(getattr(request, 'is_ajax', None)) and request.is_ajax()
    )
    if is_ajax:
        return HttpResponseForbidden(
            json.dumps({'error': 'CSRF verification failed.'}),
            content_type='application/json',
        )

    # Staff action URLs accept POST only. Redirecting to them would replace the failure with a 405.
    if request.resolver_match and request.resolver_match.namespace == 'admin':
        return render(request, 'admin/csrf_failure.html', {
            'title': _('Action not performed'),
            'available_apps': [],
        }, status=403)

    return error_response(request, 403, _('Action not performed'),
                          _('We could not verify this request. Go back and copy any unsaved changes before '
                            'reloading the form.'))
