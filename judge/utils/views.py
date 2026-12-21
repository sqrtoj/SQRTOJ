import os
from copy import copy

from django.http import FileResponse, HttpResponse, StreamingHttpResponse
from django.shortcuts import render
from django.views.generic import FormView, UpdateView
from django.views.generic.detail import SingleObjectMixin

from judge.utils.diggpaginator import DiggPaginator

_FILE_STREAM_CHUNK_SIZE = 64 * 1024


class _StreamingFileResponse(StreamingHttpResponse):
    block_size = _FILE_STREAM_CHUNK_SIZE


def generic_message(request, title, message, status=None, *, recovery_link=None):
    return render(request, 'generic-message.html', {
        'message': message,
        'title': title,
        'code': status,
        'recovery_link': recovery_link,
    }, status=status)


def export_response(request, internal_url, file_path, filename):
    if internal_url and request.META.get('SERVER_SOFTWARE', '').startswith('nginx/'):
        response = HttpResponse(content_type='application/zip')
        response['X-Accel-Redirect'] = internal_url
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response
    return FileResponse(open(file_path, 'rb'), as_attachment=True, filename=filename, content_type='application/zip')


def add_file_response(request, response, url_path, file_path, file_object=None):
    if url_path is not None and request.META.get('SERVER_SOFTWARE', '').startswith('nginx/'):
        response['X-Accel-Redirect'] = url_path
    else:
        if file_object is None:
            file_handle = open(file_path, 'rb')
        else:
            file_handle = file_object.open(file_path, 'rb')

        try:
            if not response.has_header('Content-Length'):
                size = getattr(file_handle, 'size', None)
                if size is None and hasattr(file_handle, 'fileno'):
                    try:
                        size = os.fstat(file_handle.fileno()).st_size
                    except OSError:
                        size = None
                if size is not None:
                    response['Content-Length'] = str(size)

            if isinstance(response, HttpResponse):
                response._container = []
                response.__class__ = _StreamingFileResponse
            response.file_to_stream = file_handle
            response._resource_closers.append(file_handle.close)
            response.streaming_content = iter(lambda: file_handle.read(_FILE_STREAM_CHUNK_SIZE), b'')
        except Exception:
            file_handle.close()
            raise
    return response


def paginate_query_context(request, *, exclude=(), query=None):
    query = (request.GET if query is None else query).copy()
    for key in ('page', *exclude):
        query.pop(key, None)
    query = query.urlencode()
    if query:
        return {'page_prefix': '%s?%s&page=' % (request.path, query),
                'first_page_href': '%s?%s' % (request.path, query)}
    else:
        return {'page_prefix': '%s?page=' % request.path,
                'first_page_href': request.path}


class NoBatchDeleteMixin(object):
    def get_actions(self, request):
        actions = super(NoBatchDeleteMixin, self).get_actions(request)
        if 'delete_selected' in actions:
            del actions['delete_selected']
        return actions


class TitleMixin(object):
    title = '(untitled)'
    content_title = None

    def get_context_data(self, **kwargs):
        context = super(TitleMixin, self).get_context_data(**kwargs)
        context['title'] = self.get_title()
        content_title = self.get_content_title()
        if content_title is not None:
            context['content_title'] = content_title
        return context

    def get_content_title(self):
        return self.content_title

    def get_title(self):
        return self.title


class DiggPaginatorMixin(object):
    def get_paginator(self, queryset, per_page, orphans=0,
                      allow_empty_first_page=True, **kwargs):
        return DiggPaginator(queryset, per_page, body=6, padding=2,
                             orphans=orphans, allow_empty_first_page=allow_empty_first_page, **kwargs)


class QueryStringSortMixin(object):
    all_sorts = None
    default_sort = None
    default_desc = ()
    transient_params = ()

    def get_default_sort_order(self, request):
        return self.default_sort

    def get_sort_order(self, request):
        order = request.GET.get('order', '')
        field = order[1:] if order.startswith('-') else order
        return order if field in self.all_sorts else self.get_default_sort_order(request)

    def get(self, request, *args, **kwargs):
        self.order = self.get_sort_order(request)
        return super(QueryStringSortMixin, self).get(request, *args, **kwargs)

    def get_sort_context(self, *, query=None):
        query = (self.request.GET if query is None else query).copy()
        for key in ('order', *self.transient_params):
            query.pop(key, None)
        query = query.urlencode()
        sort_prefix = '%s?%s&order=' % (self.request.path, query) if query else '%s?order=' % self.request.path
        current = self.order.lstrip('-')

        links = {key: sort_prefix + ('-' if key in self.default_desc else '') + key for key in self.all_sorts}
        links[current] = sort_prefix + ('' if self.order.startswith('-') else '-') + current

        order = {key: '' for key in self.all_sorts}
        order[current] = 'descending' if self.order.startswith('-') else 'ascending'
        return {'sort_links': links, 'sort_order': order}

    def get_sort_paginate_context(self, *, query=None):
        return paginate_query_context(self.request, exclude=self.transient_params, query=query)


def short_circuit_middleware(view):
    view.short_circuit_middleware = True
    return view


class DraftUpdateView(UpdateView):
    """Keep links and headings on the saved object until a rename succeeds."""

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        # ModelForm validation writes to its instance even if a later field or inline is invalid.
        if 'data' in kwargs:
            kwargs['instance'] = copy(self.object)
        return kwargs


class SingleObjectFormView(SingleObjectMixin, FormView):
    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        return super().post(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        return super().get(request, *args, **kwargs)
