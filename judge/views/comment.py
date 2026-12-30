from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F
from django.forms.models import ModelForm
from django.http import Http404, HttpResponse, HttpResponseBadRequest, HttpResponseForbidden, HttpResponseNotFound, \
    HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse_lazy
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST
from django.views.generic import DetailView, UpdateView
from reversion import revisions
from reversion.models import Version

from judge.models import Comment, CommentVote, Profile
from judge.utils.views import TitleMixin
from judge.widgets import MartorWidget

__all__ = ['upvote_comment', 'downvote_comment', 'CommentEditAjax', 'CommentContent',
           'CommentEdit']


@login_required
def vote_comment(request, delta):
    if abs(delta) != 1:
        return HttpResponseBadRequest(_('Messing around, are we?'), content_type='text/plain')

    if request.method != 'POST':
        return HttpResponseForbidden()

    if 'id' not in request.POST or len(request.POST['id']) > 10:
        return HttpResponseBadRequest()

    if request.profile.is_new_user:
        return HttpResponseBadRequest(_('You must solve at least %d problems before you can vote.')
                                      % settings.VNOJ_INTERACT_MIN_PROBLEM_COUNT,
                                      content_type='text/plain')

    if request.profile.mute:
        suffix_msg = '' if request.profile.ban_reason is None else _(' Reason: ') + request.profile.ban_reason
        return HttpResponseBadRequest(_('Your account cannot vote.') + suffix_msg, content_type='text/plain')

    try:
        comment_id = int(request.POST['id'])
    except (KeyError, ValueError):
        return HttpResponseBadRequest()

    try:
        with transaction.atomic():
            comment = Comment.objects.select_for_update().get(id=comment_id, hidden=False)

            if not comment.is_accessible_by(request.user):
                return HttpResponseNotFound(_('Comment not found.'), content_type='text/plain')

            if comment.author == request.profile:
                return HttpResponseBadRequest(_('You cannot vote on your own comments.'), content_type='text/plain')

            vote, created = CommentVote.objects.get_or_create(
                comment=comment,
                voter=request.profile,
                defaults={'score': delta},
            )
            if not created or vote is None:
                return HttpResponseBadRequest(_('You cannot vote twice.'), content_type='text/plain')

            comment.vote(delta)
    except Comment.DoesNotExist:
        return HttpResponseNotFound(_('Comment not found.'), content_type='text/plain')

    # Preserve the existing response body for older clients.
    return HttpResponse('success', content_type='text/plain', headers={'X-Comment-Score': str(comment.score)})


def upvote_comment(request):
    return vote_comment(request, 1)


def downvote_comment(request):
    return vote_comment(request, -1)


class CommentMixin(object):
    model = Comment
    pk_url_kwarg = 'id'
    context_object_name = 'comment'

    def get_object(self, queryset=None):
        comment = super().get_object(queryset)
        if not comment.is_accessible_by(self.request.user):
            raise Http404()
        return comment


class CommentRevisionAjax(CommentMixin, DetailView):
    template_name = 'comments/revision-ajax.html'

    def get_context_data(self, **kwargs):
        context = super(CommentRevisionAjax, self).get_context_data(**kwargs)
        versions = Version.objects.get_for_object(self.object).order_by('revision_id')
        count = versions.count()
        if count == 0:
            raise Http404()
        try:
            wanted = min(max(int(self.request.GET.get('revision', 0)), 0), count - 1)
        except ValueError:
            raise Http404()
        context['revision'] = versions[wanted]
        return context

    def get_object(self, queryset=None):
        comment = super(CommentRevisionAjax, self).get_object(queryset)
        if comment.hidden and not self.request.user.has_perm('judge.change_comment'):
            raise Http404()
        return comment


class CommentEditForm(ModelForm):
    class Meta:
        model = Comment
        fields = ['body']
        widgets = {
            'body': MartorWidget(
                attrs={
                    'id': 'id_edit',
                    'data-markdownfy-url': reverse_lazy('comment_preview'),
                },
            ),
        }


class CommentEditAjax(LoginRequiredMixin, CommentMixin, UpdateView):
    template_name = 'comments/edit-ajax.html'
    form_class = CommentEditForm

    def form_valid(self, form):
        with revisions.create_revision(atomic=True):
            revisions.set_comment(_('Edited from site'))
            revisions.set_user(self.request.user)

            self.object = comment = form.save(commit=False)
            comment.revisions = F('revisions') + 1
            comment.save()
            comment.refresh_from_db(fields=['revisions'])
            return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        return self.object.get_absolute_url()

    def get_object(self, queryset=None):
        comment = super(CommentEditAjax, self).get_object(queryset)
        if self.request.user.has_perm('judge.change_comment'):
            return comment
        profile = self.request.profile
        if profile != comment.author or profile.mute or comment.hidden:
            raise Http404()
        return comment


class CommentEdit(TitleMixin, CommentEditAjax):
    template_name = 'comments/edit.html'

    def get_title(self):
        return _('Editing comment')


class CommentContent(CommentMixin, DetailView):
    template_name = 'comments/content.html'

    def get_object(self, queryset=None):
        comment = super().get_object(queryset)
        if comment.hidden and not self.request.user.has_perm('judge.change_comment'):
            raise Http404()
        return comment


class CommentVotesAjax(PermissionRequiredMixin, CommentMixin, DetailView):
    template_name = 'comments/votes.html'
    permission_required = 'judge.change_comment'

    def get_context_data(self, **kwargs):
        context = super(CommentVotesAjax, self).get_context_data(**kwargs)
        context['votes'] = (self.object.votes.select_related('voter__user', 'voter__display_badge')
                            .only('id', 'voter__display_rank', 'voter__rating',
                                  'voter__username_display_override',
                                  'voter__user__username',
                                  'voter__display_badge__mini',
                                  'voter__display_badge__name',
                                  'score'))
        return context


@require_POST
def comment_hide(request):
    if not request.user.has_perm('judge.change_comment'):
        raise PermissionDenied()
    try:
        comment_id = int(request.POST['id'])
    except (KeyError, ValueError):
        return HttpResponseBadRequest()

    comment = get_object_or_404(Comment, id=comment_id)
    subtree = comment.get_descendants(include_self=True)
    author_ids = list(subtree.values_list('author_id', flat=True).distinct())

    with transaction.atomic():
        subtree.update(hidden=True)

    for profile in Profile.objects.filter(id__in=author_ids).only('id', 'contribution_points'):
        profile.calculate_contribution_points()
    return HttpResponse('ok')
