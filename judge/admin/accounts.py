"""Local captions for fields provided without translation by account extensions."""

from django.forms import ModelForm
from django.utils.translation import gettext_lazy as _


class RegistrationProfileForm(ModelForm):
    class Meta:
        labels = {'activated': _('Activated')}


class SocialAccountForm(ModelForm):
    class Meta:
        labels = {
            'user': _('User'),
            'provider': _('Provider'),
            'uid': _('User ID'),
            'extra_data': _('Extra data'),
            'created': _('Created'),
            'modified': _('Modified'),
        }


class AssociationForm(ModelForm):
    class Meta:
        labels = {
            'server_url': _('Server URL'),
            'handle': _('Association handle'),
            'secret': _('Secret'),
            'issued': _('Issued'),
            'lifetime': _('Lifetime'),
            'assoc_type': _('Association type'),
        }


class NonceForm(ModelForm):
    class Meta:
        labels = {'server_url': _('Server URL'), 'timestamp': _('Timestamp'), 'salt': _('Salt')}


class ImpersonationLogForm(ModelForm):
    class Meta:
        labels = {
            'impersonator': _('Impersonator'),
            'impersonating': _('Impersonated user'),
            'session_key': _('Session key'),
            'session_started_at': _('Session started at'),
            'session_ended_at': _('Session ended at'),
        }
        help_texts = {field: '' for field in labels}
