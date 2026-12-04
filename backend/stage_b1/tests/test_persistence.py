from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import timedelta
import json
import subprocess
import sys
from threading import Barrier, Event
from time import sleep
from uuid import uuid4

import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from stage_b1.contracts import (
    PROJECTION_DOMAIN, DenialTarget, SignedProjection, canonical, decode, public_key, sign_denial, sign_projection,
)
from stage_b1.isolation import IsolationError, clean_environment
from stage_b1.persistence import Denied, Importer
from stage_b1.runtime import live_grants
from stage_b1.tests.fixtures import SyntheticJournal, now


@pytest.fixture
def ready(scenario):
    submitted = scenario.journal.submit()
    scenario.journal.append(scenario.journal.review(submitted))
    binding = scenario.bind(submitted)
    scenario.pin_current()
    return scenario, binding


def visible(scenario, slot=1, role="runtime", scope=None):
    return live_grants(scenario.endpoints[f"{role}_{slot}"], scope or scenario.scope)


def event_counts(scenario):
    with scenario.admin.connect() as conn:
        return tuple(conn.execute(f"SELECT count(*) AS n FROM stage_b1.{table}").fetchone()["n"]
                     for table in ("events", "grants"))


def test_valid_import_and_idempotent_replay(ready):
    scenario, binding = ready
    grant = scenario.grant(binding)
    payload = scenario.projection(grant)
    created, duplicate = scenario.apply(payload), scenario.apply(payload)
    assert (created.epoch, duplicate.epoch, created.digest) == (1, 1, duplicate.digest)
    assert created.applied and not duplicate.applied and event_counts(scenario) == (1, 1)
    assert {row["purpose"] for row in visible(scenario)} == {"library_evidence", "preview"}


@pytest.mark.parametrize(("fault", "reason"), [
    ("signature", "invalid_publisher_signature"), ("unknown", "invalid_envelope"),
    ("serialization", "invalid_envelope"), ("source_hash", "source_binding_mismatch"),
    ("revision", "source_binding_mismatch"), ("receipt", "source_binding_mismatch"),
    ("purposes", "purpose_widening"), ("document", "source_binding_mismatch"),
    ("wrong_predecessor", "epoch_or_predecessor"), ("expiry", "projection_expired_or_future"),
    ("mixed_scope", "invalid_envelope"), ("wrong_scope", "scope_unavailable"),
])
def test_invalid_projection_is_atomic(ready, fault, reason):
    scenario, binding = ready
    grant = scenario.grant(binding)
    payload = scenario.projection(grant)
    if fault == "signature":
        envelope = decode(SignedProjection, sign_projection(payload, scenario.publisher_key))
        wire = canonical(envelope.model_copy(update={"signature": "0"*128}))
    elif fault == "unknown":
        data = json.loads(sign_projection(payload, scenario.publisher_key))
        data["payload"]["surplus"] = 1
        wire = canonical(data)
    elif fault == "serialization":
        wire = sign_projection(payload, scenario.publisher_key) + b"\n"
    else:
        updates = {
            "source_hash": {"file_sha256": "b"*64}, "revision": {"revision": 2},
            "receipt": {"receipt_digest": "c"*64}, "purposes": {"purposes": ("export_markdown", "library_evidence")},
            "document": {"document_id": uuid4()}, "mixed_scope": {"scope": scenario.scopes[1]},
        }
        if fault in updates:
            payload = payload.model_copy(update={"grants": (grant.model_copy(update=updates[fault]),)})
        elif fault == "wrong_predecessor":
            payload = scenario.projection(grant, epoch=2, predecessor="f"*64)
        elif fault == "expiry":
            payload = scenario.projection(grant, effective_at=now()-timedelta(seconds=3),
                                          expires_at=now()-timedelta(seconds=2))
        else:
            payload = scenario.projection(scope=scenario.scopes[1])
        if fault == "mixed_scope":
            signature = scenario.publisher_key.sign(PROJECTION_DOMAIN + canonical(payload)).hex()
            wire = canonical({"payload": payload.model_dump(mode="json"), "signature": signature})
        else:
            wire = sign_projection(payload, scenario.publisher_key)
    with pytest.raises(Denied, match=reason):
        scenario.importer.import_projection(wire, scenario.journal.name)
    assert event_counts(scenario) == (0, 0) and not visible(scenario)


def test_ambiguous_binding_and_reviewer_independence(ready):
    scenario, binding = ready
    grant = scenario.grant(binding)
    with scenario.admin.connect() as conn:
        conn.execute("UPDATE stage_b1.documents SET body=jsonb_set(body,'{binding_actor}','\"reviewer\"'::jsonb)")
    with pytest.raises(Denied, match="reviewer_untrusted"):
        scenario.apply(scenario.projection(grant))
    with scenario.admin.connect() as conn:
        duplicate = binding.model_copy(update={"document_id": uuid4()})
        from psycopg.types.json import Jsonb
        conn.execute("INSERT INTO stage_b1.documents VALUES (%s,%s,%s,%s)",
                     (*binding.scope.keys, duplicate.document_id, Jsonb(duplicate.model_dump(mode="json"))))
    with pytest.raises(Denied, match="ambiguous_document_binding"):
        scenario.apply(scenario.projection(grant))
    assert event_counts(scenario) == (0, 0)


def test_stale_pins_and_publisher_envelopes_cannot_refresh(ready):
    scenario, binding = ready
    saved = scenario.projection(scenario.grant(binding))
    first = scenario.apply(saved)
    name = scenario.journal.clone()
    scenario.pin_current()
    assert not visible(scenario)
    with pytest.raises(Denied, match="head_mismatch"):
        scenario.apply(saved)
    assert scenario.apply(scenario.projection(scenario.grant(binding), epoch=2, predecessor=first.digest)).applied
    scenario.journal.submit("second-paper")
    scenario.pin_current()
    wire = sign_projection(scenario.projection(epoch=3, predecessor="e"*64), scenario.publisher_key)
    with pytest.raises(Denied, match="head_stale"):
        scenario.importer.import_projection(wire, name)
    assert not visible(scenario)


def test_root_rotation_does_not_reauthorize_previous_projection(ready):
    scenario, binding = ready
    previous = scenario.projection(scenario.grant(binding))
    first = scenario.apply(previous)
    next_journal = SyntheticJournal(scenario.admin.area)
    submitted = next_journal.submit()
    next_journal.append(next_journal.review(submitted))
    new_key = Ed25519PrivateKey.generate()
    scenario.pin_current(point=next_journal.point, key=new_key, succession=True)
    assert not visible(scenario)
    wrong = scenario.projection(epoch=2, predecessor=first.digest, publisher=public_key(scenario.publisher_key))
    with pytest.raises(Denied, match="invalid_publisher_signature"):
        scenario.apply(wrong)
    scenario.journal, scenario.publisher_key = next_journal, new_key
    new_binding = scenario.bind(submitted)
    assert scenario.apply(scenario.projection(scenario.grant(new_binding), epoch=2, predecessor=first.digest)).applied
    assert {row["document_id"] for row in visible(scenario)} == {new_binding.document_id}


def race(*actions):
    start = Barrier(len(actions))

    def execute(action):
        start.wait(timeout=10)
        try:
            return action()
        except Denied as error:
            return str(error)

    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        return list(pool.map(execute, actions))


@pytest.mark.parametrize("duplicate", [True, False])
def test_concurrent_duplicate_or_conflicting_epoch_import(ready, duplicate):
    scenario, binding = ready
    first = scenario.projection(scenario.grant(binding))
    second = first if duplicate else scenario.projection(scenario.grant(binding))
    results = race(lambda: scenario.apply(first), lambda: scenario.apply(second))
    receipts = [value for value in results if not isinstance(value, str)]
    assert sum(value.applied for value in receipts) == 1 and event_counts(scenario) == (1, 1)
    if duplicate:
        assert len(receipts) == 2 and receipts[0].digest == receipts[1].digest
    else:
        assert "epoch_conflict" in results


def test_epoch_rollback_and_wrong_predecessor(ready):
    scenario, binding = ready
    first = scenario.projection(scenario.grant(binding))
    before = scenario.apply(first)
    second = scenario.projection(scenario.grant(binding), epoch=2, predecessor=before.digest)
    scenario.apply(second)
    for stale in (first, scenario.projection(scenario.grant(binding), epoch=3, predecessor=before.digest)):
        with pytest.raises(Denied, match="epoch_or_predecessor"):
            scenario.apply(stale)
    assert event_counts(scenario) == (2, 2)


def test_partial_grant_failure_rolls_back_head_and_grants(ready):
    scenario, first = ready
    submitted = scenario.journal.submit("second-paper")
    scenario.journal.append(scenario.journal.review(submitted))
    scenario.pin_current()
    second = scenario.bind(submitted)
    with scenario.admin.connect() as conn:
        conn.execute("""
            CREATE FUNCTION stage_b1.test_after_first_grant() RETURNS trigger LANGUAGE plpgsql AS $$
              BEGIN
                IF NEW.source_id='second-paper' THEN RAISE EXCEPTION 'synthetic transaction fault'; END IF;
                RETURN NEW;
              END $$;
            CREATE TRIGGER test_after_first_grant BEFORE INSERT ON stage_b1.grants
             FOR EACH ROW EXECUTE FUNCTION stage_b1.test_after_first_grant();
        """, prepare=False)
    payload = scenario.projection(scenario.grant(first), scenario.grant(second))
    try:
        with pytest.raises(Denied, match="storage_or_registry_unavailable"):
            scenario.apply(payload)
        assert event_counts(scenario) == (0, 0) and not visible(scenario)
    finally:
        with scenario.admin.connect() as conn:
            conn.execute("DROP TRIGGER test_after_first_grant ON stage_b1.grants")
            conn.execute("DROP FUNCTION stage_b1.test_after_first_grant()")
    assert scenario.apply(payload).applied and event_counts(scenario) == (1, 2)


def test_denial_is_narrow_idempotent_and_cannot_be_widened(ready):
    scenario, binding = ready
    grant = scenario.grant(binding)
    first = scenario.apply(scenario.projection(grant))
    target = DenialTarget(source_id=grant.source_id, file_sha256=grant.file_sha256, purposes=("preview",))
    denial = scenario.denial(epoch=first.epoch, predecessor=first.digest, suspend_all=False, targets=(target,))
    revoked = scenario.suspend(denial)
    duplicate = scenario.suspend(denial)
    assert revoked.applied and not duplicate.applied and revoked.digest == duplicate.digest
    assert {row["purpose"] for row in visible(scenario)} == {"library_evidence"}
    with pytest.raises(Denied, match="purpose_denied"):
        scenario.apply(scenario.projection(grant, epoch=3, predecessor=revoked.digest))
    narrowed = scenario.grant(binding, purposes=("library_evidence",))
    assert scenario.apply(scenario.projection(narrowed, epoch=3, predecessor=revoked.digest)).applied
    assert not scenario.suspend(denial).applied
    assert {row["purpose"] for row in visible(scenario)} == {"library_evidence"}


@pytest.mark.parametrize(("fault", "reason"), [
    ("signature", "invalid_custodian_signature"), ("wrong_scope", "scope_unavailable"),
    ("wrong_epoch", "epoch_or_predecessor"), ("unknown_target", "denial_target_unavailable"),
    ("expired", "denial_expired_or_future"), ("widen", "invalid_envelope"),
])
def test_invalid_denial_cannot_change_authority(ready, fault, reason):
    scenario, binding = ready
    grant = scenario.grant(binding)
    first = scenario.apply(scenario.projection(grant))
    values = dict(epoch=first.epoch, predecessor=first.digest)
    key = scenario.custodian_key
    if fault == "signature":
        key = scenario.publisher_key
    elif fault == "wrong_scope":
        values["scope"] = scenario.scopes[1]
    elif fault == "wrong_epoch":
        values["epoch"] = 4
    elif fault == "unknown_target":
        values.update(suspend_all=False, targets=(
            DenialTarget(source_id="unlisted", file_sha256="f"*64, purposes=("preview",)),))
    elif fault == "expired":
        values.update(effective_at=now()-timedelta(seconds=3), expires_at=now()-timedelta(seconds=2))
    wire = sign_denial(scenario.denial(**values), key)
    if fault == "widen":
        data = json.loads(wire)
        data["payload"]["restore"] = True
        wire = canonical(data)
    with pytest.raises(Denied, match=reason):
        scenario.importer.suspend(wire)
    assert event_counts(scenario) == (1, 1) and len(visible(scenario)) == 2


def test_denial_notice_replay_cannot_be_changed_after_commit(ready):
    scenario, binding = ready
    first = scenario.apply(scenario.projection(scenario.grant(binding)))
    denial = scenario.denial(epoch=first.epoch, predecessor=first.digest)
    scenario.suspend(denial)
    with pytest.raises(Denied, match="denial_notice_conflict"):
        scenario.suspend(denial.model_copy(update={"reason": "key_compromise"}))
    assert event_counts(scenario) == (2, 1) and not visible(scenario)


def test_concurrent_denial_and_projection_import(ready):
    scenario, binding = ready
    first = scenario.apply(scenario.projection(scenario.grant(binding)))
    simultaneous = scenario.projection(scenario.grant(binding), epoch=2, predecessor=first.digest)
    denial = scenario.denial(epoch=1, predecessor=first.digest)
    imported, denied = race(lambda: scenario.apply(simultaneous), lambda: scenario.suspend(denial))
    if isinstance(denied, str):
        assert denied == "epoch_or_predecessor" and imported.applied
        denied = scenario.suspend(scenario.denial(epoch=imported.epoch, predecessor=imported.digest))
    else:
        assert imported == "epoch_conflict" and denied.applied
    assert not visible(scenario)
    with pytest.raises(Denied, match="scope_suspended"):
        scenario.apply(scenario.projection(scenario.grant(binding), epoch=denied.epoch + 1, predecessor=denied.digest))


def test_denial_survives_failed_recovery_and_process_restart(ready):
    scenario, binding = ready
    first = scenario.apply(scenario.projection(scenario.grant(binding)))
    denied = scenario.suspend(scenario.denial(epoch=first.epoch, predecessor=first.digest))
    scenario.pin_current()
    with pytest.raises(Denied, match="scope_suspended"):
        scenario.apply(scenario.projection(scenario.grant(binding), epoch=3, predecessor=denied.digest))
    scenario.journal.retire_review_keys()
    worker = '''
import json, os, sys
from stage_b1.contracts import Scope
from stage_b1.isolation import Endpoint
from stage_b1.runtime import live_grants
assert "STAGE_B1_TEST_ENDPOINTS" not in os.environ
assert not {"app.evaluation.human_review.journal", "app.core.config", "google.genai"} & sys.modules.keys()
state=json.load(sys.stdin)
scope=Scope.model_validate_json(json.dumps(state["scope"]))
assert live_grants(Endpoint(**state["endpoint"]), scope)==[]
'''
    payload = dict(scope=scenario.scope.model_dump(mode="json"), endpoint=asdict(scenario.endpoints["worker_1"]))
    child = subprocess.run([sys.executable, "-B", "-c", worker], input=json.dumps(payload), encoding="utf-8",
                           env=clean_environment(), capture_output=True, timeout=15)
    assert child.returncode == 0, child.stderr
    assert event_counts(scenario) == (2, 1)


def test_expiry_is_checked_after_waiting_for_project_lock(ready, monkeypatch):
    scenario, binding = ready
    entered = Event()
    lock = scenario.importer._locked

    def entering(conn, cohort):
        entered.set()
        return lock(conn, cohort)

    monkeypatch.setattr(scenario.importer, "_locked", entering)
    payload = scenario.projection(scenario.grant(binding), expires_at=now()+timedelta(seconds=2))
    with ThreadPoolExecutor(max_workers=1) as pool:
        with scenario.admin.connect() as conn:
            conn.execute("SELECT 1 FROM stage_b1.projects WHERE project_id=%s FOR UPDATE",
                         (scenario.scope.project_id,))
            future = pool.submit(scenario.apply, payload)
            assert entered.wait(timeout=8)
            sleep(max(0, (payload.expires_at - now()).total_seconds()) + 0.1)
        with pytest.raises(Denied, match="projection_expired_or_future"):
            future.result(timeout=10)
    assert event_counts(scenario) == (0, 0)


def test_changed_pin_between_replay_and_import_aborts_transaction(ready, monkeypatch):
    scenario, binding = ready
    from stage_b1.persistence import read_current

    def replay_then_advance(*args):
        snapshot = read_current(*args)
        scenario.pin_current()
        return snapshot

    payload = scenario.projection(scenario.grant(binding))
    monkeypatch.setattr("stage_b1.persistence.read_current", replay_then_advance)
    with pytest.raises(Denied, match="pin_changed"):
        scenario.apply(payload)
    assert event_counts(scenario) == (0, 0) and not visible(scenario)


def test_custodian_cannot_reactivate_an_old_generation_with_raw_update(ready):
    scenario, binding = ready
    scenario.apply(scenario.projection(scenario.grant(binding)))
    scenario.pin_current()
    with pytest.raises(psycopg.errors.CheckViolation):
        with scenario.endpoints["custodian"].connect() as conn:
            conn.execute("UPDATE stage_b1.cohorts SET generation=1 WHERE cohort_id=%s", (scenario.cohort,))
    assert not visible(scenario)


def test_expired_projection_is_not_visible(ready):
    scenario, binding = ready
    payload = scenario.projection(scenario.grant(binding), expires_at=now()+timedelta(seconds=3))
    assert scenario.apply(payload).applied
    assert visible(scenario)
    sleep(max(0, (payload.expires_at-now()).total_seconds()) + 0.1)
    assert not visible(scenario) and event_counts(scenario) == (1, 1)


def test_untrusted_worker_key_cannot_sign_an_importable_projection(ready):
    scenario, binding = ready
    key = Ed25519PrivateKey.generate()
    payload = scenario.projection(scenario.grant(binding), publisher=public_key(key))
    with pytest.raises(Denied, match="invalid_publisher_signature"):
        scenario.importer.import_projection(sign_projection(payload, key), scenario.journal.name)
    with pytest.raises(ValueError, match="publisher key"):
        sign_projection(scenario.projection(scenario.grant(binding)), key)
    assert event_counts(scenario) == (0, 0) and not visible(scenario, role="worker")


def test_scope_and_role_privileges_enforced_on_raw_sql(ready):
    scenario, binding = ready
    scenario.apply(scenario.projection(scenario.grant(binding)))
    assert len(visible(scenario, role="worker")) == 2
    for slot in (2, 3):
        assert not visible(scenario, slot=slot)
        assert not visible(scenario, slot=slot, role="worker")
    for role in ("runtime_1", "worker_1"):
        for statement in (
            "SELECT * FROM stage_b1.events", "UPDATE stage_b1.grants SET body='{}'",
            "INSERT INTO stage_b1.events DEFAULT VALUES", "DELETE FROM stage_b1.grants",
            "SELECT stage_b1.lock_scope(NULL,NULL,NULL)", "SELECT * FROM stage_b1.pins",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with scenario.endpoints[role].connect() as conn:
                    conn.execute(statement)
    with pytest.raises(IsolationError):
        Importer(scenario.endpoints["worker_1"], scenario.scope)
    with scenario.endpoints["worker_1"].connect() as conn:
        conn.commit()
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        assert not conn.execute("SELECT * FROM stage_b1.live_grants").fetchall()
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with scenario.endpoints["importer"].connect() as conn:
            conn.execute("UPDATE stage_b1.cohorts SET generation=0")


def test_same_owner_projects_receive_only_their_own_positive_grants(ready):
    scenario, binding = ready
    first = scenario.grant(binding)
    scenario.apply(scenario.projection(first))
    other_scope = scenario.scopes[1]
    other_binding = scenario.bind(scenario.journal.journal.read()[0].sources[first.source_id][-1].submission,
                                  scope=other_scope)
    second = scenario.grant(other_binding)
    projection = scenario.projection(second, scope=other_scope)
    importer = Importer(scenario.endpoints["importer"], other_scope)
    assert importer.import_projection(sign_projection(projection, scenario.publisher_key), scenario.journal.name).applied
    assert {row["document_id"] for row in visible(scenario)} == {binding.document_id}
    assert {row["document_id"] for row in visible(scenario, slot=2, scope=other_scope)} == {other_binding.document_id}
    assert not visible(scenario, slot=3, scope=other_scope)
