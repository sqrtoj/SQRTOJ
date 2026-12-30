import re
from operator import itemgetter

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import password_validation
from django.contrib.auth.models import User
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from requests import HTTPError
from reversion import revisions
from social_core.backends.github import GithubOAuth2
from social_core.exceptions import InvalidEmail, SocialAuthBaseException
from social_core.pipeline.partial import partial
from social_django.middleware import SocialAuthExceptionMiddleware as OldSocialAuthExceptionMiddleware

from judge.forms import ProfileForm
from judge.models import Language, Profile


class GitHubSecureEmailOAuth2(GithubOAuth2):
    name = 'github-secure'

    def user_data(self, access_token, *args, **kwargs):
        data = self._user_data(access_token)
        try:
            emails = self._user_data(access_token, '/emails')
        except (HTTPError, ValueError, TypeError):
            emails = []

        emails = [(e.get('email'), e.get('primary'), 0) for e in emails if isinstance(e, dict) and e.get('verified')]
        emails.sort(key=itemgetter(1), reverse=True)
        emails = list(map(itemgetter(0), emails))

        if emails:
            data['email'] = emails[0]
        else:
            data['email'] = None

        return data


def slugify_username(username, renotword=re.compile(r'[^\w]')):
    return renotword.sub('', username.replace('-', '_'))


def verify_email(backend, details, *args, **kwargs):
    if not details['email']:
        raise InvalidEmail(backend)


class SocialPostAuthForm(forms.Form):
    username = forms.RegexField(
        regex=re.compile(r'^\w+$', re.ASCII), max_length=30, label=_('Username'),
        error_messages={'invalid': _('A username must contain letters, numbers, or underscores.')},
    )
    password = forms.CharField(label=_('Password'), strip=False, widget=forms.PasswordInput(),
                               validators=[password_validation.validate_password])
    password_confirm = forms.CharField(label=_('Confirm password'), widget=forms.PasswordInput(), strip=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['password'].help_text = password_validation.password_validators_help_text_html()

    def clean_username(self):
        if User.objects.filter(username=self.cleaned_data['username']).exists():
            raise forms.ValidationError(_('This username is already taken.'))
        return self.cleaned_data['username']

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        password_confirm = cleaned_data.get('password_confirm')
        if password and password_confirm and password != password_confirm:
            self.add_error('password_confirm', _('The passwords do not match.'))


class SocialProfileForm(ProfileForm):
    # Only ask for choices that this step actually saves on the new profile.
    test_site = None
    newsletter = None

    class Meta(ProfileForm.Meta):
        fields = [field for field in ProfileForm.Meta.fields if field not in ('about', 'display_badge')]
        widgets = {'organizations': forms.CheckboxSelectMultiple}


@partial
def get_username_password(backend, user, username=None, *args, **kwargs):
    if not user:
        request = backend.strategy.request
        if request.POST:
            form = SocialPostAuthForm(request.POST)
            if form.is_valid():
                return {'username': form.cleaned_data['username'],
                        'password': form.cleaned_data['password']}
        else:
            form = SocialPostAuthForm(initial={'username': username})
        return render(request, 'registration/username_select.html', {
            'title': _('Set up your account'), 'form': form,
        })


def add_password(user, password=None, *args, **kwargs):
    if password:
        user.set_password(password)
        user.save()


@partial
def make_profile(backend, user, response, is_new=False, *args, **kwargs):
    if is_new:
        request = backend.strategy.request
        if not hasattr(user, 'profile'):
            profile = Profile(user=user)
            profile.language = Language.get_default_language()
            profile.save()
            form = SocialProfileForm(instance=profile, user=user)
        elif request.method == 'POST' and 'timezone' in request.POST:
            form = SocialProfileForm(request.POST, instance=user.profile, user=user)
            if form.is_valid():
                with revisions.create_revision(atomic=True):
                    form.save()
                    revisions.set_user(user)
                    revisions.set_comment('Updated on registration')
                    return
        else:
            form = SocialProfileForm(instance=user.profile, user=user)
        return render(request, 'registration/profile_creation.html', {
            'title': _('Create your profile'), 'form': form, 'TIMEZONE_MAP': settings.TIMEZONE_MAP,
        })


class SocialAuthExceptionMiddleware(OldSocialAuthExceptionMiddleware):
    def process_exception(self, request, exception):
        if isinstance(exception, SocialAuthBaseException):
            messages.error(request, self.get_message(request, exception))
            return HttpResponseRedirect(reverse('social_auth_error'))
