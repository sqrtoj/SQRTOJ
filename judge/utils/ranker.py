from operator import attrgetter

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
