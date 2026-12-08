import fnmatch
import json
import re

from celery import shared_task
from django.conf import settings
from django.utils.translation import gettext as _

from judge.models import Comment, Problem, Submission
from judge.utils.celery import Progress
from judge.utils.file_cache import export_archive, export_filename, export_rows, write_submission
from judge.utils.raw_sql import use_straight_join
from judge.utils.unicode import utf8bytes

__all__ = ('prepare_user_data',)
rewildcard = re.compile(r'\*+')


def apply_submission_filter(queryset, options):
    if not options['submission_download']:
        return queryset.none()

    use_straight_join(queryset)

    if options['submission_results']:
        queryset = queryset.filter(result__in=options['submission_results'])

    # Compress wildcards to avoid exponential complexity on certain glob patterns before Python 3.9.
    # For details, see <https://bugs.python.org/issue40480>.
    problem_glob = rewildcard.sub('*', options['submission_problem_glob'])
    if problem_glob != '*':
        queryset = queryset.filter(
            problem__in=Problem.objects.filter(code__regex=fnmatch.translate(problem_glob)),
        )

    return queryset.order_by('pk')


def apply_comment_filter(queryset, options):
    if not options['comment_download']:
        return queryset.none()
    return queryset.order_by('pk')


@shared_task(bind=True)
def prepare_user_data(self, profile_id, options):
    options = json.loads(options)
    with Progress(self, 2, stage=_('Applying filters')) as p:
        # Force an update so that we get a progress bar.
        p.done = 0
        submissions = apply_submission_filter(
            Submission.objects.select_related('problem', 'language', 'source', 'user').filter(user_id=profile_id),
            options,
        )
        p.did(1)
        comments = apply_comment_filter(Comment.objects.filter(author_id=profile_id), options)
        p.did(1)

    with export_archive(settings.DMOJ_USER_DATA_CACHE, export_filename('user', profile_id)) as data_file:
        submission_count = submissions.count()
        if submission_count:
            submission_info = {}
            with Progress(self, submission_count, stage=_('Preparing your submission data')) as p:
                prepared = 0
                interval = max(submission_count // 10, 1)
                for submission in export_rows(submissions):
                    submission_info[submission.id] = {
                        'problem': submission.problem.code,
                        'date': submission.date.isoformat(),
                        'time': submission.time,
                        'memory': submission.memory,
                        'language': submission.language.key,
                        'status': submission.status,
                        'result': submission.result,
                        'case_points': submission.case_points,
                        'case_total': submission.case_total,
                    }
                    write_submission(
                        data_file, f'submissions/{submission.id}.{submission.language.extension}',
                        submission.source.source, submission.language.file_only, submission.problem.code,
                        submission.user.user_id,
                    )

                    prepared += 1
                    if prepared % interval == 0:
                        p.done = prepared

                with data_file.open('submissions/info.json', 'w') as f:
                    f.write(utf8bytes(json.dumps(submission_info, sort_keys=True, indent=4)))

        comment_count = comments.count()
        if comment_count:
            comment_info = {}
            related_object = {
                'b': 'blog post',
                'c': 'contest',
                'p': 'problem',
                's': 'problem editorial',
                't': 'tag problem',
            }
            with Progress(self, comment_count, stage=_('Preparing your comment data')) as p:
                prepared = 0
                interval = max(comment_count // 10, 1)
                for comment in export_rows(comments):
                    comment_info[comment.id] = {
                        'date': comment.time.isoformat(),
                        'related_object': related_object.get(comment.page[:1], 'unknown'),
                        'page': comment.page[2:],
                        'score': comment.score,
                    }
                    with data_file.open('comments/%s.txt' % comment.id, 'w') as f:
                        f.write(utf8bytes(comment.body))

                    prepared += 1
                    if prepared % interval == 0:
                        p.done = prepared

                with data_file.open('comments/info.json', 'w') as f:
                    f.write(utf8bytes(json.dumps(comment_info, sort_keys=True, indent=4)))

    return submission_count + comment_count
