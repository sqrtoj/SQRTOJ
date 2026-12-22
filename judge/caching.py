from django.core.cache import cache

# Booklet anchors and links back to the editor belong only to their respective views.
STATEMENT_FRAGMENTS = {
    'problem': 'problem_statement_v3',
    'editor': 'editor_statement_v3',
    'booklet': 'booklet_statement_v3',
}


def finished_submission(sub):
    keys = ['user_complete:%d' % sub.user_id, 'user_attempted:%s' % sub.user_id]
    if hasattr(sub, 'contest'):
        participation = sub.contest.participation
        keys += ['contest_complete:%d' % participation.id]
        keys += ['contest_attempted:%d' % participation.id]
    cache.delete_many(keys)
