from operator import attrgetter

from django.db.models import Q

_UNSET = object()


def ranker(iterable, key=attrgetter('points'), rank=0):
    delta = 1
    last = _UNSET
    for item in iterable:
        new = key(item)
        if new != last:
            rank += delta
            delta = 0
        delta += 1
        yield rank, item
        last = new


def rank_page(profiles, users, order, offset):
    """Keep ties that started before this page in the same, scoped ranking."""
    field = order.lstrip('-')
    earlier_ties = 0
    if offset and users:
        first = users[0]
        earlier_ties = profiles.filter(pk__lt=first.pk, **{field: getattr(first, field)}).count()
    for rank, profile in ranker(users, key=attrgetter(field), rank=offset):
        yield (rank - earlier_ties if rank == offset + 1 else rank), profile


def profile_page(profiles, user, order, page_size):
    """Match MySQL's nullable scores and ascending profile IDs within a tie."""
    field = order.lstrip('-')
    score = getattr(user, field)
    descending = order.startswith('-')
    if score is None:
        before = Q(**{field + '__isnull': False}) if descending else Q(pk__in=[])
    elif descending:
        before = Q(**{field + '__gt': score})
    else:
        before = Q(**{field + '__lt': score}) | Q(**{field + '__isnull': True})
    earlier_tie = Q(pk__lt=user.pk, **{field: score})
    return profiles.filter(before | earlier_tie).count() // page_size + 1
