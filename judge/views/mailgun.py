import hashlib
import hmac
import logging
import time
from email.utils import parseaddr

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sites.shortcuts import get_current_site
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import View
from registration.models import RegistrationProfile

from judge.utils.unicode import utf8bytes

logger = logging.getLogger('judge.mail.activate')


class MailgunActivationView(View):
    def post(self, request, *args, **kwargs):
        access_key = getattr(settings, 'MAILGUN_ACCESS_KEY', None)
        if not access_key:
            return self.http_method_not_allowed(request, *args, **kwargs)

        params = request.POST
        timestamp = params.get('timestamp', '')
        token = params.get('token', '')
        signature = params.get('signature', '')

        logger.debug('Received request: %s', params)

        try:
            ts = int(timestamp)
        except (ValueError, TypeError):
            logger.info('Rejected request with invalid timestamp: %s', timestamp)
            raise PermissionDenied()

        if abs(time.time() - ts) > 300:
            logger.info('Rejected stale request: timestamp: %s', timestamp)
            raise PermissionDenied()

        expected_signature = hmac.new(
            key=utf8bytes(access_key),
            msg=utf8bytes('%s%s' % (timestamp, token)),
            digestmod=hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(signature, expected_signature):
            logger.info('Rejected request: signature: %s, timestamp: %s, token: %s', signature, timestamp, token)
            raise PermissionDenied()

        replay_cache_key = 'mailgun_token:%s' % hashlib.sha256(utf8bytes(token)).hexdigest()
        if not token or not cache.add(replay_cache_key, 1, timeout=600):
            logger.info('Rejected replayed request: token: %s', token)
            raise PermissionDenied()

        _, sender = parseaddr(params.get('from', ''))
        if not sender:
            logger.info('Rejected invalid sender: %s', params.get('from'))
            return HttpResponse(status=406)
        try:
            user = User.objects.get(email__iexact=sender)
        except (User.DoesNotExist, User.MultipleObjectsReturned):
            logger.info('Rejected unknown sender: %s: %s', sender, params.get('from'))
            return HttpResponse(status=406)
        try:
            registration = RegistrationProfile.objects.get(user=user)
        except RegistrationProfile.DoesNotExist:
            logger.info('Rejected sender without RegistrationProfile: %s: %s', sender, params.get('from'))
            return HttpResponse(status=406)
        if registration.activated:
            logger.info('Rejected activated sender: %s: %s', sender, params.get('from'))
            return HttpResponse(status=406)

        key = registration.activation_key
        if key in params.get('body-plain', '') or key in params.get('body-html', ''):
            if RegistrationProfile.objects.activate_user(key, get_current_site(request)):
                logger.info('Activated sender: %s: %s', sender, params.get('from'))
                return HttpResponse('Activated', status=200)
            logger.info('Failed to activate sender: %s: %s', sender, params.get('from'))
        else:
            logger.info('Activation key not found: %s: %s', sender, params.get('from'))
        return HttpResponse(status=406)

    @method_decorator(csrf_exempt)
    def dispatch(self, request, *args, **kwargs):
        return super(MailgunActivationView, self).dispatch(request, *args, **kwargs)
