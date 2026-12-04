"""Standalone polling entry point for a scoped Stage A worker process."""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from random import uniform
from threading import Event, Thread
from time import sleep
from uuid import uuid4

from .fakes import FakeProvider, LostResponse, ProviderFailed, Reply, Request, Role, synthetic_output
from .isolation import Endpoint
from .state import AttemptStatus, Conflict, SCHEDULABLE
from .store import WorkerStore


class Worker:
    def __init__(self, store: WorkerStore, provider: FakeProvider, *, heartbeat_seconds=10):
        if type(provider) is not FakeProvider:
            raise TypeError("Stage A only accepts its deterministic fake provider")
        if not 0 < heartbeat_seconds * 1000 < store.lease_ms:
            raise ValueError("Heartbeat must be shorter than the lease")
        self.store = store
        self.provider = provider
        self.worker_id = uuid4()
        self.heartbeat_seconds = heartbeat_seconds

    def execute(self, lease, step_id):
        try:
            work = self.store.reserve(lease, step_id)
            if work is None:
                return
            if work.role == Role.RENDERER:
                self.store.finish(lease, work, reply=Reply(synthetic_output(work.role, work.subtask,
                                                                            work.phase, work.fixture), None))
                return
            self.store.intent(lease, work)
        except Conflict:
            return

        try:
            reply = self.provider.invoke(Request(work.gateway_id, work.role, work.phase, work.subtask, work.fixture))
        except ProviderFailed:
            self._record_failure(lease, work, AttemptStatus.PROVIDER_FAILED)
            return
        except LostResponse:
            self._record_failure(lease, work, AttemptStatus.AMBIGUOUS)
            return
        try:
            self.store.finish(lease, work, reply=reply)
        except Conflict:
            # A timer or a replacement may still need to record the ambiguous attempt.
            self.store.sweep()
            self.store.reconcile(work, reply.tokens)

    def _record_failure(self, lease, work, status):
        try:
            self.store.finish(lease, work, failure=status)
        except Conflict:
            self.store.sweep()

    def _heartbeat(self, lease, done, lost):
        while not done.wait(self.heartbeat_seconds):
            try:
                self.store.heartbeat(lease)
            except Exception:
                lost.set()
                return

    def run_once(self):
        self.store.sweep()
        lease = self.store.claim(self.worker_id)
        if lease is None:
            return None
        done, lost = Event(), Event()
        heartbeat = Thread(target=self._heartbeat, args=(lease, done, lost), daemon=True)
        heartbeat.start()
        try:
            self.store.recover(lease)
            with ThreadPoolExecutor(max_workers=2) as pool:
                while not lost.is_set() and self.store.read(lease.run_id)["state"] in SCHEDULABLE:
                    if self.store.advance(lease):
                        continue
                    ready = self.store.available(lease)[:2]
                    if not ready:
                        break
                    list(pool.map(lambda step_id: self.execute(lease, step_id), ready))
        except Conflict:
            pass
        finally:
            done.set()
            heartbeat.join()
        self.store.sweep()
        return lease.run_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    # The disposable harness supplies only the worker endpoint via stdin.
    worker = Worker(WorkerStore(Endpoint(**json.load(sys.stdin))), FakeProvider())
    if args.once:
        claimed = worker.run_once()
        print(json.dumps({"claimed": str(claimed) if claimed else None, "fake_calls": sum(worker.provider.calls.values())}))
        return
    while True:
        if worker.run_once() is None:
            sleep(1 + uniform(0, 0.25))


if __name__ == "__main__":
    main()
