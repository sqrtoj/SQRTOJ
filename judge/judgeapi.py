import json
import logging
import socket
import struct
import zlib

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from judge import event_poster as event
from judge.judge_priority import BATCH_REJUDGE_PRIORITY, CONTEST_SUBMISSION_PRIORITY, DEFAULT_PRIORITY, REJUDGE_PRIORITY

logger = logging.getLogger('judge.judgeapi')
size_pack = struct.Struct('!I')


def _post_update_submission(submission, done=False):
    if submission.problem.is_public:
        event.post('submissions', {'type': 'done-submission' if done else 'update-submission',
                                   'id': submission.id,
                                   'contest': submission.contest_object_id,
                                   'user': submission.user_id, 'problem': submission.problem_id,
                                   'status': submission.status, 'language': submission.language.key,
                                   'organizations':
                                   [x[0] for x in submission.user.organizations.get_queryset().values_list('id')],
                                   })


def judge_request(packet, reply=True):
    address = settings.BRIDGED_DJANGO_CONNECT or settings.BRIDGED_DJANGO_ADDRESS[0]
    with socket.create_connection(address, timeout=10) as sock:
        output = json.dumps(packet, separators=(',', ':'))
        output = zlib.compress(output.encode('utf-8'))
        with sock.makefile('wb') as writer:
            writer.write(size_pack.pack(len(output)))
            writer.write(output)

        if reply:
            with sock.makefile('rb', -1) as reader:
                header = reader.read(size_pack.size)
                if len(header) < size_pack.size:
                    raise ValueError('Judge did not respond')
                length = size_pack.unpack(header)[0]
                payload = reader.read(length)
                if len(payload) < length:
                    raise ValueError('Judge did not respond')

            return json.loads(zlib.decompress(payload).decode('utf-8'))


def _notify_pending(contest):
    from django.contrib.auth.models import AnonymousUser

    viewer = AnonymousUser()
    if contest.ended or not contest.is_accessible_by(viewer) or not contest.can_see_full_submission_list(viewer):
        return
    # Never publish a handle or verdict, or refresh a board for a rolled-back submission.
    transaction.on_commit(lambda: event.post('contest_%s' % contest.id_secret, {'type': 'update'}))


def judge_submission(submission, rejudge=False, batch_rejudge=False, judge_id=None):
    from .models import ContestSubmission, Submission, SubmissionTestCase

    updates = {'time': None, 'memory': None, 'points': None, 'result': None, 'case_points': 0, 'case_total': 0,
               'error': None, 'rejudged_date': timezone.now() if rejudge or batch_rejudge else None, 'status': 'QU'}
    try:
        # This is set proactively; it might get unset in judgecallback's on_grading_begin if the problem doesn't
        # actually have pretests stored on the judge.
        updates['is_pretested'] = all(ContestSubmission.objects.filter(submission=submission)
                                      .values_list('problem__contest__run_pretests_only', 'problem__is_pretested')[0])
    except IndexError:
        priority = DEFAULT_PRIORITY
    else:
        priority = CONTEST_SUBMISSION_PRIORITY

    # This should prevent double rejudge issues by permitting only the judging of
    # QU (which is the initial state) and D (which is the final state).
    # Even though the bridge will not queue a submission already being judged,
    # we will destroy the current state by deleting all SubmissionTestCase objects.
    # However, we can't drop the old state immediately before a submission is set for judging,
    # as that would prevent people from knowing a submission is being scheduled for rejudging.
    # It is worth noting that this mechanism does not prevent a new rejudge from being scheduled
    # while already queued, but that does not lead to data corruption.
    if not Submission.objects.filter(id=submission.id).exclude(status__in=('P', 'G')).update(**updates):
        return False

    submission.status = 'QU'
    SubmissionTestCase.objects.filter(submission_id=submission.id).delete()

    banned_judges = []
    live_contest = None
    if hasattr(submission, 'contest'):
        # This is not an actual contest, this is a ContestSubmission
        contest = submission.contest
        # ContestParticipation
        participation = contest.participation
        if participation.live or participation.spectate:
            banned_judges = list(participation.contest.banned_judges.values_list('name', flat=True))
        if participation.live:
            live_contest = participation.contest

    try:
        response = judge_request({
            'name': 'submission-request',
            'submission-id': submission.id,
            'problem-id': submission.problem.code,
            'language': submission.language.key,
            'source': submission.source.source,
            'judge-id': judge_id,
            'banned-judges': banned_judges,
            'priority': BATCH_REJUDGE_PRIORITY if batch_rejudge else (REJUDGE_PRIORITY if rejudge else priority),
        })
    except Exception:
        logger.exception('Failed to send request to judge')
        Submission.objects.filter(id=submission.id).update(status='IE', result='IE')
        submission.status = 'IE'
        success = False
    else:
        if response.get('name') != 'submission-received' or response.get('submission-id') != submission.id:
            Submission.objects.filter(id=submission.id).update(status='IE', result='IE')
            submission.status = 'IE'
            success = False
        else:
            submission.status = 'QU'
            success = True
        _post_update_submission(submission, done=not success)
        if success and not batch_rejudge and live_contest:
            _notify_pending(live_contest)
    return success


def disconnect_judge(judge, force=False):
    judge_request({'name': 'disconnect-judge', 'judge-id': judge.name, 'force': force}, reply=False)


def update_disable_judge(judge):
    judge_request({'name': 'disable-judge', 'judge-id': judge.name, 'is-disabled': judge.is_disabled})


def abort_submission(submission):
    from .models import Submission
    # We only want to try to abort a submission if it's still grading, otherwise this can lead to fully graded
    # submissions marked as aborted.
    if submission.status == 'D':
        return
    response = judge_request({'name': 'terminate-submission', 'submission-id': submission.id})
    # This defaults to true, so that in the case the JudgeList fails to remove the submission from the queue,
    # and returns a bad-request, the submission is not falsely shown as "Aborted" when it will still be judged.
    if not response.get('judge-aborted', True):
        Submission.objects.filter(id=submission.id).update(status='AB', result='AB', points=0)
        submission.status = 'AB'
        event.post('sub_%s' % Submission.get_id_secret(submission.id), {'type': 'aborted'})
        _post_update_submission(submission, done=True)
