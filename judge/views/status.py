from collections import defaultdict
from functools import partial

from django.shortcuts import render
from django.utils.translation import gettext as _
from packaging import version
from packaging.version import InvalidVersion

from judge.models import Judge, Language, RuntimeVersion
from judge.views.error import error403
from judge.views.stats import MAX_STATS_SPAN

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
        return error403(request)

    return render(request, 'status/oj-status.html', {
        'title': _('Statistics'),
        'max_span_days': MAX_STATS_SPAN.days,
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


def compare_version_list(x, y):
    if sorted(x.keys()) != sorted(y.keys()):
        return False
    for k in x.keys():
        if len(x[k]) != len(y[k]):
            return False
        for a, b in zip(x[k], y[k]):
            if a.name != b.name:
                return False
            if a.version != b.version:
                return False
    return True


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

    for runtime in RuntimeVersion.objects.filter(judge_id__in=judges.keys()).order_by('priority'):
        matrix[runtime.judge_id][runtime.language_id].append(runtime)

    for judge, data in matrix.items():
        name_tuple = judges[judge].rpartition('.')
        groups[name_tuple[0] or name_tuple[-1]].append((judges[judge], data))

    matrix = {}
    for group, data in groups.items():
        if len(data) == 1:
            judge, data = data[0]
            matrix[judge] = data
            continue

        ds = list(range(len(data)))
        size = [1] * len(data)
        for i, (p, x) in enumerate(data):
            if ds[i] != i:
                continue
            for j, (q, y) in enumerate(data):
                if i != j and compare_version_list(x, y):
                    ds[j] = i
                    size[i] += 1
                    size[j] = 0

        rep = max(range(len(data)), key=size.__getitem__)
        matrix[group] = data[rep][1]
        for i, (j, x) in enumerate(data):
            if ds[i] != rep:
                matrix[j] = x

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
        'title': _('Versions'),
        'judges': sorted(matrix.keys()),
        'languages': languages,
        'matrix': matrix,
    })
