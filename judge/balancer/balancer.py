import hmac
import logging
import threading
from collections import deque
from functools import partial
from threading import RLock

from django.conf import settings

from judge.balancer.bridge_handler import BridgeHandler
from judge.balancer.judge_handler import JudgeHandler
from judge.bridge.server import Server


logger = logging.getLogger('judge.balancer')


class JudgeBalancer:
    def __init__(self, config):
        self.executors = {}
        self.config = config
        self.judges = set()
        self.queue = deque()
        self.lock = RLock()
        self.judge_to_submission = {}
        self.submission_to_judge = {}

        self.judge_server = Server(
            settings.BALANCER_JUDGE_ADDRESS,
            partial(JudgeHandler, balancer=self),
        )

        self.bridges = []
        for bridge in config['bridges']:
            bridge_id = len(self.bridges)
            self.bridges.append(BridgeHandler(balancer=self, bridge_id=bridge_id, **bridge))

    def run(self):
        threading.Thread(target=self.judge_server.serve_forever, daemon=True).start()
        for bridge in self.bridges:
            bridge.listen()

    def shutdown(self):
        self.judge_server.shutdown()
        for bridge in self.bridges:
            bridge.shutdown()

    def get_paired_bridge(self, judge_name):
        with self.lock:
            pair = self.judge_to_submission.get(judge_name)
            return pair[0] if pair is not None else None

    def reset_bridge(self, bridge_id):
        if bridge_id is None:
            return
        with self.lock:
            keys_to_remove = [key for key in self.submission_to_judge if key[0] == bridge_id]
            for key in keys_to_remove:
                judge = self.submission_to_judge.pop(key)
                if self.judge_to_submission.get(judge.name) == key:
                    del self.judge_to_submission[judge.name]

    def _try_judge(self):
        to_submit = []
        with self.lock:
            available = [judge for judge in self.judges if not judge.working]
            while available and self.queue:
                judge = available.pop()
                bridge_id, packet = self.queue.popleft()
                sub_id = packet['submission-id']
                key = (bridge_id, sub_id)
                self.judge_to_submission[judge.name] = key
                self.submission_to_judge[key] = judge

                packet['storage-namespace'] = self.config['bridges'][bridge_id].get('storage_namespace')
                judge.current_submission_id = sub_id
                to_submit.append((judge, key, packet))

        for judge, key, packet in to_submit:
            try:
                judge.submit(packet)
            except Exception:
                logger.exception('Failed to dispatch submission %s to %s', key, judge.name)
                with self.lock:
                    if self.submission_to_judge.get(key) is judge:
                        del self.submission_to_judge[key]
                    if self.judge_to_submission.get(judge.name) == key:
                        del self.judge_to_submission[judge.name]
                    judge.current_submission_id = None

    def free_judge(self, judge):
        with self.lock:
            key = self.judge_to_submission.pop(judge.name, None)
            if key is not None and self.submission_to_judge.get(key) is judge:
                del self.submission_to_judge[key]

        self._try_judge()

    def authenticate_judge(self, judge_id, key, client_address):
        judge_config = ([judge for judge in self.config['judges'] if judge['id'] == judge_id] or [None])[0]
        if judge_config is None:
            return False

        expected_key = judge_config.get('key')
        if not isinstance(expected_key, str) or not isinstance(key, str):
            return False

        if not hmac.compare_digest(expected_key, key):
            logger.warning('Judge authentication failure: %s', client_address)
            return False

        return True

    def register_judge(self, judge):
        with self.lock:
            # Disconnect all judges with the same name, see <https://github.com/DMOJ/online-judge/issues/828>
            self.disconnect(judge.name, force=True)
            self.judges.add(judge)
            self._try_judge()

    def disconnect(self, judge_id, force=False):
        with self.lock:
            for judge in list(self.judges):
                if judge.name == judge_id:
                    judge.disconnect(force=force)

    def remove_judge(self, judge):
        with self.lock:
            key = self.judge_to_submission.pop(judge.name, None)
            if key is not None and self.submission_to_judge.get(key) is judge:
                del self.submission_to_judge[key]
            self.judges.discard(judge)

    def set_runtime_versions(self, executors):
        with self.lock:
            self.executors = executors
            bridges = list(self.bridges)
        for bridge in bridges:
            bridge.executors_packet(executors)

    def get_runtime_versions(self):
        with self.lock:
            return self.executors

    def queue_submission(self, bridge_id: int, packet: dict):
        with self.lock:
            self.queue.append((bridge_id, packet))
        self._try_judge()

    def abort_submission(self, bridge_id, submission_id=None):
        with self.lock:
            if submission_id is not None:
                judge = self.submission_to_judge.get((bridge_id, submission_id))
                judges_to_abort = [judge] if judge is not None else []
            else:
                judges_to_abort = [
                    judge for (bid, _), judge in self.submission_to_judge.items()
                    if bid == bridge_id
                ]
        for judge in judges_to_abort:
            try:
                judge.abort()
            except Exception:
                logger.exception('Failed to abort submission on judge %s', judge.name)

    def forward_packet_to_bridge(self, judge_name, packet: dict):
        with self.lock:
            pair = self.judge_to_submission.get(judge_name)
            bridge = self.bridges[pair[0]] if pair is not None else None
        if bridge is not None:
            bridge.send_packet(packet)
