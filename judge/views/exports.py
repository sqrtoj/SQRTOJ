import json
import os

from django.core.cache import cache
from django.http import HttpResponseRedirect
from django.utils import timezone
from django.utils.translation import gettext as _
from kombu.exceptions import OperationalError

from judge.utils.celery import task_status_by_id, task_status_url_by_id


class PrepareDataMixin:
    template_name = 'prepare-data.html'

    @property
    def data_cache_key(self):
        return 'celery_status_id:%s_data_download_%s' % (self.export_kind, self.export_owner.pk)

    @property
    def can_download_data(self):
        return os.path.isfile(self.data_path)

    @property
    def time_remaining(self):
        last = self.export_owner.data_last_downloaded
        if self.can_download_data and last:
            remaining = last + self.rate_limit - timezone.now()
            if remaining.total_seconds() > 0:
                return remaining
        return None

    def build_task_url(self, task_id):
        return task_status_url_by_id(task_id, message=self.progress_message(), redirect=self.request.path)

    @property
    def in_progress_url(self):
        task_id = cache.get(self.data_cache_key)
        if task_id and task_status_by_id(task_id).status in ('PENDING', 'PROGRESS', 'STARTED', 'RETRY'):
            return self.build_task_url(task_id)
        return None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            can_download_data=self.can_download_data, time_until_can_prepare=self.time_remaining,
            in_progress_url=self.in_progress_url, ratelimit=self.rate_limit,
        )
        return context

    def post(self, request, *args, **kwargs):
        # A stale form can be open in another tab. Return to the current state without scheduling again.
        if self.time_remaining or self.in_progress_url:
            return HttpResponseRedirect(request.path)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        lock = self.data_cache_key + ':starting'
        if not cache.add(lock, True, timeout=60):
            return HttpResponseRedirect(self.request.path)
        try:
            owner = self.export_owner
            # A fast export from a second tab may have finished between POST and validation.
            owner.refresh_from_db(fields=['data_last_downloaded'])
            if self.time_remaining or self.in_progress_url:
                return HttpResponseRedirect(self.request.path)
            try:
                status = self.export_task.apply_async(args=(owner.pk, json.dumps(form.cleaned_data)), retry=False)
            except OperationalError:
                form.add_error(None, _('Could not start the download. Check the progress before trying again.'))
                return self.render_to_response(self.get_context_data(form=form), status=503)
            cache.set(self.data_cache_key, status.id, timeout=max(60, int(self.rate_limit.total_seconds())))
            owner.data_last_downloaded = timezone.now()
            owner.save(update_fields=['data_last_downloaded'])
            return HttpResponseRedirect(self.build_task_url(status.id))
        finally:
            cache.delete(lock)
