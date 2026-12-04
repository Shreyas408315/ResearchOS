"""Canonical Stage B1 wire records and domain-separated synthetic signatures."""

import hashlib
import json
from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, PlainSerializer, StringConstraints, model_validator


def require_utc(value: datetime) -> datetime:
    if value.utcoffset() != timedelta(0):
        raise ValueError("UTC timestamp required")
    return value


UTCStamp = Annotated[datetime, AfterValidator(require_utc), PlainSerializer(
    lambda value: value.isoformat(timespec="microseconds").replace("+00:00", "Z"),
    return_type=str, when_used="json")]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Signature = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{128}$")]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,95}$")]
Positive = Annotated[int, Field(ge=1, le=2**63-1)]
Nonnegative = Annotated[int, Field(ge=0, le=2**63-1)]
FileSize = Annotated[int, Field(ge=1, le=25 * 1024**2)]
Purpose = Literal["export_markdown", "gemini_processing", "library_evidence", "preview"]
DenialReason = Literal["rights_withdrawn", "source_superseded", "key_compromise", "custodian_suspension"]
PROJECTION_DOMAIN = b"researchos-stage-b1-projection@local\x00"
DENIAL_DOMAIN = b"researchos-stage-b1-denial@local\x00"


def ordered_unique(items):
    return tuple(sorted(set(items))) == items


class Wire(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)


class Scope(Wire):
    owner_id: UUID
    project_id: UUID

    @property
    def keys(self):
        return self.owner_id, self.project_id


class JournalPoint(Wire):
    root: Digest
    head: Digest
    sequence: Nonnegative

    @model_validator(mode="after")
    def genesis_matches_root(self):
        if (self.sequence == 0) != (self.root == self.head):
            raise ValueError("Invalid genesis journal point")
        return self


class Window(Wire):
    effective_at: UTCStamp
    expires_at: UTCStamp

    @model_validator(mode="after")
    def ordered(self):
        if self.effective_at >= self.expires_at:
            raise ValueError("Invalid authority interval")
        return self

    def current(self, now):
        return self.effective_at <= now < self.expires_at


class Pin(Window):
    cohort_id: UUID
    generation: Positive
    journal: JournalPoint
    previous: JournalPoint | None
    publisher: Digest
    succession: bool = False


class DocumentBinding(Window):
    scope: Scope
    document_id: UUID
    root: Digest
    source_id: Identifier
    revision: Positive
    file_sha256: Digest
    size: FileSize
    owner_actor: Identifier
    binding_actor: Identifier
    rights_digest: Digest
    purposes: Annotated[tuple[Purpose, ...], Field(min_length=1, max_length=4)]

    @model_validator(mode="after")
    def ordered_purposes(self):
        if not ordered_unique(self.purposes) or "library_evidence" not in self.purposes:
            raise ValueError("Invalid document purposes")
        return self


class Grant(Wire):
    scope: Scope
    grant_id: UUID
    document_id: UUID
    source_id: Identifier
    revision: Positive
    file_sha256: Digest
    size: FileSize
    submission_digest: Digest
    packet_digest: Digest
    approval_digest: Digest
    receipt_digest: Digest
    rights_digest: Digest
    purposes: Annotated[tuple[Purpose, ...], Field(min_length=1, max_length=4)]

    @model_validator(mode="after")
    def ordered_purposes(self):
        if not ordered_unique(self.purposes) or "library_evidence" not in self.purposes:
            raise ValueError("Invalid grant purposes")
        return self


class Projection(Window):
    version: Literal[1] = 1
    scope: Scope
    cohort_id: UUID
    journal: JournalPoint
    pin_generation: Positive
    epoch: Positive
    predecessor: Digest | None
    publisher: Digest
    grants: Annotated[tuple[Grant, ...], Field(max_length=100)]

    @model_validator(mode="after")
    def scoped_grants(self):
        if (self.epoch == 1) != (self.predecessor is None):
            raise ValueError("Invalid projection predecessor")
        if not ordered_unique(tuple(grant.source_id for grant in self.grants)):
            raise ValueError("Duplicate or unordered sources")
        if len({grant.grant_id for grant in self.grants}) != len(self.grants):
            raise ValueError("Duplicate grant identity")
        if len({grant.document_id for grant in self.grants}) != len(self.grants):
            raise ValueError("Ambiguous document binding")
        if any(grant.scope != self.scope for grant in self.grants):
            raise ValueError("Mixed project scopes")
        return self


class DenialTarget(Wire):
    source_id: Identifier
    file_sha256: Digest
    purposes: Annotated[tuple[Purpose, ...], Field(min_length=1, max_length=4)]

    @model_validator(mode="after")
    def ordered_purposes(self):
        if not ordered_unique(self.purposes):
            raise ValueError("Duplicate or unordered purposes")
        return self


class Denial(Window):
    version: Literal[1] = 1
    scope: Scope
    cohort_id: UUID
    expected_epoch: Annotated[int, Field(ge=0, lt=2**63-1)]
    predecessor: Digest | None
    reason: DenialReason
    notice_digest: Digest
    suspend_all: bool
    targets: Annotated[tuple[DenialTarget, ...], Field(max_length=100)]

    @model_validator(mode="after")
    def only_denies(self):
        if (self.expected_epoch == 0) != (self.predecessor is None):
            raise ValueError("Invalid denial predecessor")
        if self.suspend_all == bool(self.targets):
            raise ValueError("Choose a full suspension or exact denial targets")
        if not ordered_unique(tuple((t.source_id, t.file_sha256) for t in self.targets)):
            raise ValueError("Duplicate or unordered denial targets")
        return self


class SignedProjection(Wire):
    payload: Projection
    signature: Signature


class SignedDenial(Wire):
    payload: Denial
    signature: Signature


def canonical(value) -> bytes:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def decode(model, wire: bytes):
    if type(wire) is not bytes or not 0 < len(wire) <= 150_000:
        raise ValueError("Invalid Stage B1 envelope")
    value = model.model_validate_json(wire)
    if canonical(value) != wire:
        raise ValueError("Noncanonical Stage B1 envelope")
    return value


def public_key(key: Ed25519PrivateKey) -> str:
    return key.public_key().public_bytes_raw().hex()


def sign_projection(payload: Projection, key: Ed25519PrivateKey) -> bytes:
    if not isinstance(key, Ed25519PrivateKey) or public_key(key) != payload.publisher:
        raise ValueError("The synthetic publisher key is required")
    signature = key.sign(PROJECTION_DOMAIN + canonical(payload)).hex()
    return canonical(SignedProjection(payload=payload, signature=signature))


def sign_denial(payload: Denial, key: Ed25519PrivateKey) -> bytes:
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("The synthetic custodian key is required")
    signature = key.sign(DENIAL_DOMAIN + canonical(payload)).hex()
    return canonical(SignedDenial(payload=payload, signature=signature))


def verify_signature(envelope: SignedProjection | SignedDenial, trusted_key: str) -> bool:
    if isinstance(envelope, SignedProjection) and envelope.payload.publisher != trusted_key:
        return False
    namespace = PROJECTION_DOMAIN if isinstance(envelope, SignedProjection) else DENIAL_DOMAIN
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(trusted_key)).verify(
            bytes.fromhex(envelope.signature), namespace + canonical(envelope.payload),
        )
    except (ValueError, InvalidSignature):
        return False
    return True
