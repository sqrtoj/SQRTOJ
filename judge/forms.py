import io
import json
import os
import zipfile
from datetime import timedelta
from operator import attrgetter

import pyotp
import webauthn
from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, RegexValidator
from django.db import transaction
from django.db.models import Q
from django.forms import BooleanField, CharField, ChoiceField, Form, ModelForm, MultipleChoiceField, \
    formset_factory, inlineformset_factory
from django.forms.widgets import DateTimeInput
from django.template.defaultfilters import filesizeformat
from django.urls import reverse, reverse_lazy
from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _, ngettext_lazy

from django_ace import AceWidget
from judge.models import BlogPost, Contest, ContestAnnouncement, ContestProblem, Language, LanguageLimit, \
    Organization, Problem, Profile, Solution, Submission, Tag, TagProblem, WebAuthnCredential
from judge.utils.judge_api import APIError, OJAPI
from judge.utils.subscription import newsletter_id
from judge.utils.upload_security import validate_pdf_upload, validate_zip_upload
from judge.widgets import HeavySelect2MultipleWidget, HeavySelect2Widget, MartorWidget, OrganizationPicker, \
    Select2MultipleWidget, Select2Widget

TOTP_CODE_LENGTH = 6


def _parse_scratch_codes(scratch_codes):
    if not scratch_codes:
        return []
    try:
        codes = json.loads(scratch_codes)
    except (ValueError, TypeError):
        return []
    return codes if isinstance(codes, list) else []


two_factor_validators_by_length = {
    TOTP_CODE_LENGTH: {
        'regex_validator': RegexValidator(
            f'^[0-9]{{{TOTP_CODE_LENGTH}}}$',
            format_lazy(ngettext_lazy('Two-factor authentication tokens must be {count} decimal digit.',
                                      'Two-factor authentication tokens must be {count} decimal digits.',
                                      TOTP_CODE_LENGTH), count=TOTP_CODE_LENGTH),
        ),
        'verify': lambda code, profile: not profile.check_totp_code(code),
        'err': _('Invalid two-factor authentication token.'),
    },
    16: {
        'regex_validator': RegexValidator('^[A-Z0-9]{16}$', _('Scratch codes must be 16 Base32 characters.')),
        'verify': lambda code, profile: code not in _parse_scratch_codes(profile.scratch_codes),
        'err': _('Invalid scratch code.'),
    },
}


ORGANIZATION_CHOICE_ERRORS = {
    'invalid_choice': _('One of the organizations is unavailable. Check your selection and try again.'),
}


class ProfileForm(ModelForm):
    if newsletter_id is not None:
        newsletter = forms.BooleanField(label=_('Subscribe to contest updates'), initial=False, required=False)
    test_site = forms.BooleanField(label=_('Enable experimental features'), initial=False, required=False)

    class Meta:
        model = Profile
        fields = ['about', 'display_badge', 'organizations', 'timezone', 'language', 'ace_theme',
                  'site_theme', 'site_palette', 'quick_submit_enabled']
        widgets = {
            'about': MartorWidget(attrs={'data-markdownfy-url': reverse_lazy('profile_preview')}),
            'organizations': OrganizationPicker(attrs={'aria-label': _('Affiliated organizations')}),
        }
        error_messages = {'organizations': ORGANIZATION_CHOICE_ERRORS}

        # Make sure that users cannot change their `about` in contest mode
        # because the user can put the solution in that profile
        if settings.VNOJ_OFFICIAL_CONTEST_MODE:
            fields.remove('about')

        has_math_config = bool(settings.MATHOID_URL)
        if has_math_config:
            fields.append('math_engine')

    def clean_about(self):
        if 'about' in self.changed_data and self.instance.is_new_user:
            raise ValidationError(_('You must solve at least %d problems before you can update your profile.')
                                  % settings.VNOJ_INTERACT_MIN_PROBLEM_COUNT)
        return self.cleaned_data['about']

    def clean_organizations(self):
        organizations = self.cleaned_data['organizations']
        max_orgs = settings.DMOJ_USER_MAX_ORGANIZATION_COUNT

        if sum(org.is_open for org in organizations) > max_orgs:
            raise ValidationError(ngettext_lazy('You may not be part of more than {count} public organization.',
                                                'You may not be part of more than {count} public organizations.',
                                                max_orgs).format(count=max_orgs))

        if self.instance.pk:
            selected_org_ids = {org.id for org in organizations}
            left_admin_orgs = list(
                self.instance.admin_of.filter(
                    id__in=self.instance.organizations.values_list('id', flat=True),
                ).exclude(id__in=selected_org_ids),
            )
            if left_admin_orgs:
                raise ValidationError(
                    _('You cannot leave organizations that you administer: %s.')
                    % ', '.join(org.name for org in left_admin_orgs),
                )

        return organizations

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super(ProfileForm, self).__init__(*args, **kwargs)

        if 'display_badge' in self.fields:
            self.fields['display_badge'].required = False
            self.fields['display_badge'].queryset = self.instance.badges.all()
            if not self.fields['display_badge'].queryset.exists():
                self.fields.pop('display_badge')

        if 'organizations' in self.fields:
            if user is None and self.instance and getattr(self.instance, 'user', None):
                user = self.instance.user

            if not (user and user.has_perm('judge.edit_all_organization')):
                org_filter = Q(is_open=True, is_unlisted=False)
                if user and user.is_authenticated and hasattr(user, 'profile') and user.profile.pk:
                    org_filter |= Q(id__in=user.profile.organizations.all())
                self.fields['organizations'].queryset = Organization.objects.filter(org_filter)
            if not self.fields['organizations'].queryset.exists():
                self.fields.pop('organizations')


class UserForm(ModelForm):
    class Meta:
        model = User
        fields = ['first_name']

        # In contest mode, we don't want user to change their name.
        if settings.VNOJ_OFFICIAL_CONTEST_MODE:
            fields.remove('first_name')

    def clean_first_name(self):
        first_name = self.cleaned_data['first_name']
        if len(first_name) > 30:
            raise ValidationError(_('Your full name is too long!'), code='NAME_LIMIT_EXCEEDED')
        return first_name


def local_datetime_input():
    return DateTimeInput(format='%Y-%m-%dT%H:%M:%S', attrs={'type': 'datetime-local', 'step': 1})


class ProposeProblemSolutionForm(ModelForm):
    class Meta:
        model = Solution
        fields = ('is_public', 'publish_on', 'authors', 'content')
        widgets = {
            'authors': HeavySelect2MultipleWidget(data_view='profile_select2', attrs={'style': 'width: 100%'}),
            'content': MartorWidget(attrs={'data-markdownfy-url': reverse_lazy('solution_preview')}),
            'publish_on': local_datetime_input(),
        }


class LanguageLimitForm(ModelForm):
    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super(LanguageLimitForm, self).__init__(*args, **kwargs)

    def clean_time_limit(self):
        has_high_perm = self.user and self.user.has_perm('judge.high_problem_timelimit')
        timelimit = self.cleaned_data['time_limit']
        if timelimit and timelimit > settings.VNOJ_PROBLEM_TIMELIMIT_LIMIT and not has_high_perm:
            raise forms.ValidationError(_('You cannot set time limit higher than %d seconds')
                                        % settings.VNOJ_PROBLEM_TIMELIMIT_LIMIT,
                                        'problem_timelimit_too_long')
        return self.cleaned_data['time_limit']

    class Meta:
        model = LanguageLimit
        fields = ('language', 'time_limit', 'memory_limit')


class UserListForm(ModelForm):
    additional_usernames = CharField(
        required=False, label=_('Usernames'), widget=forms.Textarea(attrs={'rows': 2}),
        help_text=_('Separate usernames with commas, spaces or line breaks.'),
    )
    user_list_field = None

    def __init__(self, *args, org_pk=None, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.org_pk = org_pk
        self.can_add_users = True
        if org_pk is not None:
            self.organization = Organization.objects.get(pk=org_pk)
            self.can_add_users = user is not None and self.organization.can_search_members(user)
            field = self.fields[self.user_list_field]
            field.widget.data_view = None
            field.widget.data_url = reverse('organization_profile_select2', args=(org_pk,))
            # A former member can remain selected, but cannot be newly added.
            current = getattr(self.instance, self.user_list_field).values('pk') if self.instance.pk else ()
            allowed = Q(pk__in=current)
            if self.can_add_users:
                allowed |= Q(pk__in=self.organization.members.values('pk'))
            field.queryset = field.queryset.filter(allowed)

    def clean(self):
        cleaned = super().clean()
        text = cleaned.get('additional_usernames', '')
        names = {name.lower(): name for name in text.replace(',', ' ').split()}
        if not names:
            return cleaned
        if not self.can_add_users:
            self.add_error('additional_usernames', _('Permission denied'))
            return cleaned
        if self.user_list_field not in cleaned:
            return cleaned

        # With Select2 enabled the browser resolves these into ordinary selected IDs.
        candidates = self.fields[self.user_list_field].queryset
        if self.org_pk is not None:
            candidates = candidates.filter(organizations=self.organization)
        matches = candidates.filter(user__username__in=names.values()).values_list('user__username', 'pk')
        matched = {username.lower(): pk for username, pk in matches if username.lower() in names}
        missing = [name for key, name in names.items() if key not in matched]
        if missing:
            self.add_error('additional_usernames', ValidationError(
                _('Could not match these usernames: %(names)s'), code='unmatched', params={'names': ', '.join(missing)},
            ))
        else:
            selected = cleaned[self.user_list_field]
            cleaned[self.user_list_field] = selected | candidates.filter(pk__in=matched.values())
        return cleaned


class ProblemEditForm(UserListForm):
    user_list_field = 'testers'
    statement_file = forms.FileField(
        required=False,
        validators=[FileExtensionValidator(allowed_extensions=settings.PDF_STATEMENT_SAFE_EXTS)],
        widget=forms.FileInput(attrs={'accept': 'application/pdf'}),
        label=_('Statement file'),
    )
    required_css_class = 'required'

    def __init__(self, *args, **kwargs):
        super(ProblemEditForm, self).__init__(*args, **kwargs)
        limit = _('Maximum file size is %s.') % filesizeformat(settings.PDF_STATEMENT_MAX_FILE_SIZE)
        self.fields['statement_file'].help_text = limit
        if self.files.get('statement_file'):
            self.fields['statement_file'].help_text = format_lazy(
                '{} {}', _('Changes were not saved. Choose any new files again before saving.'), limit,
            )

        # Only allow to public/private problem in organization
        if self.org_pk is None:
            self.fields.pop('is_public')
        else:
            self.fields['testers'].label = _('Private users')
            self.fields['testers'].help_text = _('If private, only these users may see the problem.')

    def clean_code(self):
        code = self.cleaned_data['code']
        if self.org_pk is None:
            return code
        if not getattr(settings, 'VNOJ_REQUIRE_ORG_PROBLEM_PREFIX', False):
            return code
        prefix = ''.join(x for x in self.organization.slug.lower() if x.isalnum()) + '_'
        if not code.startswith(prefix):
            raise forms.ValidationError(_('Problem id code must starts with `%s`') % (prefix, ),
                                        'problem_id_invalid_prefix')
        return code

    def clean_statement_file(self):
        content = self.files.get('statement_file', None)
        if content is not None:
            if not (self.user and self.user.has_perm('judge.upload_file_statement')):
                raise forms.ValidationError(_("You don't have permission to upload file-type statement."),
                                            'pdf_upload_permission_denined')
            validate_pdf_upload(content, user_id=self.user.pk if self.user else None)

        return content

    def clean_time_limit(self):
        has_high_perm = self.user and self.user.has_perm('judge.high_problem_timelimit')
        timelimit = self.cleaned_data['time_limit']
        if timelimit and timelimit > settings.VNOJ_PROBLEM_TIMELIMIT_LIMIT and not has_high_perm:
            raise forms.ValidationError(_('You cannot set time limit higher than %d seconds')
                                        % settings.VNOJ_PROBLEM_TIMELIMIT_LIMIT,
                                        'problem_timelimit_too_long')
        return self.cleaned_data['time_limit']

    class Meta:
        model = Problem
        fields = ['is_public', 'code', 'name', 'time_limit', 'memory_limit', 'points', 'partial',
                  'statement_file', 'source', 'types', 'group', 'submission_source_visibility_mode',
                  'testcase_visibility_mode', 'description', 'testers']
        widgets = {
            'types': Select2MultipleWidget,
            'group': Select2Widget,
            'description': MartorWidget(attrs={'data-markdownfy-url': reverse_lazy('problem_preview')}),
            'testers': HeavySelect2MultipleWidget(
                data_view='profile_select2',
                attrs={'style': 'width: 100%'},
            ),
        }
        labels = {
            'time_limit': _('Time limit (seconds)'),
            'memory_limit': _('Memory limit (KiB)'),
        }
        help_texts = {
            'time_limit': _('Fractional seconds are allowed, e.g. 1.5.'),
            'memory_limit': _('For 256 MiB, enter 262144.'),
            'is_public': _(
                'If public, all members in organization can view it. <strong>Set it as private '
                'if you want to use it in a contest, otherwise, users can see the problem '
                'even if they do not join the contest!</strong>'),
            'code': _('Problem code, e.g: voi19_post'),
            'name': _('The full name of the problem, '
                      'as shown in the problem list. For example: VOI19 - A cong B'),
            'points': _('Points for a full solution.'),
        }
        error_messages = {
            'code': {
                'invalid': _('Only accept alphanumeric characters (a-z, 0-9) and underscore (_)'),
            },
        }


class ProblemImportPolygonForm(Form):
    code = CharField(label=_('Problem code'), max_length=32,
                     help_text=_('Use lowercase letters, numbers and underscores.'),
                     validators=[RegexValidator('^[a-z0-9_]+$', _('Problem code must be ^[a-z0-9_]+$'))])
    package = forms.FileField(
        label=_('Package'),
        widget=forms.FileInput(attrs={'accept': 'application/zip'}),
    )
    ignore_zero_point_batches = forms.BooleanField(required=False, label=_('Ignore zero-point batches'))
    ignore_zero_point_cases = forms.BooleanField(required=False, label=_('Ignore zero-point cases'))
    append_main_solution_to_tutorial = forms.BooleanField(required=False, initial=True,
                                                          label=_('Append main solution to tutorial'))
    main_tutorial_language = forms.CharField(label=_('Tutorial language'), required=False, max_length=100)
    do_update = forms.BooleanField(required=False, initial=False, disabled=True, widget=forms.HiddenInput())

    def clean_package(self):
        package = self.cleaned_data.get('package')
        if package and 'problem.xml' not in validate_zip_upload(package):
            raise ValidationError(_('Not valid Polygon package'))
        return package

    def __init__(self, code=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if code is not None:
            self.fields['code'].initial = code
            self.fields['code'].disabled = True
            self.fields['do_update'].initial = True


class ProblemImportPolygonStatementForm(Form):
    polygon_language = CharField(label=_('Statement language'), max_length=100)
    site_language = ChoiceField(label=_('Corresponding site language'),
                                choices=(('', '—'), *settings.LANGUAGES))


class ProblemImportPolygonStatementFormSet(formset_factory(
    ProblemImportPolygonStatementForm, extra=len(settings.LANGUAGES),
)):
    def clean(self):
        if any(self.errors):
            return
        rows = [row for row in self.cleaned_data if row]
        if not rows:
            return
        for key in ('polygon_language', 'site_language'):
            if len({row[key] for row in rows}) != len(rows):
                raise ValidationError(_('Choose each language only once.'))
        if not any(row['site_language'] == settings.LANGUAGE_CODE for row in rows):
            raise ValidationError(_('Choose a statement for the default site language.'))


class ProposeProblemSolutionFormSet(inlineformset_factory(Problem, Solution, form=ProposeProblemSolutionForm)):
    pass


class LanguageLimitFormSet(inlineformset_factory(Problem, LanguageLimit, form=LanguageLimitForm, extra=1)):
    pass


class DownloadDataForm(Form):
    submission_download = BooleanField(required=False, label=_('Submissions'))
    submission_problem_glob = CharField(
        initial='*', required=False, label=_('Problem code'), max_length=100,
        help_text=_('Use * for all problems or a pattern such as sum*.'),
    )
    submission_results = MultipleChoiceField(
        required=False, widget=forms.CheckboxSelectMultiple, choices=Submission.RESULT, label=_('Results'),
    )

    def clean(self):
        data = super().clean()
        if not data.get('submission_download'):
            if not data.get('comment_download'):
                raise ValidationError(_('Please select at least one thing to download.'))
            data.update(submission_problem_glob='*', submission_results=[])
        elif 'submission_problem_glob' in data and not data['submission_problem_glob']:
            self.add_error('submission_problem_glob', _('Enter a problem code or * for all problems.'))
        return data


class UserDownloadDataForm(DownloadDataForm):
    comment_download = BooleanField(required=False, label=_('Comments'))


class ContestDownloadDataForm(DownloadDataForm):
    submission_download = BooleanField(initial=True, disabled=True, required=False, label=_('Submissions'))


class ProblemSubmitForm(ModelForm):
    source = CharField(
        max_length=1048576, required=False,
        widget=AceWidget(theme='twilight', no_ace_media=True, show_exit_hint=False),
    )
    submission_file = forms.FileField(
        label=_('Source file'),
        required=False,
    )
    judge = ChoiceField(choices=(), widget=forms.HiddenInput(), required=False)

    def clean(self):
        cleaned_data = super(ProblemSubmitForm, self).clean()
        self.check_submission()
        return cleaned_data

    def check_submission(self):
        source = self.cleaned_data.get('source', '')
        content = self.files.get('submission_file', None)
        language = self.cleaned_data.get('language', None)
        if language is None:
            return
        lang_obj = language

        if (source != '' and content is not None) or (source == '' and content is None) or \
                (source != '' and lang_obj.file_only) or (content is not None and not lang_obj.file_only):
            raise forms.ValidationError(_('Source code/file is missing or redundant. Please try again'))

        if content:
            max_file_size = lang_obj.file_size_limit * 1024 * 1024
            ext = os.path.splitext(content.name)[1][1:]

            if ext.lower() != lang_obj.extension.lower():
                raise forms.ValidationError(_('Wrong file type for language %(lang)s, expected %(lang_ext)s'
                                              ', found %(ext)s')
                                            % {'lang': language, 'lang_ext': lang_obj.extension, 'ext': ext})

            elif content.size > max_file_size:
                raise forms.ValidationError(_('File size is too big! Maximum file size is %s')
                                            % filesizeformat(max_file_size))

            if lang_obj.key == 'SCRATCH':
                try:
                    with zipfile.ZipFile(content.file) as archive:
                        info = archive.getinfo('project.json')
                        if info.file_size > max_file_size:
                            raise forms.ValidationError(_('project.json is too big! Maximum file size is %s')
                                                        % filesizeformat(max_file_size))
                        with archive.open('project.json') as project_file:
                            project_bytes = project_file.read(max_file_size + 1)
                except (zipfile.BadZipFile, KeyError):
                    raise forms.ValidationError(_('Invalid Scratch project archive.'))
                if len(project_bytes) > max_file_size:
                    raise forms.ValidationError(_('project.json is too big! Maximum file size is %s')
                                                % filesizeformat(max_file_size))
                self.files['submission_file'].file = io.BytesIO(project_bytes)
                self.files['submission_file'].size = len(project_bytes)

    def __init__(self, *args, judge_choices=(), **kwargs):
        super(ProblemSubmitForm, self).__init__(*args, **kwargs)
        self.fields['language'].empty_label = None
        self.fields['language'].label_from_instance = attrgetter('display_name')
        self.fields['language'].queryset = Language.objects.filter(judges__online=True).distinct()

        if judge_choices:
            self.fields['judge'].widget = forms.Select()
            self.fields['judge'].choices = (('', _('Any judge')),) + judge_choices

    class Meta:
        model = Submission
        fields = ['language']


class TagProblemCreateForm(Form):
    problem_url = forms.URLField(
        max_length=TagProblem._meta.get_field('link').max_length, label=_('Problem URL'),
        widget=forms.URLInput(attrs={'autocapitalize': 'none', 'spellcheck': 'false'}),
    )

    def __init__(self, *args, problem_url=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['problem_url'].help_text = format_lazy(
            _('Supported judges: {judges}'), judges=', '.join(name for code, name in settings.OJ_LIST),
        )
        if problem_url is not None:
            self.fields['problem_url'].initial = problem_url

    def clean_problem_url(self):
        url = self.cleaned_data['problem_url']
        try:
            data = OJAPI.get_problem_data(url)
            self.problem_code = TagProblem._meta.get_field('code').clean(data['codename'], None)
            self.judge = data['judge']
        except (APIError, ValidationError):
            raise ValidationError(_('Enter a problem link from a supported judge.'))
        return url


class TagProblemAssignForm(Form):
    tags = forms.ModelMultipleChoiceField(
        queryset=Tag.objects.order_by('pk'), to_field_name='code',
        error_messages={
            'required': _('Select at least one new tag.'),
            'invalid_choice': _('A tag is no longer available. Check your selection and try again.'),
        },
    )


class OrganizationForm(ModelForm):
    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super(OrganizationForm, self).__init__(*args, **kwargs)
        if not (self.user and self.user.has_perm('judge.change_open_organization')):
            self.fields.pop('is_open', None)

    class Meta:
        model = Organization
        fields = ['name', 'slug', 'is_open', 'about', 'logo_override_image', 'admins']
        widgets = {'about': MartorWidget(attrs={'data-markdownfy-url': reverse_lazy('organization_preview')})}
        if HeavySelect2MultipleWidget is not None:
            widgets.update({
                'admins': HeavySelect2MultipleWidget(
                    data_view='profile_select2',
                    attrs={'style': 'width: 100%'},
                ),
            })


class SocialAuthMixin:
    def _has_social_auth(self, key):
        return (getattr(settings, 'SOCIAL_AUTH_%s_KEY' % key, None) and
                getattr(settings, 'SOCIAL_AUTH_%s_SECRET' % key, None))

    @property
    def has_google_auth(self):
        return self._has_social_auth('GOOGLE_OAUTH2')

    @property
    def has_facebook_auth(self):
        return self._has_social_auth('FACEBOOK')

    @property
    def has_github_auth(self):
        return self._has_social_auth('GITHUB_SECURE')


class CustomAuthenticationForm(AuthenticationForm, SocialAuthMixin):
    def __init__(self, *args, **kwargs):
        super(CustomAuthenticationForm, self).__init__(*args, **kwargs)
        self.fields['username'].widget.attrs.update({'placeholder': _('Username')})
        self.fields['password'].widget.attrs.update({'placeholder': _('Password')})

    def clean(self):
        try:
            return super(CustomAuthenticationForm, self).clean()
        except forms.ValidationError:
            username = self.cleaned_data.get('username')
            password = self.cleaned_data.get('password')
            if username and password:
                user = User.objects.filter(username=username).first()
                if user is not None and not user.is_active and user.check_password(password):
                    self.confirm_login_allowed(user)
            raise

    def confirm_login_allowed(self, user):
        profile = getattr(user, 'profile', None)
        if profile is not None and profile.is_banned:
            raise forms.ValidationError(
                _('This account has been banned. Reason: %s') % profile.ban_reason,
                code='banned',
            )
        super(CustomAuthenticationForm, self).confirm_login_allowed(user)


class UserBanForm(Form):
    ban_reason = CharField(label=_('Ban reason'), widget=forms.Textarea(attrs={'rows': 3}))


class NoAutoCompleteCharField(forms.CharField):
    def widget_attrs(self, widget):
        attrs = super(NoAutoCompleteCharField, self).widget_attrs(widget)
        attrs['autocomplete'] = 'off'
        return attrs


class TOTPForm(Form):
    TOLERANCE = settings.DMOJ_TOTP_TOLERANCE_HALF_MINUTES

    totp_or_scratch_code = NoAutoCompleteCharField(required=False, widget=forms.TextInput(attrs={'autofocus': True}))

    def __init__(self, *args, **kwargs):
        self.profile = kwargs.pop('profile')
        super().__init__(*args, **kwargs)

    @property
    def has_scratch_codes(self):
        return bool(_parse_scratch_codes(self.profile.scratch_codes))

    def clean(self):
        totp_or_scratch_code = self.cleaned_data.get('totp_or_scratch_code') or ''
        try:
            validator = two_factor_validators_by_length[len(totp_or_scratch_code)]
        except KeyError:
            raise ValidationError(_('Invalid code length.'))
        validator['regex_validator'](totp_or_scratch_code)
        if validator['verify'](totp_or_scratch_code, self.profile):
            raise ValidationError(validator['err'])


class TOTPEnableForm(TOTPForm):
    def __init__(self, *args, **kwargs):
        self.totp_key = kwargs.pop('totp_key')
        super().__init__(*args, **kwargs)
        # The first visit starts at the QR code, above the verification field.
        self.fields['totp_or_scratch_code'].widget.attrs.update(autofocus=self.is_bound, inputmode='numeric')

    def clean(self):
        totp_validate = two_factor_validators_by_length[TOTP_CODE_LENGTH]
        code = self.cleaned_data.get('totp_or_scratch_code') or ''
        totp_validate['regex_validator'](code)
        if not pyotp.TOTP(self.totp_key).verify(code, valid_window=settings.DMOJ_TOTP_TOLERANCE_HALF_MINUTES):
            raise ValidationError(totp_validate['err'])


class TwoFactorLoginForm(TOTPForm):
    webauthn_response = forms.CharField(widget=forms.HiddenInput(), required=False)

    def __init__(self, *args, **kwargs):
        self.webauthn_challenge = kwargs.pop('webauthn_challenge')
        self.webauthn_origin = kwargs.pop('webauthn_origin')
        super().__init__(*args, **kwargs)

    def clean(self):
        totp_or_scratch_code = self.cleaned_data.get('totp_or_scratch_code')
        if self.profile.is_webauthn_enabled and self.cleaned_data.get('webauthn_response'):
            if len(self.cleaned_data['webauthn_response']) > 65536:
                raise ValidationError(_('Invalid WebAuthn response.'))

            if not self.webauthn_challenge:
                raise ValidationError(_('No WebAuthn challenge issued.'))

            try:
                response = json.loads(self.cleaned_data['webauthn_response'])
            except (ValueError, TypeError):
                raise ValidationError(_('Invalid WebAuthn response.'))
            if not isinstance(response, dict):
                raise ValidationError(_('Invalid WebAuthn response.'))

            try:
                credential = self.profile.webauthn_credentials.get(cred_id=response.get('id', ''))
            except WebAuthnCredential.DoesNotExist:
                raise ValidationError(_('Invalid WebAuthn credential ID.'))

            user = credential.webauthn_user
            # Work around a useless check in the webauthn package.
            user.credential_id = credential.cred_id
            assertion = webauthn.WebAuthnAssertionResponse(
                webauthn_user=user,
                assertion_response=response.get('response'),
                challenge=self.webauthn_challenge,
                origin=self.webauthn_origin,
                uv_required=False,
            )

            try:
                sign_count = assertion.verify()
            except Exception as e:
                raise ValidationError(str(e))

            credential.counter = sign_count
            credential.save(update_fields=['counter'])
        elif totp_or_scratch_code:
            if self.profile.is_totp_enabled and self.profile.check_totp_code(totp_or_scratch_code):
                return
            with transaction.atomic():
                locked_profile = Profile.objects.select_for_update().get(pk=self.profile.pk)
                scratch_codes = _parse_scratch_codes(locked_profile.scratch_codes)
                if totp_or_scratch_code in scratch_codes:
                    scratch_codes.remove(totp_or_scratch_code)
                    locked_profile.scratch_codes = json.dumps(scratch_codes)
                    locked_profile.save(update_fields=['scratch_codes'])
                    self.profile.scratch_codes = locked_profile.scratch_codes
                    return
            if self.profile.is_totp_enabled:
                raise ValidationError(_('Invalid two-factor authentication token or scratch code.'))
            else:
                raise ValidationError(_('Invalid scratch code.'))
        else:
            raise ValidationError(_('Enter a verification code.'))


class ProblemCloneForm(Form):
    code = CharField(label=_('New problem code'), max_length=32,
                     help_text=_('Use lowercase letters, numbers and underscores.'),
                     validators=[RegexValidator('^[a-z0-9_]+$', _('Problem code must be ^[a-z0-9_]+$'))])

    def clean_code(self):
        code = self.cleaned_data['code']
        if Problem.objects.filter(code=code).exists():
            raise ValidationError(_('Problem with code already exists.'))
        return code


class ContestAnnouncementForm(forms.ModelForm):
    class Meta:
        model = ContestAnnouncement
        fields = ['title', 'description']
        widgets = {
            'description': MartorWidget(attrs={'style': 'width: 100%'}),
        }


class ContestCloneForm(Form):
    key = CharField(label=_('New contest key'), max_length=32,
                    help_text=_('Use lowercase letters, numbers and underscores.'),
                    validators=[RegexValidator('^[a-z0-9_]+$', _('Contest id must be ^[a-z0-9_]+$'))])

    def clean_key(self):
        key = self.cleaned_data['key']
        if Contest.objects.filter(key=key).exists():
            raise ValidationError(_('Contest with key already exists.'))
        return key


class ProposeContestProblemForm(ModelForm):
    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super(ProposeContestProblemForm, self).__init__(*args, **kwargs)

        self.fields['problem'].queryset = Problem.get_visible_problems(self.user)

    class Meta:
        model = ContestProblem
        verbose_name = _('Problem')
        verbose_name_plural = 'Problems'
        fields = (
            'problem', 'points', 'order', 'max_submissions',
        )

        widgets = {
            'problem': HeavySelect2Widget(data_view='problem_select2', attrs={'style': 'width: 100%'}),
        }

        error_messages = {
            'problem': {'invalid_choice': _('No such problem.')},
        }


class ProposeContestProblemFormSet(
        inlineformset_factory(
            Contest,
            ContestProblem,
            form=ProposeContestProblemForm,
            can_delete=True,
            extra=1,
        )):

    def clean(self) -> None:
        """Checks that no Contest problems have the same order."""
        super(ProposeContestProblemFormSet, self).clean()
        if any(self.errors):
            # Don't bother validating the formset unless each form is valid on its own
            return
        orders = {}
        for row, form in enumerate(self.forms, start=1):
            if self.can_delete and self._should_delete_form(form):
                continue
            order = form.cleaned_data.get('order')
            if order is None:
                continue
            if order in orders:
                form.add_error('order', _('Same as row %(row)d.') % {'row': orders[order]})
            else:
                orders[order] = row


class BlogPostForm(ModelForm):
    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super(BlogPostForm, self).__init__(*args, **kwargs)

        if not (self.user and self.user.has_perm('judge.mark_global_post')):
            self.fields.pop('global_post', None)
        if not (self.user and self.user.has_perm('judge.pin_post')):
            self.fields.pop('sticky', None)

    class Meta:
        model = BlogPost
        fields = ['title', 'publish_on', 'visible', 'global_post', 'sticky', 'content']
        widgets = {
            'content': MartorWidget(attrs={'data-markdownfy-url': reverse_lazy('blog_preview')}),
            'summary': MartorWidget(attrs={'data-markdownfy-url': reverse_lazy('blog_preview')}),
            'publish_on': local_datetime_input(),
        }


class ContestForm(UserListForm):
    user_list_field = 'private_contestants'
    required_css_class = 'required'

    def __init__(self, *args, **kwargs):
        super(ContestForm, self).__init__(*args, **kwargs)

        is_org_private = self.org_pk is not None or (
            self.instance is not None and self.instance.pk and self.instance.is_organization_private
        )
        is_private_instance = self.instance is not None and self.instance.pk and self.instance.is_private
        if (self.user is not None and not self.user.has_perm('judge.change_contest_visibility') and
                not is_org_private and not is_private_instance and
                not self.user.has_perm('judge.create_private_contest')):
            self.fields.pop('is_visible', None)

    def clean(self):
        cleaned_data = super().clean()
        start_time = cleaned_data.get('start_time')
        end_time = cleaned_data.get('end_time')

        has_long_perm = self.user and self.user.has_perm('judge.long_contest_duration')
        if end_time and start_time and \
           (end_time - start_time) > timedelta(days=settings.VNOJ_CONTEST_DURATION_LIMIT) and not has_long_perm:
            self.add_error('end_time', ValidationError(
                _('Contest duration cannot be longer than %d days') % settings.VNOJ_CONTEST_DURATION_LIMIT,
                code='contest_duration_too_long',
            ))

        is_org_private = self.org_pk is not None or (
            self.instance is not None and self.instance.pk and self.instance.is_organization_private
        )
        already_public = self.instance.pk and self.instance.is_visible and not self.instance.is_private
        if (cleaned_data.get('is_visible') and self.user is not None and
                not self.user.has_perm('judge.change_contest_visibility') and not already_public and
                not is_org_private and not cleaned_data.get('is_private')):
            raise forms.ValidationError(
                _('You do not have permission to make a public contest visible.'),
                'contest_visibility_permission_denied',
            )
        return cleaned_data

    def clean_key(self):
        key = self.cleaned_data['key']
        if self.org_pk is None:
            return key
        prefix = ''.join(x for x in self.organization.slug.lower() if x.isalnum()) + '_'
        if not key.startswith(prefix):
            raise forms.ValidationError(_('Contest id must starts with `%s`') % (prefix, ),
                                        'contest_id_invalid_prefix')
        return key

    class Meta:
        model = Contest
        fields = [
            'key', 'name',
            'start_time', 'end_time', 'is_visible',
            'use_clarifications',
            'hide_problem_tags',
            'hide_problem_authors',
            'show_short_display',
            'scoreboard_visibility',
            'format_name',
            'description',
            'is_private',
            'private_contestants',
        ]

        widgets = {
            'start_time': local_datetime_input(),
            'end_time': local_datetime_input(),
            'description': MartorWidget(attrs={'data-markdownfy-url': reverse_lazy('contest_preview')}),
            'private_contestants': HeavySelect2MultipleWidget(
                data_view='profile_select2',
                attrs={'style': 'width: 100%'},
            ),
        }
        labels = {
            'is_visible': _('Show contest'),
            'use_clarifications': _('Use clarifications instead of comments'),
            'show_short_display': _('Show contest rules on the contest page'),
            'scoreboard_visibility': _('Standings during the contest'),
        }
        help_texts = {
            'is_visible': _('Access restrictions still apply to private contests.'),
            'use_clarifications': '',
            'hide_problem_tags': '',
            'hide_problem_authors': '',
            'show_short_display': '',
            'scoreboard_visibility': '',
            'format_name': '',
        }
        error_messages = {
            'key': {
                'invalid': _('Only accept alphanumeric characters (a-z, 0-9) and underscore (_)'),
            },
        }


class ProblemRejudgeForm(Form):
    start = forms.IntegerField(label=_('First ID'), required=False, min_value=1, max_value=2 ** 63 - 1)
    end = forms.IntegerField(label=_('Last ID'), required=False, min_value=1, max_value=2 ** 63 - 1)
    language = forms.TypedMultipleChoiceField(label=_('Language'), required=False, coerce=int)
    result = MultipleChoiceField(label=_('Result'), required=False, choices=Submission.RESULT)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['language'].choices = [(pk, name or key) for pk, key, name in
                                           Language.objects.order_by('key').values_list('pk', 'key', 'short_name')]
        self.fields['result'].choices = [(code, '%s · %s' % (code, label)) for code, label in Submission.RESULT]

    def clean(self):
        data = super().clean()
        if hasattr(self.data, 'getlist') and any(len(self.data.getlist(key)) > 1 for key in ('start', 'end')):
            raise ValidationError(_('Use a single range of submission IDs.'))
        if 'start' not in data or 'end' not in data:
            return data
        start, end = data['start'], data['end']
        if (start is None) != (end is None) or (self.data.get('use_range') == 'on' and start is None):
            self.add_error('start' if start is None else 'end', _('Enter both IDs or leave both blank.'))
        elif start is not None and end < start:
            self.add_error('end', _('The ending ID must be at least the starting ID.'))
        return data

    def filter_submissions(self, queryset):
        data = self.cleaned_data
        if data['start'] is not None:
            queryset = queryset.filter(pk__range=(data['start'], data['end']))
        if data['language']:
            queryset = queryset.filter(language_id__in=data['language'])
        if data['result']:
            queryset = queryset.filter(result__in=data['result'])
        return queryset
