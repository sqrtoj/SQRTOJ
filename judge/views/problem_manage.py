from celery.result import AsyncResult
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Max
from django.http import Http404, HttpResponse, HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _, ngettext
from django.views.decorators.cache import never_cache
from django.views.generic import DetailView
from django.views.generic.detail import BaseDetailView
from kombu.exceptions import OperationalError

from judge.forms import ProblemRejudgeForm
from judge.models import Problem
from judge.tasks import rescore_problem
from judge.tasks.submission import rejudgeable_submissions
from judge.utils.celery import redirect_to_task_status
from judge.utils.submission_visibility import filter_visible_contests
from judge.utils.views import TitleMixin
from judge.views.problem import ProblemMixin
from judge.views.submission_rejudge import REVIEW_TTL, review_rejudge

RESCORE_SALT = 'judge.rescore-problem'


def rescore_snapshot(problem, user):
    totals = problem.submission_set.aggregate(count=Count('pk'), last=Max('pk'))
    return dict(totals, problem=problem.pk, user=user.pk, points=str(problem.points), partial=problem.partial)


class ManageProblemSubmissionMixin(ProblemMixin):
    def get_object(self, queryset=None):
        problem = super().get_object(queryset)
        user = self.request.user
        if not problem.is_subs_manageable_by(user):
            raise Http404()
        return problem

    def filtered_submissions(self, filters):
        matches = filters.filter_submissions(self.object.submission_set.all())
        return filter_visible_contests(matches, self.request.user, limit_to_batch=True)


class ManageProblemSubmissionActionMixin(ManageProblemSubmissionMixin):
    def perform_action(self):
        raise NotImplementedError()

    def get(self, request, *args, **kwargs):
        raise Http404()

    def post(self, request, *args, **kwargs):
        try:
            self.object = self.get_object()
        except Http404:
            return self.no_such_problem()
        else:
            return self.perform_action()


@method_decorator(never_cache, name='dispatch')
class ManageProblemSubmissionView(TitleMixin, ManageProblemSubmissionMixin, DetailView):
    template_name = 'problem/manage_submission.html'

    def get_title(self):
        return _('Managing submissions for %s') % (self.object.name,)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        snapshot = rescore_snapshot(self.object, self.request.user)
        context['submission_count'] = snapshot['count']
        if snapshot['count']:
            context['rescore_token'] = signing.dumps(snapshot, salt=RESCORE_SALT)
        if self.request.user.has_perm('judge.rejudge_submission_lot') and 'filters' not in context:
            context['filters'] = ProblemRejudgeForm(self.request.GET or None)
        return context


class RejudgeSubmissionsView(PermissionRequiredMixin, ManageProblemSubmissionView):
    permission_required = 'judge.rejudge_submission_lot'

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        filters = ProblemRejudgeForm(request.GET)
        if not filters.is_valid():
            return self.render_to_response(self.get_context_data(filters=filters), status=400)
        data = filters.cleaned_data
        labels = dict(filters.fields['language'].choices)
        scope = [
            (_('Problem'), self.object.code),
            (filters.fields['start'].label, data['start']),
            (filters.fields['end'].label, data['end']),
            (_('Language'), ', '.join(labels[key] for key in data['language'])),
            (_('Result'), ', '.join(data['result'])),
        ]
        queryset = self.filtered_submissions(filters).values_list('pk', flat=True)
        return_url = reverse('problem_manage_submissions', args=[self.object.code])
        if request.GET:
            return_url += '?' + request.GET.urlencode()
        return review_rejudge(request, queryset, scope, {'managed_problem_id': self.object.pk}, return_url=return_url)

    def post(self, request, *args, **kwargs):
        return self.get(request, *args, **kwargs)


class PreviewRejudgeSubmissionsView(PermissionRequiredMixin, ManageProblemSubmissionActionMixin, BaseDetailView):
    permission_required = 'judge.rejudge_submission_lot'

    def perform_action(self):
        filters = ProblemRejudgeForm(self.request.POST)
        if not filters.is_valid():
            return HttpResponseBadRequest()
        queryset = self.filtered_submissions(filters)
        return HttpResponse(str(rejudgeable_submissions(queryset, self.request.user).count()))


class RescoreAllSubmissionsView(ManageProblemSubmissionActionMixin, BaseDetailView):
    def perform_action(self):
        return_url = reverse('problem_manage_submissions', args=[self.object.code])
        token = self.request.POST.get('rescore', '')
        try:
            snapshot = signing.loads(token, salt=RESCORE_SALT, max_age=REVIEW_TTL)
        except signing.BadSignature:
            snapshot = None
        if not snapshot or not snapshot['count'] or snapshot != rescore_snapshot(self.object, self.request.user):
            messages.error(self.request, _('Review the latest submission count before rescoring.'))
            return HttpResponseRedirect(return_url)
        if not cache.add('rescore-submitted:' + token.rsplit(':', 1)[-1], True, REVIEW_TTL):
            messages.error(self.request, _('This request was already submitted. Check the submission list.'))
            return HttpResponseRedirect(return_url)
        try:
            status = rescore_problem.apply_async(
                args=(self.object.pk,), kwargs={'managed_by': self.request.user.pk, 'last_id': snapshot['last']},
                retry=False,
            )
        except OperationalError:
            messages.error(self.request, _('Could not reach the queue. Check the submission list before trying again.'))
            return HttpResponseRedirect(return_url)
        return redirect_to_task_status(
            status, message=_('Rescoring all submissions for %s...') % (self.object.name,),
            redirect=reverse('problem_submissions_rescore_success', args=[self.object.code, status.id]),
        )


@login_required
def rejudge_success(request, problem, task_id):
    problem_obj = get_object_or_404(Problem, code=problem)
    if not problem_obj.is_subs_manageable_by(request.user):
        raise Http404()
    if not request.user.has_perm('judge.rejudge_submission_lot'):
        raise PermissionDenied()
    count = AsyncResult(task_id).result
    if not isinstance(count, int):
        raise Http404()
    messages.success(request, ngettext('Successfully scheduled %d submission for rejudging.',
                                       'Successfully scheduled %d submissions for rejudging.', count) % (count,))
    return HttpResponseRedirect(reverse('problem_manage_submissions', args=[problem]))


@login_required
def rescore_success(request, problem, task_id):
    problem_obj = get_object_or_404(Problem, code=problem)
    if not problem_obj.is_subs_manageable_by(request.user):
        raise Http404()
    count = AsyncResult(task_id).result
    if not isinstance(count, int):
        raise Http404()
    messages.success(request, ngettext('%d submission was successfully rescored.',
                                       '%d submissions were successfully rescored.', count) % (count,))
    return HttpResponseRedirect(reverse('problem_manage_submissions', args=[problem]))
