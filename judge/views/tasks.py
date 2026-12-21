from functools import partial
from urllib.parse import urlsplit
from uuid import UUID

from celery.result import AsyncResult
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseBadRequest, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.urls import Resolver404, resolve, reverse
from django.utils.translation import gettext
from django.views.decorators.http import require_POST
try:
    from django.utils.http import url_has_allowed_host_and_scheme as is_safe_url
except ImportError:
    from django.utils.http import is_safe_url

from judge.tasks import failure, progress, success
from judge.utils.celery import redirect_to_task_status


def get_task_status(task_id, is_staff=False):
    result = AsyncResult(task_id)
    state = result.state
    if state == 'PROGRESS':
        info = result.info
        if isinstance(info, dict):
            return {
                'code': 'PROGRESS',
                'done': info.get('done', 0),
                'total': info.get('total', 0),
                'stage': info.get('stage', ''),
            }
        return {'code': 'WORKING'}
    elif state == 'SUCCESS':
        return {'code': 'SUCCESS'}
    elif state == 'REVOKED':
        return {'code': 'FAILURE', 'error': gettext('This task was cancelled.')}
    elif state == 'FAILURE':
        if is_staff:
            return {'code': 'FAILURE', 'error': str(result.info)}
        return {'code': 'FAILURE', 'error': gettext('An error occurred while running the task.')}
    else:
        return {'code': 'WORKING'}


def task_return_url(redirect):
    if not redirect:
        return reverse('home')
    try:
        target = resolve(urlsplit(redirect).path)
    except Resolver404:
        return reverse('home')
    # Completion handlers require a result and cannot serve as cancellation or failure exits.
    if target.url_name in ('problem_submissions_rejudge_success', 'problem_submissions_rescore_success'):
        return reverse('problem_manage_submissions', args=[target.kwargs['problem']])
    return redirect


@login_required
def task_status(request, task_id):
    try:
        UUID(task_id)
    except ValueError:
        raise Http404()

    redirect = request.GET.get('redirect')
    if not is_safe_url(redirect, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        redirect = None

    status = get_task_status(task_id, is_staff=request.user.is_staff)
    if status['code'] == 'SUCCESS' and redirect:
        return HttpResponseRedirect(redirect)

    return render(request, 'task_status.html', {
        'task_id': task_id, 'task_status': status, 'title': gettext('Task Progress'),
        'return_url': task_return_url(redirect),
        'message': request.GET.get('message', ''), 'redirect': redirect or '',
    })


@login_required
def task_status_ajax(request):
    task_id = request.GET.get('id')
    if not task_id:
        return HttpResponseBadRequest('Need to pass GET parameter "id"', content_type='text/plain')
    try:
        UUID(task_id)
    except ValueError:
        return HttpResponseBadRequest('Invalid task id', content_type='text/plain')
    return JsonResponse(get_task_status(task_id, is_staff=request.user.is_staff))


@require_POST
def demo_task(request, task, message):
    if not request.user.is_superuser:
        raise PermissionDenied()
    result = task.delay()
    return redirect_to_task_status(result, message=message, redirect=reverse('home'))


demo_success = partial(demo_task, task=success, message='Running example task that succeeds...')
demo_failure = partial(demo_task, task=failure, message='Running example task that fails...')
demo_progress = partial(demo_task, task=progress, message='Running example task that waits 10 seconds...')
