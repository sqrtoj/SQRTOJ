import json
import mimetypes
import os

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Prefetch
from django.forms import BaseModelFormSet, CharField, ChoiceField, HiddenInput, ModelForm, formset_factory
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _, gettext_lazy
from django.views.generic import DetailView

from judge.highlight_code import source_listing
from judge.models import Problem, ProblemData, ProblemTestCase, Submission, SubmissionTestCase, problem_data_storage
from judge.models.problem_data import CUSTOM_CHECKERS, IO_METHODS
from judge.utils.problem_data import ProblemDataCompiler
from judge.utils.submission_visibility import filter_visible_contests
from judge.utils.unicode import utf8text
from judge.utils.upload_security import get_zip_names, validate_zip_upload
from judge.utils.views import TitleMixin, add_file_response
from judge.views.problem import ProblemMixin

mimetypes.init()
mimetypes.add_type('application/x-yaml', '.yml')


def checker_args_cleaner(self):
    data = self.cleaned_data['checker_args']
    if not data or data.isspace():
        return ''
    try:
        if not isinstance(json.loads(data), dict):
            raise ValidationError(_('Checker arguments must be a JSON object.'))
    except ValueError:
        raise ValidationError(_('Checker arguments is invalid JSON.'))
    return data


def grader_args_cleaner(self):
    data = self.cleaned_data['grader_args']
    if not data or data.isspace():
        return ''
    try:
        if not isinstance(json.loads(data), dict):
            raise ValidationError(_('Grader arguments must be a JSON object'))
    except ValueError:
        raise ValidationError(_('Grader arguments is invalid JSON'))
    return data


def _saved_arguments(raw):
    try:
        args = json.loads(raw or '{}')
    except ValueError:
        return {}
    return args if isinstance(args, dict) else {}


class ProblemDataForm(ModelForm):
    io_method = ChoiceField(choices=IO_METHODS, label=gettext_lazy('IO Method'), initial='standard', required=False)
    io_input_file = CharField(max_length=100, label=gettext_lazy('Input from file'), required=False)
    io_output_file = CharField(max_length=100, label=gettext_lazy('Output to file'), required=False)
    checker_type = ChoiceField(choices=CUSTOM_CHECKERS, label=gettext_lazy('Checker format'), required=False)
    precision = forms.IntegerField(label=gettext_lazy('Decimal places'), initial=6, min_value=0, required=False)
    percentage = forms.BooleanField(label=gettext_lazy('Treat checker points as percentage'), required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        grader = _saved_arguments(self.instance.grader_args)
        checker = _saved_arguments(self.instance.checker_args)
        for key in ('io_method', 'io_input_file', 'io_output_file'):
            if key in grader:
                self.initial[key] = grader[key]
        self.initial.update(checker_type=checker.get('type', CUSTOM_CHECKERS[0][0]),
                            percentage=checker.get('treat_checker_points_as_percentage', False),
                            precision=checker.get('precision', 6))

    def clean(self):
        data = super().clean()
        if data.get('grader') in ('interactive', 'signature'):
            self._require_file(data, 'custom_grader', _('Choose a custom grader file.'))
        if data.get('grader') == 'signature':
            self._require_file(data, 'custom_header', _('Choose a header file.'))
        if 'grader_args' in data:
            grader = _saved_arguments(data['grader_args'])
            for key in ('io_method', 'io_input_file', 'io_output_file'):
                grader.pop(key, None)
            if data.get('grader') == 'standard' and data.get('io_method') == 'file':
                grader['io_method'] = 'file'
                for key in ('io_input_file', 'io_output_file'):
                    if data.get(key):
                        grader[key] = data[key]
                    elif key not in self.errors:
                        self.add_error(key, _('You must specify both input and output files.'))
            data['grader_args'] = json.dumps(grader) if grader else ''
        if 'checker_args' in data:
            data['checker_args'] = self._checker_arguments(data)
        return data

    def _require_file(self, data, name, message):
        if not data.get(name) and name not in self.errors:
            self.add_error(name, message)

    def _checker_arguments(self, data):
        checker = data.get('checker', '')
        if checker.startswith('floats'):
            precision = data.get('precision')
            return json.dumps({'precision': 6 if precision is None else precision})
        if checker != 'bridged':
            return ''
        file = data.get('custom_checker')
        if not file:
            if 'custom_checker' not in self.errors:
                self.add_error('custom_checker', _('Custom checker file must be provided for bridged checker.'))
            return ''
        name = os.path.basename(file.name)
        lang = {'cpp': 'CPP17', 'pas': 'PAS', 'java': 'JAVA8'}.get(os.path.splitext(name)[1][1:].lower())
        if not lang:
            self.add_error('custom_checker', _('Only C++, Pascal, or Java checkers are supported.'))
            return ''
        kind = data.get('checker_type') or CUSTOM_CHECKERS[0][0]
        args = {'files': name, 'lang': lang, 'type': kind}
        if kind == 'testlib' and data.get('percentage'):
            args['treat_checker_points_as_percentage'] = True
        return json.dumps(args)

    def clean_zipfile(self):
        zipfile = self.cleaned_data['zipfile']
        if hasattr(self, 'zip_error') and self.zip_error:
            raise ValidationError(self.zip_error)
        return zipfile

    clean_checker_args = checker_args_cleaner
    clean_grader_args = grader_args_cleaner

    class Meta:
        model = ProblemData
        fields = [
            'zipfile',
            'grader', 'io_method', 'io_input_file', 'io_output_file',
            'custom_grader', 'custom_header', 'grader_args',
            'checker', 'custom_checker', 'checker_args', 'checker_type', 'precision', 'percentage',
            'output_limit',
        ]
        widgets = {
            'checker_args': HiddenInput,
            'zipfile': forms.ClearableFileInput(attrs={'accept': '.zip'}),
            'custom_checker': forms.ClearableFileInput(attrs={'accept': '.cpp,.pas,.java'}),
            'custom_grader': forms.ClearableFileInput(attrs={'accept': '.cpp'}),
            'custom_header': forms.ClearableFileInput(attrs={'accept': '.h'}),
            'grader_args': forms.Textarea(attrs={'rows': 3}),
        }
        help_texts = {
            'output_limit': gettext_lazy('Optional. Set a limit for output larger than 20 MB.'),
        }


class ProblemCaseForm(ModelForm):
    clean_checker_args = checker_args_cleaner

    class Meta:
        model = ProblemTestCase
        fields = ('order', 'type', 'input_file', 'output_file', 'points', 'is_pretest',
                  'checker', 'checker_args', 'generator_args')
        widgets = {
            'generator_args': HiddenInput,
            'checker': HiddenInput,
            'checker_args': HiddenInput,
            'input_file': forms.TextInput(attrs={'list': 'case-files', 'autocomplete': 'off'}),
            'output_file': forms.TextInput(attrs={'list': 'case-files', 'autocomplete': 'off'}),
        }


class ProblemCaseFormSet(formset_factory(ProblemCaseForm, formset=BaseModelFormSet, extra=0, can_delete=True)):
    model = ProblemTestCase

    def __init__(self, *args, **kwargs):
        self.valid_files = set(kwargs.pop('valid_files', ()))
        self.check_files = kwargs.pop('check_files', True)
        super().__init__(*args, **kwargs)

    def clean(self):
        super().clean()
        batch = None
        has_cases = False
        scores = []
        for form in self.ordered_rows:
            data = form.cleaned_data
            kind = data.get('type')
            if data.get('DELETE') or not kind:
                continue
            # The compiler closes the current batch at the next start or at EOF.
            if kind in ('S', 'E') and batch is not None and not has_cases:
                batch.add_error('type', _('Empty batches not allowed.'))
            if kind == 'E':
                if batch is None:
                    form.add_error('type', _('Start a batch before ending it.'))
                batch = None
                continue
            if kind == 'S' or batch is None:
                if data.get('points') is not None:
                    scores.append(data['points'])
                elif 'points' in data:
                    form.add_error('points', _('Enter points for this case or batch.'))
            if kind == 'S':
                batch = form
                has_cases = False
                continue
            has_cases = True
            if not self.check_files:
                continue
            for name in ('input_file', 'output_file'):
                if name in data and data[name] not in self.valid_files:
                    form.add_error(name, _('File missing from the archive.'))
        if batch is not None and not has_cases:
            batch.add_error('type', _('Empty batches not allowed.'))
        if scores and sum(scores) <= 0 and not any(self.errors):
            raise ValidationError(_('Total points must be greater than 0.'))

    @property
    def ordered_rows(self):
        # Keep the browser order on validation errors without changing the formset indices.
        def position(form):
            try:
                return int(form['order'].value())
            except (ValueError, TypeError):
                return len(self.forms) + 1

        return sorted(self.forms, key=position) if self.is_bound else self.forms


class ProblemManagerMixin(LoginRequiredMixin, ProblemMixin, DetailView):
    def get_object(self, queryset=None):
        problem = super(ProblemManagerMixin, self).get_object(queryset)
        if problem.is_manually_managed:
            raise Http404()
        if self.request.user.is_superuser or problem.is_editable_by(self.request.user):
            return problem
        raise Http404()


class ProblemSubmissionDiff(TitleMixin, ProblemMixin, DetailView):
    template_name = 'problem/submission-diff.html'

    def get_title(self):
        return _('Comparing submissions for {0}').format(self.object.name)

    def get_content_title(self):
        return mark_safe(escape(_('Comparing submissions for {0}')).format(
            format_html('<a href="{1}">{0}</a>', self.object.name, reverse('problem_detail', args=[self.object.code])),
        ))

    def get_object(self, queryset=None):
        problem = super(ProblemSubmissionDiff, self).get_object(queryset)
        if problem.is_editable_by(self.request.user):
            return problem
        raise Http404()

    def get_context_data(self, **kwargs):
        context = super(ProblemSubmissionDiff, self).get_context_data(**kwargs)

        subs = Submission.objects.none()
        if 'username' in self.request.GET:
            usernames = [name.strip() for value in self.request.GET.getlist('username')
                         for name in value.split(',') if name.strip()]
            subs = Submission.objects.filter(problem=self.object, user__user__username__in=usernames)
        elif 'id' in self.request.GET:
            ids = self.request.GET.getlist('id')
            if all(value.isdecimal() and len(value) <= 18 for value in ids):
                subs = Submission.objects.filter(problem=self.object, id__in=ids)

        subs = filter_visible_contests(subs, self.request.user, limit_to_batch=True)
        cases = SubmissionTestCase.objects.only('submission_id', 'case', 'status', 'time', 'output')
        subs = list(subs.filter(language__file_only=False, source__isnull=False).select_related(
            'language', 'user__user', 'user__display_badge',
        ).prefetch_related(Prefetch('test_cases', queryset=cases)).order_by('id'))

        context['submissions'] = subs
        context['highlight'] = self.request.GET.get('highlight', '')

        if subs:
            # Jobs may arrive out of order or have gaps. Match cases by judge position across all attempts.
            count = ProblemTestCase.objects.filter(dataset=self.object, type='C').count()
            rows = {sub.id: {case.case: case for case in sub.test_cases.all()} for sub in subs}
            context['case_numbers'] = sorted(set(range(1, count + 1)).union(*rows.values()))
            context['case_rows'] = rows
        return context


class ProblemDataView(TitleMixin, ProblemManagerMixin):
    template_name = 'problem/data.html'

    def get_title(self):
        return _('Editing data for {0}').format(self.object.name)

    def get_content_title(self):
        return mark_safe(escape(_('Editing data for %s')) % (
            format_html('<a href="{1}">{0}</a>', self.object.name,
                        reverse('problem_detail', args=[self.object.code]))))

    def get_data_instance(self):
        try:
            return ProblemData.objects.get(problem=self.object)
        except ProblemData.DoesNotExist:
            return ProblemData(problem=self.object)

    def get_data_form(self, post=False):
        return ProblemDataForm(data=self.request.POST if post else None, prefix='problem-data',
                               files=self.request.FILES if post else None,
                               instance=self.get_data_instance())

    def get_case_formset(self, data, files, post=False, add_row=False):
        values = self.request.POST if post else None
        if add_row:
            values = values.copy()
            try:
                count = int(values['cases-TOTAL_FORMS'])
            except (KeyError, ValueError):
                count = -1
            if 0 <= count < self.row_budget and self.active_count(values, count) < self.case_limit:
                values['cases-TOTAL_FORMS'] = str(count + 1)
                values['cases-%d-type' % count] = 'C'
                values['cases-%d-order' % count] = str(count + 1)
        formset = ProblemCaseFormSet(
            data=values, prefix='cases', valid_files=files, check_files=not data.generator,
            queryset=ProblemTestCase.objects.filter(dataset=self.object).order_by('order'),
        )
        max_rows = min(self.row_budget, self.case_limit)
        if not post and 'add-case' in self.request.GET and formset.initial_form_count() < max_rows:
            formset.extra = 1
        return formset

    @staticmethod
    def active_count(values, count):
        return sum(not values.get('cases-%d-DELETE' % index) for index in range(count))

    @property
    def case_limit(self):
        if self.request.user.has_perm('judge.create_mass_testcases'):
            return ProblemCaseFormSet.absolute_max
        return min(ProblemCaseFormSet.absolute_max, settings.VNOJ_TESTCASE_HARD_LIMIT)

    @property
    def row_budget(self):
        # Multipart parsing runs before the view. Reserve room for management fields,
        # CSRF, the submitter and clearable files, even when every checkbox is selected.
        maximum = settings.DATA_UPLOAD_MAX_NUMBER_FIELDS
        if maximum is None:
            return ProblemCaseFormSet.absolute_max
        fields = ProblemDataForm.base_fields.values()
        # A file input with an empty filename and its clear checkbox both count.
        overhead = len(fields) + sum(isinstance(field, forms.FileField) for field in fields) + 4 + 2
        per_row = len(ProblemCaseForm.base_fields) + 2  # primary key and DELETE
        return max(0, min(ProblemCaseFormSet.absolute_max, (maximum - overhead) // per_row))

    def get_valid_files(self, data, post=False):
        if post and 'problem-data-zipfile-clear' in self.request.POST:
            return [], None

        if post and 'problem-data-zipfile' in self.request.FILES:
            archive = self.request.FILES['problem-data-zipfile']
            try:
                names = validate_zip_upload(archive, user_id=self.request.user.pk)
            except ValidationError as error:
                return [], error.messages[0]
        elif data.zipfile:
            names = get_zip_names(data.zipfile)
        else:
            return [], None
        files = [name for name in names if not name.endswith('/')]
        if not files:
            return [], _('The archive is empty or unreadable. Choose a new ZIP file or clear the archive.')
        return files, None

    def get_context_data(self, **kwargs):
        context = super(ProblemDataView, self).get_context_data(**kwargs)
        if 'data_form' not in context:
            context['data_form'] = self.get_data_form()
            valid_files, zip_error = self.get_valid_files(context['data_form'].instance)
            context['valid_files'] = valid_files
            context['data_form'].zip_error = zip_error
            context['cases_formset'] = self.get_case_formset(context['data_form'].instance, valid_files)
        context['valid_files'] = sorted(set(context['valid_files']))

        context['row_budget'] = self.row_budget
        context['field_limit'] = settings.DATA_UPLOAD_MAX_NUMBER_FIELDS
        context['testcase_limit'] = self.case_limit
        unlimited = self.request.user.has_perm('judge.create_mass_testcases')
        context['testcase_soft_limit'] = self.case_limit if unlimited else settings.VNOJ_TESTCASE_SOFT_LIMIT
        cases = context['cases_formset']
        count = cases.total_form_count()
        active = self.active_count(cases.data, count) if cases.is_bound else count
        context['can_add_case'] = count < self.row_budget and active < self.case_limit
        return context

    def check_valid(self, data_form, cases_formset):
        data_valid = data_form.is_valid()
        if not cases_formset.is_valid() or not data_valid:
            return False
        number_of_cases = cases_formset.total_form_count() - len(cases_formset.deleted_forms)
        if number_of_cases > self.case_limit:
            error = ValidationError(
                _('Too many testcases, number of testcases must not exceed %s') % self.case_limit,
                code='too_many_testcases',
            )
            cases_formset._non_form_errors.append(error.message)
            return False
        return True

    def post(self, request, *args, **kwargs):
        self.object = problem = self.get_object()
        data_form = self.get_data_form(post=True)
        valid_files, zip_error = self.get_valid_files(data_form.instance, post=True)
        data_form.zip_error = zip_error
        adding = 'add-case' in request.POST
        cases_formset = self.get_case_formset(data_form.instance, valid_files, post=True, add_row=adding)
        if not adding and self.check_valid(data_form, cases_formset):
            with transaction.atomic():
                data = data_form.save()
                for case in cases_formset.save(commit=False):
                    case.dataset_id = problem.id
                    case.save()
                for case in cases_formset.deleted_objects:
                    case.delete()
                ProblemDataCompiler.generate(problem, data, problem.cases.order_by('order'), valid_files)
            return HttpResponseRedirect(request.path)
        # Browsers never repopulate a file input. Suggestions must refer to the stored ZIP.
        if 'problem-data-zipfile' in request.FILES or 'problem-data-zipfile-clear' in request.POST:
            valid_files, _ = self.get_valid_files(self.get_data_instance())
        return self.render_to_response(self.get_context_data(
            data_form=data_form, cases_formset=cases_formset, valid_files=valid_files, adding=adding,
        ))

    put = post


@login_required
def problem_data_file(request, problem, path):
    object = get_object_or_404(Problem, code=problem)
    if not object.is_editable_by(request.user):
        raise Http404()

    problem_dir = problem_data_storage.path(problem)
    if os.path.commonpath((problem_data_storage.path(os.path.join(problem, path)), problem_dir)) != problem_dir:
        raise Http404()

    response = HttpResponse()

    internal_prefix = getattr(settings, 'DMOJ_PROBLEM_DATA_INTERNAL', '')
    if internal_prefix:
        url_path = '%s/%s/%s' % (internal_prefix, problem, path)
    else:
        url_path = None

    try:
        add_file_response(request, response, url_path, os.path.join(problem, path), problem_data_storage)
    except IOError:
        raise Http404()

    response['Content-Type'] = 'application/octet-stream'
    return response


@login_required
def problem_init_view(request, problem):
    problem = get_object_or_404(Problem, code=problem)
    if not problem.is_editable_by(request.user):
        raise Http404()

    try:
        with problem_data_storage.open(os.path.join(problem.code, 'init.yml'), 'rb') as f:
            data = utf8text(f.read())
    except IOError:
        raise Http404()

    return render(request, 'problem/yaml.html', {
        **source_listing(data, 'yaml'),
        'title': _('Generated init.yml for %s') % problem.name,
        'content_title': mark_safe(escape(_('Generated init.yml for %s')) % (
            format_html('<a href="{1}">{0}</a>', problem.name,
                        reverse('problem_detail', args=[problem.code])))),
    })
