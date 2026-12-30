from urllib.parse import quote, urlencode

from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext as _

from judge.utils.ranker import profile_page, rank_page
from judge.utils.views import DiggPaginatorMixin, QueryStringSortMixin


class ProfileRankingMixin(QueryStringSortMixin, DiggPaginatorMixin):
    context_object_name = 'users'
    paginate_by = 100
    transient_params = ('missing', 'return_page', 'handle', 'search')

    def get_search_links(self):
        return reverse(self.search_route), reverse('user_search_select2_ajax')

    def show_my_rank(self):
        return self.request.user.is_authenticated and not self.request.profile.is_unlisted

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        users = list(context['users'])
        offset = self.paginate_by * (context['page_obj'].number - 1)
        context['users'] = ranked = list(rank_page(self.object_list, users, self.order, offset))
        context['rank_search'], context['rank_suggestions'] = self.get_search_links()
        context['rank_order'] = self.order if self.order != self.default_sort else ''
        if context['rank_search'] and self.show_my_rank():
            username = self.request.user.username
            my_rank = next((rank for rank, user in ranked if user.pk == self.request.profile.pk), None)
            if my_rank is not None:
                context['my_rank'] = my_rank
                context['my_rank_url'] = '#user-' + quote(username, safe='')
            else:
                query = {'handle': username}
                if context['rank_order']:
                    query['order'] = self.order
                context['my_rank_url'] = context['rank_search'] + '?' + urlencode(query)
        context.update(self.get_sort_context())
        context.update(self.get_sort_paginate_context())
        return context


def _return_page(value, profiles, page_size):
    if not value or len(value) > 10 or not value.isascii() or not value.isdigit():
        return 1
    page = int(value)
    if page > 1 and (page - 1) * page_size < profiles.count():
        return page
    return 1


def find_in_ranking(request, base_url, ranking, profiles, *, roster=False):
    username = request.GET.get('handle', '').strip()
    order = ranking.get_sort_order(request)
    query = {'order': order} if order != ranking.default_sort else {}
    user = None
    if username:
        user = (profiles.filter(user__username__iexact=username).select_related('user')
                .only('user__username', order.lstrip('-')).first())
    if user is not None:
        page = profile_page(profiles, user, order, ranking.paginate_by)
    else:
        page = _return_page(request.GET.get('return_page'), profiles, ranking.paginate_by)
    if page > 1:
        query['page'] = page
    if user is None:
        # Forms and scoped rosters offer an inline retry. Direct public links
        # report the same 404 for unknown and unlisted profiles.
        query['missing'] = username
        retry = '%s?%s#search-handle' % (base_url, urlencode(query))
        if roster or 'return_page' in request.GET:
            return HttpResponseRedirect(retry)
        return render(request, 'user/ranking-missing.html', {
            'title': _('Find user'), 'code': 404, 'retry': retry,
        }, status=404)

    suffix = '?' + urlencode(query) if query else ''
    return HttpResponseRedirect('%s%s#user-%s' % (base_url, suffix, quote(user.user.username, safe='')))
