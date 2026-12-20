import hashlib

from django.core import signing
from django.core.cache import cache
from django.http import HttpResponseBadRequest
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from kombu.exceptions import OperationalError

from judge.tasks.submission import rejudge_submissions, rejudgeable_submissions
from judge.utils.celery import redirect_to_task_status

REVIEW_SALT = 'judge.rejudge-all'
REVIEW_TTL = 600


def selection_signature(request, ids, worker_scope):
    # Bind implicit scopes (such as the current contest) as well as the filters in the URL.
    digest = hashlib.sha256(','.join(map(str, ids)).encode()).hexdigest()
    return [request.user.pk, request.get_full_path(), digest, worker_scope]


@never_cache
def review_rejudge(request, queryset, scope, worker_scope, *, return_url=None):
    managing_problem = return_url is not None
    if not managing_problem:
        query = request.GET.copy()
        del query['rejudge']
        return_url = request.path + ('?' + query.urlencode() if query else '')
    error = None
    status = 200
    can_confirm = True
    confirmed = None
    if request.method == 'POST':
        token = request.POST.get('selection', '')
        try:
            last_id, confirmed = signing.loads(token, salt=REVIEW_SALT, max_age=REVIEW_TTL)
        except signing.SignatureExpired:
            error = _('This review expired. Check the updated counts before confirming.')
            status = 409
        except signing.BadSignature:
            return HttpResponseBadRequest()

    # New arrivals must never enter a batch between review and confirmation.
    if confirmed is None:
        last_id = queryset.order_by('-pk').first() or 0
    queryset = queryset.filter(pk__lte=last_id)
    ids = list(rejudgeable_submissions(queryset, request.user).order_by('pk').iterator())
    selection = selection_signature(request, ids, worker_scope)
    if confirmed is not None:
        if not ids or confirmed != selection:
            error = _('The selection changed. Review the updated counts before confirming.')
            status = 409
        elif not cache.add('rejudge-submitted:' + token.rsplit(':', 1)[-1], True, REVIEW_TTL):
            error = _('This request was already submitted. Check the submission list.')
            status = 409
            can_confirm = False
        else:
            try:
                task = rejudge_submissions.apply_async(args=(ids, request.user.pk), kwargs=worker_scope, retry=False)
            except OperationalError:
                error = _('Could not reach the queue. Check the submission list before trying again.')
                status = 503
                can_confirm = False
            else:
                return redirect_to_task_status(task, message=_('Scheduling submissions for rejudging…'),
                                               redirect=return_url)

    return render(request, 'submission/rejudge-all.html', {
        'title': _('Rejudge selected submissions') if managing_problem else _('Rejudge all'),
        'return_label': _('Manage submissions') if managing_problem else _('Submissions'),
        'return_url': return_url,
        'scope': [(name, value) for name, value in scope if value],
        'eligible': len(ids),
        'skipped': queryset.count() - len(ids),
        'last_id': last_id,
        'selection': signing.dumps([last_id, selection], salt=REVIEW_SALT) if ids and can_confirm else None,
        'error': error,
    }, status=status)
