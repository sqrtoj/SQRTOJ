from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.generic import View

from judge.models import Contest


class Resolver(View):
    def get(self, request, *args, **kwargs):
        contest = get_object_or_404(Contest, key=kwargs.get('contest'))
        if not contest.is_accessible_by(request.user):
            raise Http404()
        return HttpResponseRedirect(reverse('contest_resolver', args=[contest.key]))
