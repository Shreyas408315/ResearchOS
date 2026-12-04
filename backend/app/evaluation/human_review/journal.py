import hashlib
import json
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from app.services.research_pdf import PdfFailure, normalize_text, read_pdf

from .records import DecisionRecord, Root, SignedEvent, Source, canonical, sha
from .workflow import Workflow, require

NAMESPACE = "human-review@researchos.local"
BASELINES = ("retrieval-v1.json", "retrieval-expanded-v1.json", "validation-review-v1.json")
DATASETS = Path(__file__).resolve().parents[3] / "evaluation" / "datasets"

SCHEMA = """
CREATE TABLE root (id INTEGER PRIMARY KEY CHECK (id = 1), data BLOB NOT NULL, digest TEXT NOT NULL);
CREATE TABLE events (sequence INTEGER PRIMARY KEY, data BLOB NOT NULL,
                     previous TEXT NOT NULL, digest TEXT NOT NULL UNIQUE);
CREATE TRIGGER root_lock_update BEFORE UPDATE ON root BEGIN SELECT RAISE(ABORT, 'immutable root'); END;
CREATE TRIGGER root_lock_delete BEFORE DELETE ON root BEGIN SELECT RAISE(ABORT, 'immutable root'); END;
CREATE TRIGGER events_lock_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'append-only events'); END;
CREATE TRIGGER events_lock_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'append-only events'); END;
"""


def file_digest(path: Path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def baseline_hashes():
    return {name: file_digest(DATASETS / name) for name in BASELINES}


def sign(event, key):
    result = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key), "-n", NAMESPACE],
                            input=canonical(event), stdout=subprocess.PIPE, check=False)
    require(result.returncode == 0, "OpenSSH could not sign the event")
    return SignedEvent(event=event, signature=result.stdout.decode("ascii"))


def _verify(envelope, principal, temporary):
    signer = temporary / "allowed-signers"
    signature = temporary / "event.sig"
    signer.write_text(f"{principal.id} {principal.key}\n", encoding="ascii")
    signature.write_text(envelope.signature + "\n", encoding="ascii")
    result = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", str(signer), "-I", principal.id,
                             "-n", NAMESPACE, "-s", str(signature)], input=canonical(envelope.event),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=10)
    require(result.returncode == 0, "Signature does not match the enrolled public key")


def original_path(directory, source):
    return directory / "evidence" / f"{source.file_sha256}.{source.file_type}"


def verify_original(path, source):
    require(path.is_file() and path.stat().st_size == source.size and file_digest(path) == source.file_sha256,
            "Original evidence file is missing or its fingerprint differs")


def extract(path, file_type):
    try:
        if file_type == "pdf":
            pages = read_pdf(path)["pages"]
            return {"physical_pages": len(pages), "extraction_status": "extracted", "pages": pages}
        content = normalize_text(path.read_text(encoding="utf-8-sig"))
        if content and len(content) <= 240_000:
            return {"physical_pages": None, "extraction_status": "extracted", "pages": [content]}
    except (PdfFailure, UnicodeError):
        pass
    return {"physical_pages": None, "extraction_status": "failed", "pages": []}


def read_source_bytes(path):
    file_type = path.suffix.lower().removeprefix(".")
    require(file_type in ("pdf", "txt"), "Source must be PDF or UTF-8 text")
    with path.open("rb") as stream:
        raw = stream.read(25 * 1024 * 1024 + 1)
    require(0 < len(raw) <= 25 * 1024 * 1024, "Source file size is outside the local review limit")
    return raw, file_type


def prepare_source(directory, path, metadata, *, source_type=Source):
    raw, file_type = read_source_bytes(path)
    evidence_dir = directory / "evidence"
    require((directory / "journal.sqlite3").is_file(), "Review journal is not initialized")
    evidence_dir.mkdir(exist_ok=True)
    fingerprint = sha(raw)
    original = evidence_dir / f"{fingerprint}.{file_type}"
    try:
        with original.open("xb") as output:
            output.write(raw)
    except FileExistsError:
        require(file_digest(original) == fingerprint, "An archived source conflicts with its fingerprint")
    return source_type.model_validate(dict(metadata, file_sha256=fingerprint, size=len(raw), file_type=file_type,
                                           **extract(original, file_type)))


def _receipt(previous, data):
    return sha(bytes.fromhex(previous) + data)


class Journal:
    def __init__(self, directory: Path):
        self.directory = directory
        self.path = directory / "journal.sqlite3"

    def initialize(self, root: Root):
        self.directory.mkdir(parents=True, exist_ok=True)
        require(root.baseline == baseline_hashes(), "Root must pin the existing baseline datasets")
        with self.path.open("xb"):
            pass
        data = canonical(root)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.executescript(SCHEMA)
            conn.execute("INSERT INTO root VALUES (1, ?, ?)", (data, sha(data)))
        return sha(data)

    def _connect(self, *, write):
        uri = f"{self.path.resolve().as_uri()}?mode={'rw' if write else 'ro'}"
        return sqlite3.connect(uri, uri=True, timeout=20)

    def _replay(self, conn, temporary, at_head=None):
        row = conn.execute("SELECT data, digest FROM root WHERE id = 1").fetchone()
        require(row and row[1] == sha(row[0]), "Journal root fingerprint mismatch")
        root_data, root_hash = row
        root = Root.model_validate_json(root_data)
        require(root.baseline == baseline_hashes(), "An original benchmark file has changed")
        synthetic = json.loads((DATASETS / "retrieval-v1.json").read_bytes())
        workflow = Workflow(root, root_hash, synthetic)
        head = root_hash
        receipts = {}
        if head == at_head:
            return workflow, head, receipts
        verified_sources = set()
        for expected, (sequence, data, previous, digest) in enumerate(
            conn.execute("SELECT sequence, data, previous, digest FROM events ORDER BY sequence"), start=1,
        ):
            require((sequence, previous, digest) == (expected, head, _receipt(head, data)), "Broken journal chain")
            envelope = SignedEvent.model_validate_json(data)
            self._verify_actor(workflow, envelope, temporary)
            source = envelope.event.payload
            if isinstance(source, Source) and (source.file_sha256, source.file_type, source.size) not in verified_sources:
                verify_original(original_path(self.directory, source), source)
                verified_sources.add((source.file_sha256, source.file_type, source.size))
            workflow.apply(envelope.event)
            head = digest
            receipts[envelope.event.digest] = head
            if head == at_head:
                break
        require(at_head is None or at_head == head, "Pinned journal head is missing")
        return workflow, head, receipts

    @staticmethod
    def _verify_actor(workflow, envelope, temporary):
        principal = workflow.roster.get(envelope.event.actor)
        require(principal is not None, "Event actor is absent from the enrolled human roster")
        _verify(envelope, principal, temporary)
        if isinstance(envelope.event.payload, DecisionRecord):
            require(envelope.event.subject, "Signed decision is missing its review subject")

    def read(self, *, at_head=None):
        with closing(self._connect(write=False)) as conn, TemporaryDirectory() as temporary:
            conn.execute("BEGIN")
            return self._replay(conn, Path(temporary), at_head=at_head)

    def append(self, envelopes):
        with closing(self._connect(write=True)) as conn, conn, TemporaryDirectory() as directory:
            conn.execute("BEGIN IMMEDIATE")
            temporary = Path(directory)
            workflow, head, receipts = self._replay(conn, temporary)
            sequence = len(receipts)
            for envelope in envelopes:
                event = envelope.event
                self._verify_actor(workflow, envelope, temporary)
                if isinstance(event.payload, Source):
                    source = event.payload
                    path = original_path(self.directory, source)
                    verify_original(path, source)
                    actual = extract(path, source.file_type)
                    require(actual == source.model_dump(include=set(actual), mode="json"),
                            "Signed extraction does not match the archived original")
                workflow.apply(event)
                data = canonical(envelope)
                digest = _receipt(head, data)
                sequence += 1
                conn.execute("INSERT INTO events VALUES (?, ?, ?, ?)", (sequence, data, head, digest))
                head = digest
            return head
