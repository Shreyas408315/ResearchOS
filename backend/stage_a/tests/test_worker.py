import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from threading import Barrier
from time import monotonic, sleep
from uuid import uuid4

import psycopg
import pytest

from stage_a.fakes import FakeProvider, Fixture, Reply, Request, Role
from stage_a.isolation import IsolationError, clean_environment
from stage_a.state import AttemptStatus, Conflict
from stage_a.store import OwnerCommands, WorkerStore
from stage_a.worker import Worker


@pytest.fixture
def scoped(lab):
    admin, peers = lab
    with admin.connect() as conn:
        conn.execute("TRUNCATE stage_a.runs CASCADE")
    return admin, OwnerCommands(peers[0]["owner"]), WorkerStore(peers[0]["worker"])


def reach_analyst(owner, store, fixture=Fixture()):
    run_id = owner.create("create", fixture)
    worker = Worker(store, FakeProvider())
    lease = store.claim(worker.worker_id)
    assert lease.run_id == run_id
    assert store.advance(lease) and store.advance(lease)
    worker.execute(lease, store.available(lease)[0])
    assert store.advance(lease) and store.advance(lease)
    assert owner.read(run_id)["state"] == "running"
    return run_id, worker, lease


def expire_lease(admin, run_id):
    with admin.connect() as conn:
        assert conn.execute("""UPDATE stage_a.runs SET lease_until=clock_timestamp()-interval '1 second'
                              WHERE run_id=%s AND lease_owner IS NOT NULL""", (run_id,)).rowcount == 1


def request(work):
    return Request(work.gateway_id, work.role, work.phase, work.subtask, work.fixture)


def wait_for(predicate, timeout=4):
    deadline = monotonic() + timeout
    while not predicate():
        if monotonic() >= deadline:
            raise AssertionError("Timed out waiting for isolated test condition")
        sleep(0.01)


def test_complete_through_separate_worker_process(scoped):
    _, owner, store = scoped
    run_id = owner.create("create", Fixture(followup=True, finding="conflicting"))
    child = subprocess.run([sys.executable, "-B", "-m", "stage_a.worker", "--once"],
                           input=json.dumps(asdict(store.endpoint)), env=clean_environment(),
                           capture_output=True, encoding="utf-8", timeout=30)
    assert child.returncode == 0, child.stderr
    result = json.loads(child.stdout)
    assert result == {"claimed": str(run_id), "fake_calls": 8}
    final = owner.read(run_id)
    assert final["state"] == "completed" and final["result_kind"] == "conflicting"
    history = owner.inspect(run_id)
    assert [row["seq"] for row in history["events"]] == list(range(1, final["event_seq"] + 1))
    assert "REVISION_REQUESTED" in {event["event"] for event in history["events"]}
    render = next(step for step in history["steps"] if step["role"] == "renderer")
    assert render["checkpoint"] == {"validated": True}
    assert all(row["estimated_cost"] is None and row["status"] == "settled" for row in history["reservations"])
    with pytest.raises(Conflict):
        owner.cancel(run_id, key="too-late", expected=final["version"])


def test_create_and_owner_commands_are_idempotent(scoped):
    _, owner, store = scoped
    fixture = Fixture(scope_required=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        created = list(pool.map(lambda _: owner.create("one", fixture), range(2)))
    assert created[0] == created[1]
    run_id = created[0]
    with pytest.raises(Conflict, match="create_key_conflict"):
        owner.create("one", Fixture(subquestions=3))
    worker = Worker(store, FakeProvider())
    worker.run_once()
    row = owner.read(run_id)
    assert row["state"] == "awaiting_scope_approval" and row["active_since"] is None
    with pytest.raises(Conflict, match="challenge_mismatch"):
        owner.decide_scope(run_id, key="wrong", expected=row["version"], challenge="bad", approve=True)
    kwargs = dict(key="approve", expected=row["version"], challenge=row["challenge"], approve=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        accepted = list(pool.map(lambda _: owner.decide_scope(run_id, **kwargs), range(2)))
    assert accepted[0] == accepted[1]
    with pytest.raises(Conflict, match="command_key_conflict"):
        owner.decide_scope(run_id, **{**kwargs, "challenge": "different"})
    assert [event["event"] for event in owner.events(run_id)].count("SCOPE_APPROVED") == 1
    worker.run_once()
    assert owner.read(run_id)["state"] == "completed"


def test_two_workers_race_and_independent_runs_progress(scoped):
    admin, owner, store = scoped
    first = owner.create("first", Fixture())
    gate = Barrier(2)
    def race(_):
        gate.wait(timeout=5)
        return store.claim(uuid4())
    with ThreadPoolExecutor(max_workers=2) as pool:
        leases = list(pool.map(race, range(2)))
    assert len([lease for lease in leases if lease]) == 1
    chosen = next(lease for lease in leases if lease)
    store.advance(chosen)
    store.advance(chosen)
    stale = store.reserve(chosen, store.available(chosen)[0])
    store.heartbeat(chosen)
    second = owner.create("second", Fixture())
    assert Worker(store, FakeProvider()).run_once() == second
    assert owner.read(second)["state"] == "completed" and owner.read(first)["state"] == "planning"
    expire_lease(admin, first)
    replacement = store.claim(uuid4())
    assert replacement.run_id == first and replacement.fence > chosen.fence
    with pytest.raises(Conflict, match="stale_lease"):
        store.heartbeat(chosen)
    with pytest.raises(Conflict, match="stale_lease"):
        store.intent(chosen, stale)
    store.recover(replacement)
    assert owner.inspect(first)["attempts"][0]["status"] == "abandoned"
    reply = Reply({"subquestions": 2, "scope_required": False}, 7)
    with pytest.raises(Conflict, match="stale_lease"):
        store.finish(chosen, stale, reply=reply)
    with pytest.raises(Conflict, match="stale_lease"):
        store.advance(chosen)


CRASH_SCRIPT = r"""
import json, os, sys
from threading import Thread
from time import monotonic, sleep
from stage_a.fakes import FakeProvider, Request
from stage_a.isolation import Endpoint
from stage_a.store import WorkerStore
from stage_a.worker import Worker
payload=json.load(sys.stdin)
mode=payload["mode"]
store=WorkerStore(Endpoint(**payload["endpoint"]))
fake=FakeProvider()
worker=Worker(store,fake)
lease=store.claim(worker.worker_id)
assert store.advance(lease) and store.advance(lease)
worker.execute(lease,store.available(lease)[0])
assert store.advance(lease) and store.advance(lease)
work=None
if mode != "before_reserve":
    work=store.reserve(lease,store.available(lease)[0])
if mode not in {"before_reserve","after_reserve"}:
    store.intent(lease,work)
    request=Request(work.gateway_id,work.role,work.phase,work.subtask,work.fixture)
    if mode=="during":
        fake.delay=5
        Thread(target=fake.invoke,args=(request,),daemon=True).start()
        deadline=monotonic()+2
        while not fake.calls.get(work.gateway_id) and monotonic()<deadline:
            sleep(0.005)
        assert fake.calls.get(work.gateway_id)==1
    elif mode in {"after_response","after_checkpoint"}:
        reply=fake.invoke(request)
        if mode=="after_checkpoint":
            store.finish(lease,work,reply=reply)
print(json.dumps({"run":str(lease.run_id), "fence":lease.fence, "calls":sum(fake.calls.values()),
                  "attempt":str(work.attempt_id) if work else None,
                  "gateway":str(work.gateway_id) if work else None}),flush=True)
os._exit(79)
"""


@pytest.mark.parametrize(("boundary", "calls_before", "old_status", "calls_after"), [
    ("before_reserve", 1, None, 4),
    ("after_reserve", 1, "abandoned", 4),
    ("after_intent", 1, "ambiguous", 3),
    ("during", 2, "ambiguous", 3),
    ("after_response", 2, "ambiguous", 3),
    ("after_checkpoint", 2, "succeeded", 3),
])
def test_process_crash_boundaries(scoped, boundary, calls_before, old_status, calls_after):
    admin, owner, store = scoped
    run_id = owner.create("crash", Fixture())
    child = subprocess.run([sys.executable, "-B", "-c", CRASH_SCRIPT],
                           input=json.dumps({"mode": boundary, "endpoint": asdict(store.endpoint)}),
                           env=clean_environment(), capture_output=True, encoding="utf-8", timeout=30)
    assert child.returncode == 79, child.stderr
    crashed = json.loads(child.stdout)
    assert crashed["run"] == str(run_id) and crashed["calls"] == calls_before
    expire_lease(admin, run_id)
    fake = FakeProvider()
    replacement = Worker(store, fake)
    replacement.run_once()
    snapshot = owner.read(run_id)
    assert snapshot["fence"] > crashed["fence"]
    if old_status == "ambiguous":
        assert snapshot["state"] == "awaiting_continuation" and sum(fake.calls.values()) == 0
        before = owner.inspect(run_id)
        reservation = next(row for row in before["reservations"] if str(row["attempt_id"]) == crashed["attempt"])
        assert reservation["status"] == "in_doubt" and reservation["observed_tokens"] is None
        decision = dict(expected=snapshot["version"], key="continue", challenge=snapshot["challenge"])
        ack = owner.continue_without_step(run_id, **decision)
        assert ack["state"] == "running"
        assert owner.continue_without_step(run_id, **decision) == ack
        replacement.run_once()
    assert owner.read(run_id)["state"] == "completed"
    assert sum(fake.calls.values()) == calls_after
    assert crashed["gateway"] not in {str(item) for item in fake.calls}
    history = owner.inspect(run_id)
    if old_status:
        prior = next(row for row in history["attempts"] if str(row["attempt_id"]) == crashed["attempt"])
        assert prior["status"] == old_status
        matching = [item for item in history["attempts"] if item["step_id"] == prior["step_id"]]
        assert len(matching) == (2 if old_status == "abandoned" else 1)
        if old_status == "abandoned":
            assert next(row for row in history["reservations"] if row["attempt_id"] == prior["attempt_id"])["status"] == "released"


def test_duplicate_intent_and_duplicate_completion(scoped):
    _, owner, store = scoped
    run_id, worker, lease = reach_analyst(owner, store)
    work = store.reserve(lease, store.available(lease)[0])
    store.intent(lease, work)
    with pytest.raises(Conflict, match="dispatch_not_admitted"):
        store.intent(lease, work)
    reply = worker.provider.invoke(request(work))
    assert store.finish(lease, work, reply=reply)
    assert not store.finish(lease, work, reply=reply)
    assert worker.provider.calls[work.gateway_id] == 1
    assert sum(event["event_key"] == f"finish:{work.attempt_id}" for event in owner.events(run_id)) == 1


def test_safe_skip_never_revisits_ambiguous_analyst_slot(scoped):
    _, owner, store = scoped
    run_id = owner.create("skip", Fixture(followup=True))
    fake = FakeProvider(behavior={(Role.ANALYST, 0): "lost"})
    worker = Worker(store, fake)
    worker.run_once()
    hold = owner.read(run_id)
    assert hold["state"] == "awaiting_continuation"
    assert fake.roles[Role.ANALYST] == 2
    owner.continue_without_step(run_id, expected=hold["version"], challenge=hold["challenge"], key="continue")
    worker.run_once()
    final = owner.read(run_id)
    assert (final["state"], final["phase"], final["result_kind"]) == ("completed", 1, "partial")
    assert fake.roles[Role.ANALYST] == 2
    assert sum(fake.calls.values()) == 5 and all(count == 1 for count in fake.calls.values())
    assert [row["status"] for row in owner.inspect(run_id)["reservations"]].count("in_doubt") == 1


def test_local_failure_retry_is_bounded_and_releases_reservations(scoped):
    _, owner, store = scoped
    run_id = owner.create("local-failure", Fixture())
    worker = Worker(store, FakeProvider())
    lease = store.claim(worker.worker_id)
    assert store.advance(lease) and store.advance(lease)
    step_id, = store.available(lease)
    for _ in range(2):
        work = store.reserve(lease, step_id)
        assert store.finish(lease, work, failure=AttemptStatus.LOCAL_FAILURE)
    assert not store.available(lease)
    assert store.advance(lease)
    assert owner.read(run_id)["state"] == "failed" and not worker.provider.calls
    history = owner.inspect(run_id)
    assert [row["ordinal"] for row in history["attempts"]] == [1, 2]
    assert all(row["status"] == "local_failure" and row["intent_at"] is None for row in history["attempts"])
    assert all(row["status"] == "released" and row["observed_tokens"] is None
               for row in history["reservations"])


@pytest.mark.parametrize(("phase", "settlement"), [("reserved", "released"), ("dispatched", "in_doubt")])
def test_cancel_before_or_after_intent(scoped, phase, settlement):
    _, owner, store = scoped
    run_id, _, lease = reach_analyst(owner, store)
    work = store.reserve(lease, store.available(lease)[0])
    if phase == "dispatched":
        store.intent(lease, work)
    run = owner.read(run_id)
    ack = owner.cancel(run_id, key="cancel", expected=run["version"])
    assert ack["state"] == "cancel_requested"
    assert owner.cancel(run_id, key="cancel", expected=run["version"]) == ack
    assert owner.read(run_id)["fence"] > lease.fence
    assert store.sweep() == 1 and owner.read(run_id)["state"] == "cancelled"
    assert store.sweep() == 0
    history = owner.inspect(run_id)
    reservation = next(row for row in history["reservations"] if row["attempt_id"] == work.attempt_id)
    assert reservation["status"] == settlement and reservation["observed_tokens"] is None
    with pytest.raises(Conflict, match="stale_lease"):
        store.finish(lease, work, reply=Reply({"supported": True, "subtask": 0}, 7))


def test_cancel_during_call_then_reconcile_late_usage_only(scoped):
    _, owner, store = scoped
    run_id, _, lease = reach_analyst(owner, store)
    fake = FakeProvider(delay=1.4)
    worker = Worker(store, fake)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(worker.execute, lease, store.available(lease)[0])
        wait_for(lambda: bool(fake.calls))
        row = owner.read(run_id)
        owner.cancel(run_id, key="cancel", expected=row["version"])
        assert store.sweep() == 1
        assert not pending.done() and owner.read(run_id)["state"] == "cancelled"
        pending.result(timeout=5)
    history = owner.inspect(run_id)
    held = next(row for row in history["attempts"] if row["gateway_id"] in fake.calls)
    assert held["status"] == "ambiguous" and sum(fake.calls.values()) == 1
    result = next(row for row in history["steps"] if row["step_id"] == held["step_id"])
    assert result["checkpoint"] is None and result["state"] == "ambiguous"
    receipt = next(row for row in history["reservations"] if row["attempt_id"] == held["attempt_id"])
    assert receipt["status"] == "settled" and receipt["observed_tokens"] == 7
    assert owner.read(run_id)["state"] == "cancelled"
    assert sum(event["event"] == "USAGE_RECONCILED" for event in history["events"]) == 1


def test_cancel_racing_with_checkpoint_obeys_run_lock_order(scoped):
    _, owner, store = scoped
    run_id, worker, lease = reach_analyst(owner, store)
    work = store.reserve(lease, store.available(lease)[0])
    store.intent(lease, work)
    reply = worker.provider.invoke(request(work))
    version = owner.read(run_id)["version"]
    start = Barrier(2)

    def cancel():
        start.wait(timeout=5)
        return owner.cancel(run_id, expected=version, key="race")

    def checkpoint():
        start.wait(timeout=5)
        try:
            return store.finish(lease, work, reply=reply)
        except Conflict as error:
            assert str(error) == "stale_lease"
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        cancel_result = pool.submit(cancel)
        checkpoint_result = pool.submit(checkpoint)
        ack = cancel_result.result(timeout=10)
        committed = checkpoint_result.result(timeout=10)
    assert ack["state"] == "cancel_requested" and store.sweep() == 1
    history = owner.inspect(run_id)
    result = next(row for row in history["steps"] if row["step_id"] == work.step_id)
    finished = next(row for row in history["events"] if row["event_key"] == f"finish:{work.attempt_id}")
    assert owner.read(run_id)["state"] == "cancelled"
    if committed:
        assert finished["seq"] < ack["seq"] and result["checkpoint"] == reply.output
    else:
        assert finished["seq"] > ack["seq"] and result["checkpoint"] is None


def test_due_deadline_checked_after_waiting_for_database_lock(scoped):
    admin, owner, store = scoped
    run_id, worker, lease = reach_analyst(owner, store)
    work = store.reserve(lease, store.available(lease)[0])
    store.intent(lease, work)
    reply = worker.provider.invoke(request(work))
    with ThreadPoolExecutor(max_workers=1) as pool:
        with admin.connect() as conn:
            conn.execute("UPDATE stage_a.runs SET expires_at=clock_timestamp()+interval '180 milliseconds' WHERE run_id=%s",
                         (run_id,))
            finish = pool.submit(store.finish, lease, work, reply=reply)
            sleep(0.30)
        with pytest.raises(Conflict, match="deadline_due"):
            finish.result(timeout=5)
    assert store.sweep() == 1 and owner.read(run_id)["state"] == "expired"


@pytest.mark.parametrize("mode", ["queued", "active", "scope", "continuation"])
def test_expiry_for_each_clock_and_hold(scoped, mode):
    admin, owner, store = scoped
    fake = FakeProvider(behavior={(Role.ANALYST, 0): "lost"} if mode == "continuation" else None)
    fixture = Fixture(scope_required=mode == "scope")
    run_id = owner.create("expiry", fixture)
    if mode == "active":
        store.advance(store.claim(uuid4()))
    elif mode in {"scope", "continuation"}:
        Worker(store, fake).run_once()
        assert owner.read(run_id)["state"] == ("awaiting_scope_approval" if mode == "scope" else "awaiting_continuation")
    timing = {
        "queued": "expires_at=clock_timestamp()+interval '5 milliseconds'",
        "active": "active_since=clock_timestamp()-interval '6 minutes'",
        "scope": "hold_until=clock_timestamp()-interval '1 second'",
        "continuation": "expires_at=clock_timestamp()+interval '5 milliseconds'",
    }[mode]
    with admin.connect() as conn:
        conn.execute("UPDATE stage_a.runs SET " + timing + " WHERE run_id=%s", (run_id,))
    wait_for(lambda: store.sweep() == 1)
    assert owner.read(run_id)["state"] == "expired"


@pytest.mark.parametrize(("fixture", "behavior", "state"), [
    (Fixture(finding="abstain"), {}, "abstained"),
    (Fixture(), {(Role.PLANNER, 0): "fail"}, "failed"),
    (Fixture(), {(Role.PLANNER, 0): "lost"}, "failed"),
    (Fixture(token_budget=19), {}, "failed"),
    (Fixture(), {(Role.PLANNER, 0): "unknown_usage"}, "completed"),
])
def test_fake_outcomes_and_unknown_usage(scoped, fixture, behavior, state):
    _, owner, store = scoped
    run_id = owner.create("outcome", fixture)
    fake = FakeProvider(behavior=behavior)
    Worker(store, fake).run_once()
    assert owner.read(run_id)["state"] == state
    rows = owner.inspect(run_id)["reservations"]
    if fixture.token_budget == 19:
        assert not fake.calls and not rows
    if (Role.PLANNER, 0) in behavior:
        first_call = next(iter(fake.calls))
        assert fake.calls[first_call] == 1
        attempt = next(row for row in owner.inspect(run_id)["attempts"] if row["gateway_id"] == first_call)
        budget = next(row for row in rows if row["attempt_id"] == attempt["attempt_id"])
        assert budget["observed_tokens"] is None
        assert budget["status"] == ("in_doubt" if behavior[(Role.PLANNER, 0)] == "lost" else "settled")


def test_scopes_database_permissions_and_owner_receipt_forgery(scoped, lab):
    _, owner, store = scoped
    run_id = owner.create("scope", Fixture(scope_required=True))
    Worker(store, FakeProvider()).run_once()
    peer = OwnerCommands(lab[1][1]["owner"])
    unrelated = OwnerCommands(lab[1][2]["owner"])
    for outsider in (peer, unrelated):
        with pytest.raises(Conflict, match="run_not_found"):
            outsider.read(run_id)
        with pytest.raises(Conflict, match="run_not_found"):
            outsider.events(run_id)
        with outsider.endpoint.connect() as conn:
            assert conn.execute("SELECT run_id FROM stage_a.runs WHERE run_id=%s", (run_id,)).fetchone() is None
    with pytest.raises(IsolationError):
        OwnerCommands(store.endpoint)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with store.endpoint.connect() as conn:
            conn.execute("UPDATE stage_a.runs SET owner_id=%s WHERE run_id=%s", (uuid4(), run_id))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with store.endpoint.connect() as conn:
            conn.execute("UPDATE stage_a.runs SET project_id=%s WHERE run_id=%s", (uuid4(), run_id))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with store.endpoint.connect() as conn:
            conn.execute("UPDATE stage_a.runs SET state='running', active_since=clock_timestamp(), "
                         "hold_until=NULL, challenge=NULL,resume_to=NULL WHERE run_id=%s", (run_id,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with store.endpoint.connect() as conn:
            conn.execute("""INSERT INTO stage_a.events
                (owner_id,project_id,run_id,seq,version,actor,event,event_key,state,recorded_at)
                VALUES (%s,%s,%s,999,1,'owner','CONTINUATION_ACCEPTED','forged','running',clock_timestamp())""",
                         (*store.scope.keys, run_id))
    foreign_id, _, _ = reach_analyst(peer, WorkerStore(lab[1][1]["worker"]))
    foreign_step = peer.inspect(foreign_id)["steps"][0]["step_id"]
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with store.endpoint.connect() as conn:
            conn.execute("""INSERT INTO stage_a.attempts
                (attempt_id,owner_id,project_id,run_id,step_id,ordinal,fence,status,reserved_at)
                VALUES (%s,%s,%s,%s,%s,1,1,'reserved',clock_timestamp())""",
                         (uuid4(), *store.scope.keys, run_id, foreign_step))


def test_worker_declines_real_provider_and_fake_has_no_network_or_tools(scoped):
    _, _, store = scoped
    with pytest.raises(TypeError):
        Worker(store, object())
    child = subprocess.run([sys.executable, "-B", "-c", """
import sys
from uuid import uuid4
from stage_a.fakes import FakeProvider, Fixture, Request, Role
blocked=[]
def deny(event,args):
    if event.startswith('socket.'):
        blocked.append(event)
        raise RuntimeError('outbound sockets disabled')
sys.addaudithook(deny)
fake=FakeProvider()
for role in (Role.PLANNER, Role.ANALYST, Role.CRITIC, Role.SYNTHESIS):
    args=Request(uuid4(),role,1,0,Fixture())
    assert fake.invoke(args)==fake.invoke(args)
assert sum(fake.calls.values())==8 and not blocked
assert not {'psycopg','google.genai','app.main'} & sys.modules.keys()
"""], env=clean_environment(), capture_output=True, encoding="utf-8", timeout=10)
    assert child.returncode == 0, child.stderr
