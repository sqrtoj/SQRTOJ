from urllib.parse import urlencode

from django.http import HttpResponseRedirect
from django.urls import reverse

from judge.utils.ranker import profile_page, rank_page
from judge.utils.views import DiggPaginatorMixin, QueryStringSortMixin


class ProfileRankingMixin(QueryStringSortMixin, DiggPaginatorMixin):
    context_object_name = 'users'
    paginate_by = 100

    def get_search_links(self):
        return reverse(self.search_route), reverse('user_search_select2_ajax')

    def show_my_rank(self):
        return self.request.user.is_authenticated and not self.request.profile.is_unlisted

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        users = list(context['users'])
        offset = self.paginate_by * (context['page_obj'].number - 1)
        context['users'] = rank_page(self.object_list, users, self.order, offset)
        context['rank_search'], context['rank_suggestions'] = self.get_search_links()
        context['rank_order'] = self.order if self.order != self.default_sort else ''
        if context['rank_search'] and self.show_my_rank():
            username = self.request.user.username
            if any(user.pk == self.request.profile.pk for user in users):
                context['my_rank_url'] = '#user-' + username
            else:
                query = {'handle': username}
                if context['rank_order']:
                    query['order'] = self.order
                context['my_rank_url'] = context['rank_search'] + '?' + urlencode(query)
        context.update(self.get_sort_context())
        context.update(self.get_sort_paginate_context())
        return context


def find_in_ranking(request, base_url, ranking, profiles):
    username = request.GET.get('handle', '').strip()
    order = request.GET.get('order', '')
    if order.removeprefix('-') not in ranking.all_sorts:
        order = ranking.default_sort
    query = {'order': order} if order != ranking.default_sort else {}
    user = None
    if username:
        user = (profiles.filter(user__username__iexact=username).select_related('user')
                .only('user__username', order.lstrip('-')).first())
    if user is None:
        query['missing'] = username
        return HttpResponseRedirect('%s?%s#search-handle' % (base_url, urlencode(query)))

    page = profile_page(profiles, user, order, ranking.paginate_by)
    if page > 1:
        query['page'] = page
    suffix = '?' + urlencode(query) if query else ''
    return HttpResponseRedirect('%s%s#user-%s' % (base_url, suffix, user.user.username))
