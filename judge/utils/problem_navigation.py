import re

from django.urls import reverse
from django.utils.translation import gettext as _

from judge.utils.diggpaginator import DiggPaginator


def problem_row_code(value):
    return value if re.fullmatch('[a-z0-9_]{1,32}', value) else None


class ProblemPaginator(DiggPaginator):
    """Use the same order for list pages, random draws and adjacent statements."""

    def __init__(self, queryset, per_page, *, saved, recent=None, focus=None, **kwargs):
        self.saved = saved
        self.focus = focus
        self.queryset = queryset
        self.recent = recent is not None
        if self.recent:
            # Rank only IDs. A CASE for every tried task makes SQL and sort cost grow quickly.
            rank = {pk: index for index, pk in enumerate(recent)}
            ids = queryset.order_by('pk').values_list('pk', flat=True)
            queryset = sorted(ids, key=lambda pk: rank.get(pk, len(rank)))
        super().__init__(queryset, per_page, **kwargs)

    def _page(self, number):
        page = super().page(number)
        if self.recent:
            problems = self.queryset.in_bulk(page.object_list)
            page.object_list = [problems[pk] for pk in page.object_list if pk in problems]
        return page

    def page(self, number):
        # A saved or filtered result can disappear while the statement is open.
        if self.saved or self.focus:
            number = min(number, self.num_pages)
        page = self._page(number)
        if self.focus and not any(problem.code == self.focus for problem in page):
            position = self.find(self.focus)
            if position:
                return self._page((position - 1) // self.per_page + 1)
            page.missing_problem = self.focus
        return page

    def find(self, code):
        """Recover a moved result only when the supplied position was stale."""
        pk = self.queryset.filter(code=code).order_by().values_list('pk', flat=True).first()
        if pk is None:
            return None
        ids = self.object_list if self.recent else self.queryset.values_list('pk', flat=True).iterator()
        return next((position for position, value in enumerate(ids, 1) if value == pk), None)

    def codes(self, start, stop):
        if not self.recent:
            return list(self.queryset.values_list('code', flat=True)[start:stop])
        ids = self.object_list[start:stop]
        codes = dict(self.queryset.filter(pk__in=ids).order_by().values_list('pk', 'code'))
        return [codes.get(pk) for pk in ids]

    def neighbours(self, code, position):
        # On the common path only read the current code and at most two neighbors.
        for attempt in range(2):
            start = max(position - 2, 0)
            codes = self.codes(start, position + 1) if position <= self.count else []
            index = position - 1 - start
            if index < len(codes) and codes[index] == code:
                previous = codes[index - 1] if index else None
                following = codes[index + 1] if index + 1 < len(codes) else None
                return position, previous, following
            if attempt or not (position := self.find(code)):
                break
        return None, None, None


class ProblemNavigation:
    """Internal destinations built from effective filters, never a supplied return URL."""

    def __init__(self, filters, per_page):
        self.filters = filters
        self.per_page = per_page
        self.suffix = '&' + filters.urlencode() if filters else ''

    @property
    def label(self):
        if self.filters.get('saved') == '1':
            return _('Saved')
        if set(self.filters) - {'order', 'show_types', 'full_text'}:
            return _('Search results')
        return _('Problem list')

    def page_query(self, page, *, saved=None):
        query = self.filters.copy()
        if saved is True:
            query['saved'] = '1'
        elif saved is False:
            query.pop('saved', None)
        # An explicit "show all" must survive pagination and sorting after another tab changes preferences.
        if not set(query) - {'order'}:
            query['saved'] = '0'
        if page > 1:
            query['page'] = page
        return query

    def statement_query(self, position):
        return '?list=%d%s' % (position, self.suffix)

    def statement_url(self, code, position):
        return reverse('problem_detail', args=[code]) + self.statement_query(position)

    def list_url(self, position, code):
        # The 404 view can receive an arbitrary path segment with no corresponding row.
        if not problem_row_code(code):
            return reverse('problem_list') + '?' + self.page_query(1).urlencode()
        page = (position - 1) // self.per_page + 1
        query = self.page_query(page)
        query['at'] = code
        return reverse('problem_list') + '?' + query.urlencode() + '#problem-row-' + code

    def for_problem(self, paginator, code, position):
        current, previous, following = paginator.neighbours(code, position)
        return {
            'back': self.list_url(current or position, code),
            'query': self.statement_query(current or position),
            'saved': self.filters.get('saved') == '1',
            'label': self.label,
            'position': current,
            'count': paginator.count,
            'previous': self.statement_url(previous, current - 1) if previous else None,
            'following': self.statement_url(following, current + 1) if following else None,
            'previous_code': previous,
            'following_code': following,
        }
