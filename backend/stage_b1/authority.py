"""Read-only bridge to the existing signed human-review verifier."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from subprocess import SubprocessError
from tempfile import TemporaryDirectory

from app.evaluation.human_review.journal import Journal
from app.evaluation.human_review.records import SourceReview, sha

from .contracts import JournalPoint
from .isolation import IsolationError, journal_directory


class Reason(StrEnum):
    SOURCE_MISSING = "source_missing"
    PENDING_REVIEW = "pending_review"
    SOURCE_REJECTED = "source_rejected"
    NEEDS_REVISION = "needs_revision"
    SOURCE_SUPERSEDED = "source_superseded"
    SOURCE_NOT_REAL = "source_not_real"
    UNSUPPORTED_ORIGINAL = "unsupported_original"
    HEAD_UNAVAILABLE = "head_unavailable"
    HEAD_STALE = "head_stale"
    HEAD_MISMATCH = "head_mismatch"
    UNTRUSTED_ROOT = "untrusted_root"
    BAD_SIGNATURE_OR_CHAIN = "bad_signature_or_chain"
    REVIEWER_UNTRUSTED = "reviewer_untrusted"
    JOURNAL_INVALID = "journal_invalid"
    ORIGINAL_UNVERIFIABLE = "original_unverifiable"


@dataclass(frozen=True)
class Ineligible:
    reason: Reason


@dataclass(frozen=True)
class Unverifiable:
    reason: Reason


@dataclass(frozen=True)
class Approved:
    journal: JournalPoint
    source_id: str
    revision: int
    file_sha256: str
    size: int
    submission_digest: str
    packet_digest: str
    approval_digest: str
    receipt_digest: str
    reviewer: str = field(repr=False)


@dataclass(frozen=True)
class Historical:
    journal: JournalPoint


@dataclass(frozen=True)
class VerifiedSnapshot:
    point: JournalPoint
    _workflow: object = field(repr=False)
    _receipts: dict[str, str] = field(repr=False)
    _chain: tuple[str, ...] = field(repr=False)

    def historical(self, point: JournalPoint) -> Historical | Unverifiable:
        if (point.root != self.point.root or point.sequence >= self.point.sequence
                or self._chain[point.sequence] != point.head):
            return Unverifiable(Reason.HEAD_MISMATCH)
        return Historical(point)

    def source(self, identifier: str, revision: int) -> Approved | Ineligible | Unverifiable:
        versions = self._workflow.sources.get(identifier)
        if not versions or not 1 <= revision <= len(versions):
            return Ineligible(Reason.SOURCE_MISSING)
        if revision != len(versions):
            return Ineligible(Reason.SOURCE_SUPERSEDED)
        current = versions[-1]
        submitted = current.submission
        source = submitted.payload
        if source.origin != "real":
            return Ineligible(Reason.SOURCE_NOT_REAL)
        if source.file_type != "pdf":
            return Ineligible(Reason.UNSUPPORTED_ORIGINAL)
        status = self._workflow.source_status(current)
        if status != "approved":
            return Ineligible({
                "pending_review": Reason.PENDING_REVIEW, "rejected": Reason.SOURCE_REJECTED,
                "needs_revision": Reason.NEEDS_REVISION,
            }[status])
        approval = current.reviews.get(source.reviewer)
        if (approval is None or not isinstance(approval.payload, SourceReview)
                or approval.actor == submitted.actor or not approval.packet_sha256):
            return Unverifiable(Reason.REVIEWER_UNTRUSTED)
        return Approved(self.point, identifier, revision, source.file_sha256, source.size, submitted.digest,
                        approval.packet_sha256, approval.digest, self._receipts[approval.digest], approval.actor)

    def independent(self, approved: Approved, owner_actor, binding_actor):
        return (owner_actor in self._workflow.roster and binding_actor in self._workflow.roster
                and approved.reviewer not in {owner_actor, binding_actor})


def replay_failure(error):
    # Normalize the legacy verifier's private diagnostics at this boundary.
    message = str(error)
    if "Original evidence file is missing or its fingerprint differs" == message:
        return Reason.ORIGINAL_UNVERIFIABLE
    if message in {"Signature does not match the enrolled public key", "Broken journal chain"}:
        return Reason.BAD_SIGNATURE_OR_CHAIN
    if ("Actor requires enrolled" in message or message in {
        "Event actor is absent from the enrolled human roster", "Source submitters cannot review their work",
        "Source review is limited to the assigned reviewer",
    }):
        return Reason.REVIEWER_UNTRUSTED
    return Reason.JOURNAL_INVALID


def read_current(area, journal_name, pins, now) -> VerifiedSnapshot | Unverifiable:
    if not pins:
        return Unverifiable(Reason.HEAD_UNAVAILABLE)
    current = pins[-1]
    if not current.current(now):
        return Unverifiable(Reason.HEAD_STALE)
    point = current.journal
    try:
        journal = Journal(journal_directory(area, journal_name))
        # Reuse the journal's connection mode and verifier on the same SQLite read snapshot.
        with closing(journal._connect(write=False)) as conn, TemporaryDirectory() as temporary:
            conn.execute("BEGIN")
            root = conn.execute("SELECT data, digest FROM root WHERE id=1").fetchone()
            if root is None or root[1] != point.root or sha(root[0]) != point.root:
                return Unverifiable(Reason.UNTRUSTED_ROOT)
            if conn.execute("SELECT count(*) FROM events").fetchone()[0] > 1000:
                return Unverifiable(Reason.JOURNAL_INVALID)
            workflow, head, receipts = journal._replay(conn, Path(temporary))
            chain = (point.root, *(row[0] for row in conn.execute("SELECT digest FROM events ORDER BY sequence")))
    except (OSError, sqlite3.Error, IsolationError, SubprocessError):
        return Unverifiable(Reason.JOURNAL_INVALID)
    except ValueError as error:
        return Unverifiable(replay_failure(error))
    except (TypeError, KeyError, IndexError):
        return Unverifiable(Reason.JOURNAL_INVALID)
    if len(chain) - 1 != point.sequence or head != point.head:
        return Unverifiable(Reason.HEAD_STALE if len(chain) - 1 < point.sequence else Reason.HEAD_MISMATCH)
    same_root = (pin.journal for pin in pins if pin.journal.root == point.root)
    if any(check.sequence >= len(chain) or chain[check.sequence] != check.head for check in same_root):
        return Unverifiable(Reason.HEAD_MISMATCH)
    return VerifiedSnapshot(point, workflow, receipts, chain)
