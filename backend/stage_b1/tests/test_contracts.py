from datetime import UTC, datetime, timedelta
import json
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import ValidationError

from stage_b1.contracts import (
    Denial, DenialTarget, Grant, JournalPoint, Projection, Scope, SignedProjection,
    canonical, decode, public_key, sign_projection, verify_signature,
)


NOW = datetime(2026, 12, 4, tzinfo=UTC)
HASH = "a" * 64


def projection():
    scope = Scope(owner_id=uuid4(), project_id=uuid4())
    grant = Grant(
        scope=scope, grant_id=uuid4(), document_id=uuid4(), source_id="fixture-paper", revision=1,
        file_sha256=HASH, size=300, submission_digest=HASH, packet_digest=HASH, approval_digest=HASH,
        receipt_digest=HASH, rights_digest=HASH, purposes=("library_evidence", "preview"),
    )
    return Projection(
        scope=scope, cohort_id=uuid4(), journal=JournalPoint(root=HASH, head="b" * 64, sequence=2),
        pin_generation=1, epoch=1, predecessor=None, effective_at=NOW, expires_at=NOW + timedelta(seconds=30),
        publisher=HASH, grants=(grant,),
    )


def test_projection_signature_and_canonical_timestamp():
    key = Ed25519PrivateKey.generate()
    payload = projection().model_copy(update={"publisher": public_key(key)})
    wire = sign_projection(payload, key)
    envelope = decode(SignedProjection, wire)
    assert envelope.payload == payload
    assert b"2026-12-04T00:00:00.000000Z" in wire
    assert wire == sign_projection(payload, key) == canonical(envelope)
    assert verify_signature(envelope, public_key(key))
    assert not verify_signature(envelope, public_key(Ed25519PrivateKey.generate()))


@pytest.mark.parametrize("change", ["unknown", "whitespace", "duplicate_field", "timestamp"])
def test_noncanonical_input_denied(change):
    key = Ed25519PrivateKey.generate()
    payload = projection().model_copy(update={"publisher": public_key(key)})
    wire = sign_projection(payload, key)
    data = json.loads(wire)
    if change == "unknown":
        data["payload"]["unexpected"] = True
        wire = canonical(data)
    elif change == "whitespace":
        wire += b" "
    elif change == "duplicate_field":
        wire = wire.replace(b'{"payload":', b'{"payload":null,"payload":', 1)
    else:
        wire = wire.replace(b".000000Z", b"Z", 1)
    with pytest.raises(ValueError):
        decode(SignedProjection, wire)


@pytest.mark.parametrize("change", ["another_scope", "duplicate", "duplicate_source", "order", "purpose"])
def test_projection_requires_unambiguous_ordered_scoped_grants(change):
    payload = projection()
    original = payload.grants[0]
    grants = (original,)
    if change == "another_scope":
        grants = (original.model_copy(update={"scope": Scope(owner_id=uuid4(), project_id=uuid4())}),)
    elif change == "duplicate":
        grants = (original, original)
    elif change == "duplicate_source":
        grants = (original, original.model_copy(update={"grant_id": uuid4(), "document_id": uuid4()}))
    elif change == "order":
        grants = (original.model_copy(update={"grant_id": uuid4(), "document_id": uuid4(), "source_id": "z-paper"}), original)
    else:
        grants = (original.model_copy(update={"purposes": ("not-a-purpose",)}),)
    with pytest.raises(ValidationError):
        Projection.model_validate_json(canonical(payload.model_copy(update={"grants": grants})))


def test_denial_has_no_widening_operation():
    with pytest.raises(ValidationError):
        DenialTarget.model_validate(dict(source_id="fixture-paper", file_sha256=HASH, purposes=("preview",), allow=True))
    scope = Scope(owner_id=uuid4(), project_id=uuid4())
    with pytest.raises(ValidationError):
        Denial(scope=scope, cohort_id=uuid4(), expected_epoch=0, predecessor=None, effective_at=NOW,
               expires_at=NOW + timedelta(seconds=30), reason="rights_withdrawn", notice_digest=HASH,
               suspend_all=False, targets=())
