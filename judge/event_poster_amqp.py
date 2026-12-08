import json
import logging
import threading
from time import time

import pika
from django.conf import settings
from pika.exceptions import AMQPError

__all__ = ['EventPoster', 'post', 'last']
logger = logging.getLogger('judge.event_poster')


class EventPoster(object):
    def __init__(self):
        self._conn = None
        self._chan = None
        self._connect()
        self._exchange = settings.EVENT_DAEMON_AMQP_EXCHANGE

    def close(self):
        conn = getattr(self, '_conn', None)
        self._conn = None
        self._chan = None
        if conn is not None:
            try:
                if not conn.is_closed:
                    conn.close()
            except Exception:
                pass

    def _connect(self):
        self.close()
        self._conn = pika.BlockingConnection(pika.URLParameters(settings.EVENT_DAEMON_AMQP))
        try:
            self._chan = self._conn.channel()
        except Exception:
            self.close()
            raise

    def post(self, channel, message, tries=0):
        try:
            id = int(time() * 1000000)
            self._chan.basic_publish(self._exchange, '',
                                     json.dumps({'id': id, 'channel': channel, 'message': message}))
            return id
        except (AMQPError, OSError):
            if tries >= 1:
                raise
            self._connect()
            return self.post(channel, message, tries + 1)


_local = threading.local()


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
    except (AMQPError, OSError):
        logger.exception('Failed to publish AMQP event to channel %s', channel)
        _discard_poster()
    return 0


def last():
    return int(time() * 1000000)
