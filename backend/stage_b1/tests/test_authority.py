from contextlib import closing
from datetime import timedelta
import sqlite3

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import ValidationError

from app.evaluation.human_review.journal import original_path
from app.evaluation.human_review.records import Event, QuestionChecklist, QuestionReview, Reference
from app.evaluation.human_review.reporting import manifest

from stage_b1.authority import Approved, Historical, Ineligible, Reason, Unverifiable, VerifiedSnapshot
from stage_b1.contracts import JournalPoint, public_key
from stage_b1.persistence import Denied
from stage_b1.tests.fixtures import SyntheticJournal, now


def test_read_only_replay_parity_and_approval_not_in_manifest(scenario):
    journal = scenario.journal
    submitted = journal.submit()
    reviewed = journal.append(journal.review(submitted))
    scenario.pin_current()
    before = journal.journal.path.read_bytes()
    snapshot = scenario.snapshot()
    result = snapshot.source(submitted.target.id, 1)
    workflow, head, receipts = journal.journal.read()
    assert isinstance(result, Approved)
    assert head == result.journal.head and workflow.source_eligible(submitted.target)
    assert (result.file_sha256, result.size) == (submitted.payload.file_sha256, submitted.payload.size)
    assert (result.submission_digest, result.packet_digest, result.approval_digest, result.receipt_digest) == (
        submitted.digest, reviewed.packet_sha256, reviewed.digest, receipts[reviewed.digest])
    assert manifest(workflow, head, receipts)["eligible_sources"] == []
    assert journal.journal.path.read_bytes() == before
    assert snapshot.source("missing-source", 1) == Ineligible(Reason.SOURCE_MISSING)


def test_historical_prefix_and_truncation_deny_runtime_authority(scenario):
    journal = scenario.journal
    submitted = journal.submit()
    journal.append(journal.review(submitted))
    first = scenario.pin_current()
    old_copy = journal.clone()
    revised = journal.submit(revision=2, previous=submitted)
    scenario.pin_current()
    snapshot = scenario.snapshot()
    assert snapshot.historical(first.journal) == Historical(first.journal)
    saved, _, _ = journal.journal.read(at_head=first.journal.head)
    assert saved.source_eligible(submitted.target)
    assert snapshot.source(submitted.target.id, 1) == Ineligible(Reason.SOURCE_SUPERSEDED)
    assert snapshot.source(revised.target.id, 2) == Ineligible(Reason.PENDING_REVIEW)
    assert scenario.snapshot(old_copy) == Unverifiable(Reason.HEAD_STALE)


@pytest.mark.parametrize(("status", "origin", "expected"), [
    ("pending", "real", Reason.PENDING_REVIEW), ("rejected", "real", Reason.SOURCE_REJECTED),
    ("needs_revision", "real", Reason.NEEDS_REVISION), ("approved", "synthetic", Reason.SOURCE_NOT_REAL),
])
def test_ineligible_source_outcomes(scenario, status, origin, expected):
    submitted = scenario.journal.submit(origin=origin)
    if status != "pending":
        scenario.journal.append(scenario.journal.review(submitted, status))
    scenario.pin_current()
    assert scenario.snapshot().source(submitted.target.id, 1) == Ineligible(expected)


@pytest.mark.parametrize(("fault", "reason"), [
    ("bad_key", Reason.BAD_SIGNATURE_OR_CHAIN), ("bad_namespace", Reason.BAD_SIGNATURE_OR_CHAIN),
    ("wrong_reviewer", Reason.REVIEWER_UNTRUSTED), ("wrong_packet", Reason.JOURNAL_INVALID),
    ("tampered_event", Reason.BAD_SIGNATURE_OR_CHAIN), ("tampered_original", Reason.ORIGINAL_UNVERIFIABLE),
])
def test_corrupt_or_untrusted_review_cannot_replay(scenario, fault, reason):
    journal = scenario.journal
    submitted = journal.submit()
    review = journal.review(submitted)
    if fault == "bad_key":
        journal.append_unverified_fixture(journal.signed(review, "other-reviewer"))
    elif fault == "bad_namespace":
        journal.append_unverified_fixture(journal.signed(review, namespace="untrusted-test-domain@local"))
    elif fault == "wrong_reviewer":
        altered = review.model_copy(update={"actor": "other-reviewer"})
        journal.append_unverified_fixture(journal.signed(altered))
    elif fault == "wrong_packet":
        altered = review.model_copy(update={"packet_sha256": "8"*64})
        journal.append_unverified_fixture(journal.signed(altered))
    else:
        journal.append(review)
        if fault == "tampered_event":
            with closing(sqlite3.connect(journal.journal.path)) as conn, conn:
                conn.execute("DROP TRIGGER events_lock_update")
                conn.execute("UPDATE events SET data=? WHERE sequence=2", (b"tampered",))
        else:
            original_path(journal.journal.directory, submitted.payload).write_bytes(b"wrong synthetic original")
    scenario.pin_current()
    assert scenario.snapshot() == Unverifiable(reason)


def test_duplicate_reviewer_key_is_rejected(scenario):
    from app.evaluation.human_review.records import Root

    row_a, row_b, *_ = scenario.journal.roster
    with pytest.raises(ValidationError):
        Root(dataset_version="stage-b1-key-check", baseline=scenario.journal.root.baseline,
             roster=(row_a, row_b.model_copy(update={"key": row_a.key})))


def test_question_approval_cannot_supply_source_approval(scenario):
    journal = scenario.journal
    submitted = journal.submit()
    payload = QuestionReview(
        decision="approved", comments="Synthetic test", answerability="answerable", ambiguity="none",
        checklist=QuestionChecklist.model_validate(dict.fromkeys(QuestionChecklist.model_fields, True)),
    )
    vote = Event(root=journal.root_sha, actor="question-reviewer", target=Reference(id="fixture-question", revision=1),
                 signed_at=now(), subject=submitted.digest, packet_sha256="a"*64, payload=payload)
    with pytest.raises(ValueError, match="missing or superseded"):
        journal.append(vote)
    scenario.pin_current()
    assert scenario.snapshot().source(submitted.target.id, 1) == Ineligible(Reason.PENDING_REVIEW)
    workflow, _, _ = journal.journal.read()
    assert workflow.questions == {}
    journal.append_unverified_fixture(journal.signed(vote))
    scenario.pin_current()
    assert scenario.snapshot() == Unverifiable(Reason.JOURNAL_INVALID)


def test_invalid_root_and_expired_or_missing_pin(scenario):
    scenario.journal.submit()
    assert scenario.snapshot() == Unverifiable(Reason.HEAD_UNAVAILABLE)
    pin = scenario.pin_current()
    assert scenario.snapshot(observed=pin.expires_at+timedelta(seconds=1)) == Unverifiable(Reason.HEAD_STALE)
    unrelated = SyntheticJournal(scenario.admin.area)
    assert scenario.snapshot(unrelated.name) == Unverifiable(Reason.UNTRUSTED_ROOT)
    assert scenario.snapshot("../human-review") == Unverifiable(Reason.JOURNAL_INVALID)


def test_matching_digest_with_wrong_sequence_is_not_current(scenario):
    scenario.journal.submit()
    point = scenario.journal.point.model_copy(update={"sequence": scenario.journal.point.sequence + 1})
    scenario.pin_current(point=point)
    assert scenario.snapshot() == Unverifiable(Reason.HEAD_STALE)


def test_unenrolled_worker_key_cannot_author_a_journal_record(scenario):
    reviewer = scenario.journal
    submitted = reviewer.submit()
    unauthorized = SyntheticJournal(scenario.admin.area)
    bogus = unauthorized.signed(reviewer.review(submitted))
    with pytest.raises(ValueError, match="Signature does not match"):
        reviewer.journal.append([bogus])
    scenario.pin_current()
    assert scenario.snapshot().source(submitted.target.id, 1) == Ineligible(Reason.PENDING_REVIEW)


def test_pin_rollback_fork_and_key_change_are_rejected(scenario):
    journal = scenario.journal
    submitted = journal.submit()
    old = scenario.pin_current()
    journal.append(journal.review(submitted))
    current = scenario.pin_current()
    with pytest.raises(Denied, match="pin_rollback_or_fork"):
        scenario.custodian.publish(scenario.next_pin(point=old.journal))
    fork = JournalPoint(root=journal.root_sha, head="f"*64, sequence=current.journal.sequence)
    with pytest.raises(Denied, match="pin_rollback_or_fork"):
        scenario.custodian.publish(scenario.next_pin(point=fork))
    with pytest.raises(Denied, match="invalid_succession"):
        scenario.custodian.publish(scenario.next_pin(key=Ed25519PrivateKey.generate()))


def test_two_valid_chains_fail_independent_ancestry(scenario):
    journal = scenario.journal
    submitted = journal.submit()
    original = journal.clone()
    journal.append(journal.review(submitted))
    old = scenario.pin_current()
    from app.evaluation.human_review.journal import Journal

    journal.journal = Journal(journal.area / "journals" / original)
    head = journal.journal.read()[1]
    journal.point = JournalPoint(root=old.journal.root, sequence=1, head=head)
    journal.append(journal.review(submitted, "rejected"))
    journal.submit(revision=2, previous=submitted)
    scenario.pin_current()
    assert scenario.snapshot(original) == Unverifiable(Reason.HEAD_MISMATCH)


def test_only_explicit_root_key_succession_is_accepted(scenario):
    scenario.journal.submit()
    old = scenario.pin_current()
    other = SyntheticJournal(scenario.admin.area)
    other.submit()
    next_key = Ed25519PrivateKey.generate()
    with pytest.raises(Denied, match="invalid_succession"):
        scenario.custodian.publish(scenario.next_pin(point=other.point, key=next_key))
    with pytest.raises(Denied, match="invalid_succession"):
        scenario.custodian.publish(scenario.next_pin(point=other.point, succession=True))
    with pytest.raises(Denied, match="invalid_succession"):
        scenario.custodian.publish(scenario.next_pin(point=other.point, key=next_key, succession=True, previous=None))
    new = scenario.pin_current(point=other.point, key=next_key, succession=True)
    assert new.previous == old.journal and new.publisher == public_key(next_key)
    assert scenario.snapshot() == Unverifiable(Reason.UNTRUSTED_ROOT)
    assert isinstance(scenario.snapshot(other.name), VerifiedSnapshot)
