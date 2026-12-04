"""Synthetic inputs. No journal paths, authority pins or keys come from the application."""

import json
import shutil
import sqlite3
import subprocess
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from psycopg.types.json import Jsonb
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.evaluation.human_review.journal import Journal, baseline_hashes, prepare_source, sign
from app.evaluation.human_review.records import (
    Event, Principal, Reference, Root, SignedEvent, SourceChecklist, SourceReview, canonical as review_canonical, sha,
)

from stage_b1.authority import VerifiedSnapshot, read_current
from stage_b1.contracts import (
    Denial, DocumentBinding, JournalPoint, Pin, Projection, Scope, digest, public_key, sign_denial, sign_projection,
)
from stage_b1.isolation import Endpoint
from stage_b1.persistence import Custodian, Importer, make_grant


def now():
    return datetime.now(UTC)


def make_pdf(path, label):
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)}),
    })
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 20 80 Td (Disposable research fixture {label}) Tj ET".encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    with path.open("wb") as file:
        writer.write(file)


class SyntheticJournal:
    def __init__(self, area):
        self.area = Path(area)
        self.name = f"j-{uuid4().hex}"
        self.journal = Journal(self.area / "journals" / self.name)
        roles = {
            "submitter": ("submitter",), "reviewer": ("source_reviewer",), "other-reviewer": ("source_reviewer",),
            "owner": ("submitter",), "binder": ("submitter",), "question-reviewer": ("question_reviewer",),
        }
        self._key_area = TemporaryDirectory(dir=self.area, prefix="review-keys-")
        self.keys = {}
        roster = []
        for actor, assigned_roles in roles.items():
            key = Path(self._key_area.name) / actor
            subprocess.run(["ssh-keygen","-q","-t","ed25519","-N","","-f",str(key)],
                           capture_output=True, check=True, timeout=10)
            self.keys[actor] = key
            public = " ".join(key.with_suffix(".pub").read_text(encoding="ascii").split()[:2])
            roster.append(Principal(id=actor, name=f"Fixture {actor}", roles=assigned_roles, verified_at=now(),
                                    verified_by="B1 fixture", key=public))
        self.roster = tuple(roster)
        self.root = Root(dataset_version=self.name, baseline=baseline_hashes(), roster=self.roster)
        self.root_sha = self.journal.initialize(self.root)
        self.point = JournalPoint(root=self.root_sha, head=self.root_sha, sequence=0)

    def signed(self, event, signer=None, namespace=None):
        key = self.keys[signer or event.actor]
        if namespace is None:
            return sign(event, key)
        result = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key), "-n", namespace],
                                input=review_canonical(event), capture_output=True, check=True, timeout=10)
        return SignedEvent(event=event, signature=result.stdout.decode("ascii"))

    def retire_review_keys(self):
        self._key_area.cleanup()
        self.keys.clear()

    def append(self, event, signer=None):
        head = self.journal.append([self.signed(event, signer)])
        self.point = JournalPoint(root=self.root_sha, head=head, sequence=self.point.sequence + 1)
        return event

    def append_unverified_fixture(self, envelope):
        """Persist an intentionally invalid event on a generated SQLite journal only."""
        raw = review_canonical(envelope)
        head = sha(bytes.fromhex(self.point.head) + raw)
        sequence = self.point.sequence + 1
        with closing(sqlite3.connect(self.journal.path)) as conn, conn:
            conn.execute("INSERT INTO events VALUES (?,?,?,?)", (sequence, raw, self.point.head, head))
        self.point = JournalPoint(root=self.root_sha, head=head, sequence=sequence)

    def submit(self, identifier="fixture-paper", *, revision=1, previous=None, origin="real"):
        pdf = self.journal.directory / f"{identifier}-{revision}.pdf"
        make_pdf(pdf, f"{identifier}-{revision}")
        source = prepare_source(self.journal.directory, pdf, {
            "title": "Synthetic fixture PDF", "description": "Generated specifically for B1",
            "provenance": "Disposable lab", "reuse_basis": "Synthetic fixture only", "origin": origin,
            "reviewer": "reviewer",
        })
        return self.append(Event(
            root=self.root_sha, actor="submitter", target=Reference(id=identifier, revision=revision),
            signed_at=now(), subject=previous.digest if previous else None,
            change_reason="Synthetic source revision" if previous else None, payload=source,
        ))

    def review(self, submission, decision="approved"):
        workflow, _, _ = self.journal.read()
        packet = workflow.packet("source_review", submission.target, "reviewer")
        return Event(
            root=self.root_sha, actor="reviewer", target=submission.target, signed_at=now(),
            subject=packet["subject"], packet_sha256=sha(review_canonical(packet)),
            payload=SourceReview(
                decision=decision, comments="Synthetic checklist",
                reason=None if decision == "approved" else "Synthetic denial reason",
                checklist=SourceChecklist.model_validate(dict.fromkeys(SourceChecklist.model_fields, True)),
            ),
        )

    def clone(self):
        name = f"copy-{uuid4().hex}"
        shutil.copytree(self.journal.directory, self.area / "journals" / name)
        return name


class Scenario:
    def __init__(self, endpoints):
        self.endpoints = endpoints
        self.admin = endpoints["admin"]
        self.cohort = uuid4()
        self.publisher_key = Ed25519PrivateKey.generate()
        self.custodian_key = Ed25519PrivateKey.generate()
        self.custodian = Custodian(endpoints["custodian"])
        self.journal = SyntheticJournal(self.admin.area)
        self.pins = []
        owner = uuid4()
        self.scopes = (Scope(owner_id=owner, project_id=uuid4()), Scope(owner_id=owner, project_id=uuid4()),
                       Scope(owner_id=uuid4(), project_id=uuid4()))
        self.scope = self.scopes[0]
        self.importer = Importer(endpoints["importer"], self.scope)
        with self.admin.connect() as conn:
            conn.execute("TRUNCATE stage_b1.cohorts CASCADE")
            conn.execute("INSERT INTO stage_b1.cohorts (cohort_id,custodian_key) VALUES (%s,%s)",
                         (self.cohort, public_key(self.custodian_key)))
            for slot, scope in enumerate(self.scopes, start=1):
                conn.execute("INSERT INTO stage_b1.projects VALUES (%s,%s,%s,'owner')", (*scope.keys, self.cohort))
                for role in ("runtime", "worker"):
                    login = self.endpoints[f"{role}_{slot}"].parameters()["user"]
                    conn.execute("INSERT INTO stage_b1.role_scopes VALUES (%s,%s,%s)", (login, *scope.keys))

    def next_pin(self, *, point=None, key=None, succession=False, **changes):
        start = now() - timedelta(seconds=1)
        values = dict(cohort_id=self.cohort, journal=point or self.journal.point, generation=len(self.pins) + 1,
                      publisher=public_key(key or self.publisher_key),
                      previous=self.pins[-1].journal if self.pins else None, succession=succession,
                      effective_at=start, expires_at=start + timedelta(minutes=4))
        return Pin(**(values | changes))

    def pin_current(self, **changes):
        pin = self.next_pin(**changes)
        self.custodian.publish(pin)
        self.pins.append(pin)
        return pin

    def snapshot(self, name=None, *, pins=None, observed=None):
        return read_current(self.admin.area, name or self.journal.name,
                            tuple(self.pins if pins is None else pins), observed or now())

    def bind(self, submitted, *, scope=None, **changes):
        values = dict(scope=scope or self.scope, document_id=uuid4(), root=submitted.root, source_id=submitted.target.id,
                      revision=submitted.target.revision, file_sha256=submitted.payload.file_sha256,
                      size=submitted.payload.size, owner_actor="owner", binding_actor="binder",
                      rights_digest=digest(b"test-only permission"), purposes=("library_evidence", "preview"),
                      effective_at=now()-timedelta(seconds=5), expires_at=now()+timedelta(minutes=5))
        binding = DocumentBinding(**(values | changes))
        with self.admin.connect() as conn:
            conn.execute("INSERT INTO stage_b1.documents VALUES (%s,%s,%s,%s)",
                         (*binding.scope.keys, binding.document_id, Jsonb(binding.model_dump(mode="json"))))
        return binding

    def grant(self, binding, *, purposes=None):
        snapshot = self.snapshot()
        assert isinstance(snapshot, VerifiedSnapshot)
        return make_grant(snapshot, binding, uuid4(), purposes or binding.purposes)

    def projection(self, *grants, **changes):
        pin = self.pins[-1]
        values = dict(scope=self.scope, cohort_id=self.cohort, journal=pin.journal,
                      pin_generation=pin.generation, publisher=pin.publisher, epoch=1, predecessor=None,
                      effective_at=now()-timedelta(seconds=1), expires_at=pin.expires_at,
                      grants=tuple(sorted(grants, key=lambda row: row.source_id)))
        return Projection(**(values | changes))

    def apply(self, payload):
        return self.importer.import_projection(sign_projection(payload, self.publisher_key), self.journal.name)

    def denial(self, *, epoch=0, predecessor=None, **changes):
        values = dict(scope=self.scope, cohort_id=self.cohort, expected_epoch=epoch, predecessor=predecessor,
                      effective_at=now()-timedelta(seconds=1), expires_at=now()+timedelta(minutes=1),
                      reason="rights_withdrawn", notice_digest=digest(uuid4().bytes), suspend_all=True, targets=())
        return Denial(**(values | changes))

    def suspend(self, payload):
        return self.importer.suspend(sign_denial(payload, self.custodian_key))


def read_endpoints(value):
    return {name: Endpoint(**row) for name, row in json.loads(value).items()}
