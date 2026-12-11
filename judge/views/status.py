from collections import defaultdict
from functools import partial

from django.http import HttpResponseForbidden
from django.shortcuts import render
from django.utils.translation import gettext as _
from packaging import version
from packaging.version import InvalidVersion

from judge.models import Judge, Language, RuntimeVersion

__all__ = ['status_all', 'status_table']


def get_judges(request):
    if request.user.is_superuser or request.user.is_staff:
        return True, Judge.objects.order_by('-online', 'name')
    else:
        return False, Judge.objects.filter(online=True)


def status_all(request):
    see_all, judges = get_judges(request)
    return render(request, 'status/judge-status.html', {
        'title': _('Status'),
        'judges': judges,
        'runtime_version_data': Judge.runtime_versions(),
        'see_all_judges': see_all,
    })


def status_oj(request):
    if not request.user.is_superuser:
        return HttpResponseForbidden(_('You must be admin to view this content.'), content_type='text/plain')

    return render(request, 'status/oj-status.html', {
        'title': _('OJ Status'),
    })


def status_table(request):
    see_all, judges = get_judges(request)
    return render(request, 'status/judge-status-table.html', {
        'judges': judges,
        'runtime_version_data': Judge.runtime_versions(),
        'see_all_judges': see_all,
    })


class LatestList(list):
    __slots__ = ('versions', 'is_latest')


def group_runtime_columns(groups, judge_names):
    columns = {}
    for group, members in groups.items():
        if len(members) == 1:
            name, data = members[0]
            columns[name] = data
            continue

        by_version = defaultdict(list)
        for name, data in sorted(members):
            signature = tuple(
                (language, tuple((runtime.name, runtime.version) for runtime in versions))
                for language, versions in sorted(data.items())
            )
            by_version[signature].append((name, data))

        # A real judge can have the same name as a group, including a nested group.
        majority = max(by_version.values(), key=len)
        label, versions = majority[0]
        if group not in judge_names or any(name == group for name, _ in majority):
            label = group
        columns[label] = versions
        for members_with_version in by_version.values():
            if members_with_version is not majority:
                columns.update(members_with_version)
    return columns


def version_matrix(request):
    def version_key(raw):
        text = (raw or '').strip()
        if not text:
            return (0, '')
        try:
            return (2, version.parse(text))
        except InvalidVersion:
            return (1, text.casefold())

    matrix = defaultdict(partial(defaultdict, LatestList))
    latest = defaultdict(list)
    groups = defaultdict(list)

    judges = {judge.id: judge.name for judge in Judge.objects.filter(online=True)}
    languages = Language.objects.filter(judges__online=True).distinct()

    for runtime in RuntimeVersion.objects.filter(judge_id__in=judges.keys()).order_by('priority', 'pk'):
        matrix[runtime.judge_id][runtime.language_id].append(runtime)

    for judge, data in matrix.items():
        name_tuple = judges[judge].rpartition('.')
        groups[name_tuple[0] or name_tuple[-1]].append((judges[judge], data))

    matrix = group_runtime_columns(groups, set(judges.values()))

    for data in matrix.values():
        for language, versions in data.items():
            versions.versions = [version_key(runtime.version) for runtime in versions]
            if versions.versions > latest[language]:
                latest[language] = versions.versions

    for data in matrix.values():
        for language, versions in data.items():
            versions.is_latest = versions.versions == latest[language]

    languages = sorted(languages, key=lambda lang: (lang.name or '').casefold())
    return render(request, 'status/versions.html', {
        'title': _('Version'),
        'judges': sorted(matrix.keys()),
        'languages': languages,
        'matrix': matrix,
    })
