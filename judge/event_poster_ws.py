import json
import logging
import threading

from django.conf import settings
from websocket import WebSocketException, create_connection

__all__ = ['EventPostingError', 'EventPoster', 'post', 'last']
_local = threading.local()
logger = logging.getLogger('judge.event_poster')


class EventPostingError(RuntimeError):
    pass


class EventPoster(object):
    def __init__(self):
        self._conn = None
        self._connect()

    def close(self):
        conn = getattr(self, '_conn', None)
        if conn is not None:
            self._conn = None
            try:
                conn.close()
            except Exception:
                pass

    def _connect(self):
        self.close()
        timeout = getattr(settings, 'EVENT_DAEMON_TIMEOUT', 2)
        self._conn = create_connection(settings.EVENT_DAEMON_POST, timeout=timeout)
        try:
            if settings.EVENT_DAEMON_KEY is not None:
                self._conn.send(json.dumps({'command': 'auth', 'key': settings.EVENT_DAEMON_KEY}))
                resp = json.loads(self._conn.recv())
                if resp.get('status') == 'error':
                    raise EventPostingError(resp.get('code', 'auth-error'))
        except Exception:
            self.close()
            raise

    def post(self, channel, message, tries=0):
        try:
            self._conn.send(json.dumps({'command': 'post', 'channel': channel, 'message': message}))
            resp = json.loads(self._conn.recv())
            if resp['status'] == 'error':
                raise EventPostingError(resp['code'])
            else:
                return resp['id']
        except (WebSocketException, OSError):
            if tries >= 1:
                raise
            self._connect()
            return self.post(channel, message, tries + 1)

    def last(self, tries=0):
        try:
            self._conn.send('{"command": "last-msg"}')
            resp = json.loads(self._conn.recv())
            if resp['status'] == 'error':
                raise EventPostingError(resp['code'])
            else:
                return resp['id']
        except (WebSocketException, OSError):
            if tries >= 1:
                raise
            self._connect()
            return self.last(tries + 1)


def _get_poster():
    if 'poster' not in _local.__dict__:
        _local.poster = EventPoster()
    return _local.poster


def _discard_poster():
    poster = getattr(_local, 'poster', None)
    if poster is not None:
        poster.close()
        try:
            del _local.poster
        except AttributeError:
            pass


def post(channel, message):
    try:
        return _get_poster().post(channel, message)
    except (EventPostingError, ValueError, KeyError, OSError, WebSocketException):
        logger.exception('Failed to post event to channel %s', channel)
        _discard_poster()
    return 0


def last():
    try:
        return _get_poster().last()
    except (EventPostingError, ValueError, KeyError, OSError, WebSocketException):
        logger.exception('Failed to fetch last event id')
        _discard_poster()
    return 0
