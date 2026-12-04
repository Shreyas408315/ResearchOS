"""Custodian-controlled pins and transactional imports for the disposable B1 lab."""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from .authority import Approved, Unverifiable, read_current
from .contracts import (
    Denial, DocumentBinding, Grant, Pin, SignedDenial, SignedProjection, canonical, decode, digest, verify_signature,
)
from .isolation import Endpoint, IsolationError


class Denied(ValueError):
    """Sanitized failure code. No journal, key, or SQL diagnostics cross this boundary."""


@dataclass(frozen=True)
class Receipt:
    epoch: int
    digest: str
    applied: bool


def db_time(conn):
    return conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]


def from_db(model, body):
    return model.model_validate_json(canonical(body))


def read_pins(conn, cohort_id):
    rows = conn.execute("""
        SELECT p.body FROM stage_b1.pins p JOIN stage_b1.cohorts c USING (cohort_id)
        WHERE p.cohort_id=%s AND p.generation<=c.generation ORDER BY p.generation
    """, (cohort_id,)).fetchall()
    return tuple(from_db(Pin, row["body"]) for row in rows)


class Custodian:
    """Fixture control plane using a distinct database login and independent input."""

    def __init__(self, endpoint: Endpoint):
        if endpoint.role != "custodian":
            raise IsolationError("A Stage B1 custodian endpoint is required")
        self.endpoint = endpoint

    def publish(self, pin: Pin):
        with self.endpoint.connect() as conn:
            row = conn.execute("SELECT generation FROM stage_b1.cohorts WHERE cohort_id=%s FOR UPDATE",
                               (pin.cohort_id,)).fetchone()
            now = db_time(conn)
            if (row is None or pin.generation != row["generation"] + 1 or pin.generation > 128
                    or not pin.current(now) or pin.expires_at - pin.effective_at > timedelta(minutes=5)):
                raise Denied("pin_not_current")
            history = read_pins(conn, pin.cohort_id)
            if not history:
                if pin.previous is not None or pin.succession:
                    raise Denied("invalid_succession")
            else:
                old = history[-1]
                if pin.previous != old.journal:
                    raise Denied("invalid_succession")
                if pin.journal.root == old.journal.root:
                    if pin.succession or old.publisher != pin.publisher:
                        raise Denied("invalid_succession")
                    if (pin.journal.sequence < old.journal.sequence
                            or (pin.journal.sequence == old.journal.sequence and pin.journal != old.journal)):
                        raise Denied("pin_rollback_or_fork")
                elif (not pin.succession or any(p.journal.root == pin.journal.root or p.publisher == pin.publisher
                                                 for p in history)):
                    raise Denied("invalid_succession")
            conn.execute("INSERT INTO stage_b1.pins VALUES (%s,%s,%s)",
                         (pin.cohort_id, pin.generation, Jsonb(pin.model_dump(mode="json"))))
            conn.execute("UPDATE stage_b1.cohorts SET generation=%s WHERE cohort_id=%s",
                         (pin.generation, pin.cohort_id))


def make_grant(snapshot, binding: DocumentBinding, grant_id: UUID, purposes) -> Grant:
    approved = snapshot.source(binding.source_id, binding.revision)
    if not isinstance(approved, Approved):
        raise Denied(approved.reason)
    if (binding.root != approved.journal.root or binding.file_sha256 != approved.file_sha256
            or binding.size != approved.size):
        raise Denied("source_binding_mismatch")
    if not snapshot.independent(approved, binding.owner_actor, binding.binding_actor):
        raise Denied("reviewer_untrusted")
    if not set(purposes) <= set(binding.purposes):
        raise Denied("purpose_widening")
    return Grant(
        scope=binding.scope, grant_id=grant_id, document_id=binding.document_id, source_id=approved.source_id,
        revision=approved.revision, file_sha256=approved.file_sha256, size=approved.size,
        submission_digest=approved.submission_digest, packet_digest=approved.packet_digest,
        approval_digest=approved.approval_digest, receipt_digest=approved.receipt_digest,
        rights_digest=binding.rights_digest, purposes=purposes,
    )


class Importer:
    def __init__(self, endpoint: Endpoint, scope):
        if endpoint.role != "importer":
            raise IsolationError("A Stage B1 importer endpoint is required")
        self.endpoint = endpoint
        self.scope = scope

    def _locked(self, conn, cohort_id):
        allowed = conn.execute("SELECT stage_b1.lock_scope(%s,%s,%s) AS allowed",
                               (*self.scope.keys, cohort_id)).fetchone()["allowed"]
        if not allowed:
            raise Denied("scope_unavailable")
        latest = conn.execute("""
            SELECT epoch,digest FROM stage_b1.events WHERE owner_id=%s AND project_id=%s
            ORDER BY epoch DESC LIMIT 1
        """, self.scope.keys).fetchone()
        return (latest["epoch"], latest["digest"]) if latest else (0, None)

    def _denials(self, conn):
        return [from_db(Denial, row["body"]) for row in conn.execute(
            "SELECT body FROM stage_b1.events WHERE owner_id=%s AND project_id=%s AND kind='denial' ORDER BY epoch",
            self.scope.keys).fetchall()]

    def _documents(self, conn):
        return [from_db(DocumentBinding, row["body"]) for row in conn.execute("""
            SELECT body FROM stage_b1.documents WHERE owner_id=%s AND project_id=%s
        """, self.scope.keys).fetchall()]

    @staticmethod
    def _decode(model, wire):
        try:
            return decode(model, wire)
        except ValueError:
            raise Denied("invalid_envelope") from None

    def _event(self, conn, envelope, epoch, wire_digest, now):
        payload = envelope.payload
        pin = payload.pin_generation if isinstance(envelope, SignedProjection) else None
        kind = "projection" if pin is not None else "denial"
        conn.execute("""
            INSERT INTO stage_b1.events
              (owner_id,project_id,cohort_id,epoch,digest,kind,pin_generation,body,signature,recorded_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """, (*self.scope.keys, payload.cohort_id, epoch, wire_digest, kind, pin,
              Jsonb(payload.model_dump(mode="json")), envelope.signature, now))

    def import_projection(self, wire: bytes, journal_name: str) -> Receipt:
        envelope = self._decode(SignedProjection, wire)
        payload = envelope.payload
        if payload.scope != self.scope:
            raise Denied("scope_unavailable")
        try:
            with self.endpoint.connect() as conn:
                pins = read_pins(conn, payload.cohort_id)
                observed_at = db_time(conn)
            self._check_pin(envelope, pins, observed_at)
            snapshot = read_current(self.endpoint.area, journal_name, pins, observed_at)
            if isinstance(snapshot, Unverifiable):
                raise Denied(snapshot.reason)
            wire_digest = digest(wire)
            with self.endpoint.connect() as conn:
                epoch, predecessor = self._locked(conn, payload.cohort_id)
                now = db_time(conn)
                live_pins = read_pins(conn, payload.cohort_id)
                if pins != live_pins:
                    raise Denied("pin_changed")
                self._check_pin(envelope, live_pins, now, signature_already_checked=True)
                if not payload.current(now) or payload.expires_at > live_pins[-1].expires_at:
                    raise Denied("projection_expired_or_future")
                retry = (payload.epoch, wire_digest) == (epoch, predecessor)
                if not retry and (payload.epoch != epoch + 1 or payload.predecessor != predecessor):
                    raise Denied("epoch_conflict" if payload.epoch == epoch else "epoch_or_predecessor")
                self._validate_grants(conn, snapshot, payload, now)
                if retry:
                    return Receipt(epoch, wire_digest, False)
                self._event(conn, envelope, payload.epoch, wire_digest, now)
                with conn.cursor() as cursor:
                    cursor.executemany("""
                        INSERT INTO stage_b1.grants
                        (owner_id,project_id,epoch,grant_id,document_id,source_id,file_sha256,body)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    """, [(*self.scope.keys, payload.epoch, grant.grant_id, grant.document_id, grant.source_id,
                           grant.file_sha256, Jsonb(grant.model_dump(mode="json"))) for grant in payload.grants])
                return Receipt(payload.epoch, wire_digest, True)
        except (psycopg.Error, ValidationError):
            raise Denied("storage_or_registry_unavailable") from None

    @staticmethod
    def _check_pin(envelope, pins, now, *, signature_already_checked=False):
        if not pins:
            raise Denied("head_unavailable")
        head = pins[-1]
        if not head.current(now):
            raise Denied("head_stale")
        payload = envelope.payload
        if (head.generation, head.journal) != (payload.pin_generation, payload.journal):
            raise Denied("head_mismatch")
        if not signature_already_checked and not verify_signature(envelope, head.publisher):
            raise Denied("invalid_publisher_signature")

    def _validate_grants(self, conn, snapshot, payload, now):
        documents = self._documents(conn)
        denials = self._denials(conn)
        project = conn.execute("""
            SELECT owner_actor FROM stage_b1.projects WHERE owner_id=%s AND project_id=%s
        """, self.scope.keys).fetchone()
        if payload.grants and any(denial.suspend_all for denial in denials):
            raise Denied("scope_suspended")
        for grant in payload.grants:
            matches = [
                row for row in documents if row.root == snapshot.point.root and row.source_id == grant.source_id
                and row.revision == grant.revision and row.file_sha256 == grant.file_sha256
            ]
            if len(matches) != 1:
                raise Denied("ambiguous_document_binding" if matches else "source_binding_mismatch")
            binding, = matches
            if (binding.scope != self.scope or binding.owner_actor != project["owner_actor"]
                    or not binding.current(now) or payload.expires_at > binding.expires_at):
                raise Denied("rights_or_scope_unavailable")
            if make_grant(snapshot, binding, grant.grant_id, grant.purposes) != grant:
                raise Denied("source_binding_mismatch")
            for denial in denials:
                for target in denial.targets:
                    applies = target.source_id == grant.source_id or target.file_sha256 == grant.file_sha256
                    if applies and set(target.purposes) & set(grant.purposes):
                        raise Denied("purpose_denied")

    def suspend(self, wire: bytes) -> Receipt:
        envelope = self._decode(SignedDenial, wire)
        payload = envelope.payload
        if payload.scope != self.scope:
            raise Denied("scope_unavailable")
        try:
            with self.endpoint.connect() as conn:
                cohort = conn.execute("SELECT custodian_key FROM stage_b1.cohorts WHERE cohort_id=%s",
                                      (payload.cohort_id,)).fetchone()
            if not cohort or not verify_signature(envelope, cohort["custodian_key"]):
                raise Denied("invalid_custodian_signature")
            wire_digest = digest(wire)
            with self.endpoint.connect() as conn:
                epoch, predecessor = self._locked(conn, payload.cohort_id)
                now = db_time(conn)
                previous = conn.execute("""
                    SELECT epoch,digest FROM stage_b1.events
                    WHERE owner_id=%s AND project_id=%s AND kind='denial' AND body->>'notice_digest'=%s
                """, (*self.scope.keys, payload.notice_digest)).fetchone()
                if previous:
                    if previous["digest"] != wire_digest:
                        raise Denied("denial_notice_conflict")
                    return Receipt(previous["epoch"], wire_digest, False)
                if (epoch, predecessor) != (payload.expected_epoch, payload.predecessor):
                    raise Denied("epoch_or_predecessor")
                if not payload.current(now) or payload.expires_at - payload.effective_at > timedelta(minutes=5):
                    raise Denied("denial_expired_or_future")
                documents = self._documents(conn)
                for target in payload.targets:
                    if not any(target.source_id == row.source_id and target.file_sha256 == row.file_sha256
                               and set(target.purposes) <= set(row.purposes) for row in documents):
                        raise Denied("denial_target_unavailable")
                self._event(conn, envelope, epoch + 1, wire_digest, now)
                return Receipt(epoch + 1, wire_digest, True)
        except (psycopg.Error, ValidationError):
            raise Denied("storage_or_registry_unavailable") from None
