from random import randrange

import requests
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.db.models import Prefetch, Q
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.http import urlencode
from django.utils.translation import gettext as _, gettext_lazy
from django.views.generic import FormView, ListView, View
from reversion import revisions

from judge.comments import CommentedDetailView
from judge.forms import TagProblemAssignForm, TagProblemCreateForm
from judge.models import Tag, TagData, TagGroup, TagProblem
from judge.tasks import on_new_tag, on_new_tag_problem
from judge.utils.diggpaginator import DiggPaginator
from judge.utils.judge_api import APIError, OJAPI
from judge.utils.views import SingleObjectFormView, TitleMixin, generic_message, paginate_query_context


def tag_groups():
    return TagGroup.objects.filter(tags__isnull=False).distinct().order_by('name', 'code').prefetch_related(
        Prefetch('tags', queryset=Tag.objects.order_by('name', 'code')),
    )


class TagAllowingMixin(object):
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated or (not request.profile.can_tag_problems):
            return generic_message(request, _('Cannot tag'),
                                   _('You are not allowed to tag problem.'), status=403)
        return super(TagAllowingMixin, self).dispatch(request, *args, **kwargs)


class TagProblemMixin(object):
    model = TagProblem
    slug_url_kwarg = 'tagproblem'
    slug_field = 'code'

    def no_such_problem(self):
        code = self.kwargs.get(self.slug_url_kwarg, None)
        return generic_message(self.request, _('No such problem'),
                               _('Could not find a problem with the code "%s".') % code, status=404)

    def get(self, request, *args, **kwargs):
        try:
            return super(TagProblemMixin, self).get(request, *args, **kwargs)
        except Http404:
            return self.no_such_problem()


class TagProblemList(TitleMixin, ListView):
    model = TagProblem
    title = gettext_lazy('Problems by tag')
    context_object_name = 'tagproblems'
    template_name = 'tag/list.html'
    paginate_by = 50
    paginator_class = DiggPaginator

    def get_queryset(self):
        self.tag_id = self.request.GET.get('tag_id', '')
        self.search_query = ' '.join(self.request.GET.getlist('search')).strip()
        self.selected_judges = list(dict.fromkeys(filter(None, self.request.GET.getlist('judge'))))
        queryset = TagProblem.objects.order_by('code').prefetch_related('tag')
        if self.tag_id:
            queryset = queryset.filter(tag__code=self.tag_id)
        if self.search_query:
            queryset = queryset.filter(Q(code__icontains=self.search_query) | Q(name__icontains=self.search_query))
        if self.selected_judges:
            queryset = queryset.filter(judge__in=self.selected_judges)
        return queryset

    def get_tag_context(self):
        # Clear tag_id and page but keep everything else
        query = self.request.GET.copy()
        query.pop('tag_id', None)
        query.pop('page', None)
        query = query.urlencode()
        return {'tag_prefix': query}

    def get_context_data(self, **kwargs):
        context = super(TagProblemList, self).get_context_data(**kwargs)
        context['selected_tag'] = self.tag_id
        context['search_query'] = self.search_query
        context['groups'] = groups = tag_groups()
        context['missing_tag'] = bool(self.tag_id) and not any(
            tag.code == self.tag_id for group in groups for tag in group.tags.all()
        )
        judges = dict(settings.OJ_LIST)
        for code in self.selected_judges:
            judges.setdefault(code, code)
        context['judges'] = judges
        context['selected_judges'] = self.selected_judges

        context.update(self.get_tag_context())
        context.update(paginate_query_context(self.request))

        return context


class TagRandomProblem(TagProblemList):
    def get(self, request, *args, **kwargs):
        queryset = self.get_queryset()
        count = queryset.count()
        if not count:
            return HttpResponseRedirect('%s%s%s' % (reverse('tagproblem_list'), request.META['QUERY_STRING'] and '?',
                                                    request.META['QUERY_STRING']))
        return HttpResponseRedirect(queryset[randrange(count)].get_absolute_url())


class TagFindProblem(View):
    def get(self, request, *args, **kwargs):
        if not request.GET.get('problem_url'):
            return HttpResponseRedirect(reverse('tagproblem_list'))

        form = TagProblemCreateForm(request.GET)
        if form.is_valid():
            problem = TagProblem.objects.filter(code=form.problem_code).first()
            if problem:
                return HttpResponseRedirect(problem.get_absolute_url())
            if not request.user.is_authenticated or request.profile.can_tag_problems:
                query = urlencode({'problem_url': form.cleaned_data['problem_url']})
                return HttpResponseRedirect('%s?%s' % (reverse('tagproblem_create'), query))
            form.add_error('problem_url', _('Problem not found. Check the link and try again.'))

        return render(request, 'tag/find.html', {'form': form, 'title': _('Problem search')})


class TagProblemCreate(LoginRequiredMixin, TagAllowingMixin, TitleMixin, FormView):
    title = gettext_lazy('Add a problem by URL')
    template_name = 'tag/create.html'
    form_class = TagProblemCreateForm

    def get_form_kwargs(self):
        kwargs = super(TagProblemCreate, self).get_form_kwargs()
        kwargs['problem_url'] = self.request.GET.get('problem_url')
        return kwargs

    def form_valid(self, form):
        url = form.cleaned_data['problem_url']
        code = form.problem_code
        existing = TagProblem.objects.filter(code=code).first()
        if existing:
            return HttpResponseRedirect(existing.get_absolute_url())

        lookup = getattr(OJAPI, form.judge + 'ProblemAPI', None)
        try:
            result = lookup(code) if lookup else None
        except (APIError, requests.RequestException, ValueError, KeyError):
            form.add_error('problem_url', _('Could not reach the judge. Try again later.'))
            return self.form_invalid(form)
        title = result.get('title') if isinstance(result, dict) else None
        if not isinstance(title, str) or not title.strip():
            form.add_error('problem_url', _('Problem not found. Check the link and try again.'))
            return self.form_invalid(form)
        if len(title) > TagProblem._meta.get_field('name').max_length:
            form.add_error('problem_url', _('The problem title is too long to import.'))
            return self.form_invalid(form)

        with revisions.create_revision(atomic=True):
            problem, created = TagProblem.objects.get_or_create(
                code=code, defaults={'name': title, 'link': url, 'judge': form.judge},
            )
            if created:
                revisions.set_comment(_('Created on site'))
                revisions.set_user(self.request.user)
                transaction.on_commit(lambda: on_new_tag_problem.delay(code))
        return HttpResponseRedirect(problem.get_absolute_url())


class TagProblemAssign(LoginRequiredMixin, TagAllowingMixin, TagProblemMixin, TitleMixin, SingleObjectFormView):
    template_name = 'tag/assign.html'
    form_class = TagProblemAssignForm

    def get_title(self):
        return _('Add tags to %s') % self.object.name

    def get_context_data(self, **kwargs):
        context = super(TagProblemAssign, self).get_context_data(**kwargs)
        groups = tag_groups()
        assigned = set(self.object.tag.values_list('code', flat=True))
        context['groups'] = groups
        context['assigned'] = assigned
        context['can_assign'] = any(tag.code not in assigned for group in groups for tag in group.tags.all())
        return context

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        # Lock the problem and validate selected tags in the same transaction as assignment.
        self.object = self.get_object(self.get_queryset().select_for_update())
        form = self.get_form()
        field = form.fields['tags']
        field.queryset = field.queryset.select_for_update()
        return self.form_valid(form) if form.is_valid() else self.form_invalid(form)

    def form_valid(self, form):
        added = []
        for tag in form.cleaned_data['tags']:
            with revisions.create_revision(atomic=False):
                assignment, created = TagData.objects.get_or_create(
                    problem=self.object, tag=tag, defaults={'assigner': self.request.profile},
                )
                if created:
                    revisions.set_comment(_('Assigned new tag %s from site') % tag.name)
                    revisions.set_user(self.request.user)
                    added.append(assignment.tag.code)
        if added:
            transaction.on_commit(lambda: on_new_tag.delay(self.object.code, added))
        return HttpResponseRedirect(self.object.get_absolute_url())


class TagProblemDetail(TagProblemMixin, TitleMixin, CommentedDetailView):
    context_object_name = 'problem'
    template_name = 'tag/problem.html'

    def get_title(self):
        return self.object.name

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['judges'] = dict(settings.OJ_LIST)
        context['can_assign'] = self.request.user.is_authenticated and self.request.profile.can_tag_problems and \
            Tag.objects.exclude(tags=self.object).exists()
        return context

    def get_comment_page(self):
        return 't:%s' % self.object.code

    def get_queryset(self):
        queryset = TagData.objects.select_related('tag', 'assigner__user', 'assigner__display_badge') \
            .only('id', 'problem', 'tag', 'assigner__user__username',
                  'assigner__display_rank', 'assigner__rating',
                  'assigner__username_display_override',
                  'assigner__display_badge__mini', 'assigner__display_badge__name')

        return super(TagProblemDetail, self).get_queryset() \
            .prefetch_related(Prefetch('tagdata_set', queryset=queryset))
