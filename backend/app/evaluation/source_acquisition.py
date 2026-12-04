"""Local publication intake and reviewer recruitment status. All approvals live in human_review."""

import argparse
import csv
import json
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from app.evaluation.dataset import Identifier, PageNumber, Record

from .human_review.__main__ import output
from .human_review.journal import Journal, extract, file_digest, prepare_source, read_source_bytes
from .human_review.provenance import Publication, SHAREABLE, Text
from .human_review.records import AcquiredSource, Hash, Reference, now, sha
from .human_review.workflow import require

ROLES = ("source_reviewer", "question_reviewer", "adjudicator")


class IntakeFile(Record):
    sha256: Hash
    file_type: Literal["pdf", "txt"]
    size: Annotated[int, Field(gt=0, le=25 * 1024 * 1024)]
    physical_pages: PageNumber | None
    extraction_status: Literal["extracted", "failed"]

    def relative_path(self):
        return Path("files") / f"{self.sha256}.{self.file_type}"


class Candidate(Record):
    id: Identifier
    publication: Publication
    submitted_at: AwareDatetime
    file: IntakeFile | None

    @property
    def duplicate_keys(self):
        keys = self.publication.duplicate_keys()
        if self.file:
            keys["SHA-256"] = self.file.sha256
        return keys

    def matches(self, source):
        return (isinstance(source, AcquiredSource) and self.file and source.file_sha256 == self.file.sha256
                and source.publication == self.publication)


class Prospect(Record):
    id: Identifier
    full_name: Text
    affiliation: Text
    expertise: Text
    research_reading_experience: Text
    contact: Text
    conflict_declaration: Text
    independent_review_agreement: Literal["pending", "agreed"]
    role: Literal["source_reviewer", "question_reviewer", "adjudicator"]
    status: Literal["prospect", "confirmed"]

    @model_validator(mode="after")
    def confirmation(self):
        if self.status == "confirmed" and self.independent_review_agreement != "agreed":
            raise ValueError("A confirmed prospect must explicitly agree to independent review")
        return self


class Intake:
    def __init__(self, directory: Path):
        self.directory = directory
        self.path = directory / "intake.sqlite3"

    @staticmethod
    def _records(conn):
        return [Candidate.model_validate_json(row[0]) for row in conn.execute("SELECT record FROM candidates ORDER BY id")]

    def records(self):
        if not self.path.exists():
            return []
        uri = f"{self.path.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            return self._records(conn)

    def register(self, identifier, publication, path=None, *, update=False):
        require(path is None or publication.permission_class in SHAREABLE,
                "Only a documented shareable file can be copied into this intake")
        raw, file_type = read_source_bytes(path) if path is not None else (None, None)
        if file_type == "pdf":
            require(raw.startswith(b"%PDF-"), "Supplied PDF does not contain a PDF header")
        fingerprint = sha(raw) if raw is not None else None
        self.directory.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=15)) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS candidates (id TEXT PRIMARY KEY, record TEXT NOT NULL)")
            conn.execute("BEGIN IMMEDIATE")
            records = self._records(conn)
            existing = next((row for row in records if row.id == identifier), None)
            require((existing is not None) == update, "Use a new ID or explicitly update an existing candidate")
            keys = publication.duplicate_keys()
            if fingerprint:
                keys["SHA-256"] = fingerprint
            for other in records:
                if other.id != identifier:
                    overlap = keys.items() & other.duplicate_keys.items()
                    require(not overlap, "Duplicate candidate by " + ", ".join(sorted(field for field, _ in overlap)))
            local_file = self._stage(raw, file_type, fingerprint) if raw is not None else None
            row = Candidate(id=identifier, publication=publication, file=local_file,
                            submitted_at=existing.submitted_at if existing else now())
            conn.execute("INSERT INTO candidates VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET record=excluded.record",
                         (row.id, row.model_dump_json()))
            return row

    def _stage(self, raw, file_type, fingerprint):
        path = self.directory / "files" / f"{fingerprint}.{file_type}"
        path.parent.mkdir(exist_ok=True)
        try:
            with path.open("xb") as stream:
                stream.write(raw)
        except FileExistsError:
            require(file_digest(path) == fingerprint, "Intake original differs from its content fingerprint")
        extracted = extract(path, file_type)
        return IntakeFile(sha256=fingerprint, file_type=file_type, size=len(raw),
                          **{key: extracted[key] for key in ("physical_pages", "extraction_status")})

    def original(self, file):
        path = self.directory / file.relative_path()
        require(path.is_file() and path.stat().st_size == file.size and file_digest(path) == file.sha256,
                "Intake file SHA-256 mismatch")
        return path

    def draft(self, journal, identifier, actor, reviewer, reason=None):
        row = next((row for row in self.records() if row.id == identifier), None)
        require(row is not None, "Candidate is absent from intake")
        require(row.file is not None and row.file.extraction_status == "extracted"
                and row.publication.permission_class in SHAREABLE, "Candidate lacks a reusable, readable original")
        path = self.original(row.file)
        workflow, _, _ = journal.read()
        require(workflow.root.acquisition_required, "Initialize a human-review cohort with --acquisition-required")
        workflow.role(actor, "submitter")
        workflow.role(reviewer, "source_reviewer")
        require(actor != reviewer, "Source submitters cannot review their work")
        history = workflow.sources.get(identifier, ())
        parent = history[-1].submission if history else None
        if parent:
            require(reason and parent.actor == actor, "The original submitter must explain the new revision")
        else:
            require(reason is None, "An initial candidate submission has no revision reason")
        publication = row.publication
        source = prepare_source(journal.directory, path, {
            "title": publication.title,
            "description": f"{publication.venue} ({publication.publication_year})",
            "provenance": str(publication.original_source_url),
            "owner": ", ".join(publication.authors),
            "reuse_basis": publication.licence,
            "origin": "real",
            "reviewer": reviewer,
            "publication": publication,
        }, source_type=AcquiredSource)
        return {
            "root": workflow.root_hash, "actor": actor,
            "target": Reference(id=row.id, revision=len(history) + 1).model_dump(mode="json"),
            "subject": parent.digest if parent else None, "change_reason": reason,
            "payload": source.model_dump(mode="json"),
        }


def csv_records(path, columns):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames and len(reader.fieldnames) == len(set(reader.fieldnames))
                and set(reader.fieldnames) == set(columns), "CSV headers must match the supplied template")
        rows = list(reader)
    require(all(None not in row and None not in row.values() for row in rows), "CSV entries must match the header")
    return rows


def candidate_input(path):
    if path.suffix.lower() == ".json":
        row = json.loads(path.read_text(encoding="utf-8-sig"))
    else:
        rows = csv_records(path, ("id", *Publication.model_fields))
        require(len(rows) == 1, "Register one candidate per submission")
        row = {key: value.strip() for key, value in rows[0].items() if value.strip()}
        if "authors" in row:
            row["authors"] = row["authors"].split("|")
    return row.pop("id"), Publication.model_validate(row)


def reviewer_status(path, workflow):
    people = [Prospect.model_validate(row) for row in csv_records(path, Prospect.model_fields)] if path else []
    require(len(people) == len({row.id for row in people})
            and len(people) == len({row.contact.casefold() for row in people}),
            "Duplicate reviewer prospect ID or contact")
    enrolled = workflow.roster.values() if workflow else ()
    return {
        "kind": "reviewer_recruitment_status",
        "confirmed": sum(row.status == "confirmed" for row in people),
        "prospects": sum(row.status == "prospect" for row in people),
        "roles": {role: {
            "prospects": sum(row.status == "prospect" and row.role == role for row in people),
            "confirmed_interest": sum(row.status == "confirmed" and row.role == role for row in people),
            "enrolled": sum(role in principal.roles for principal in enrolled),
        } for role in ROLES},
    }


def candidate_snapshot(records, workflow):
    rows = []
    for row in records:
        versions = workflow.sources.get(row.id, ()) if workflow else ()
        current = versions[-1] if versions and row.matches(versions[-1].submission.payload) else None
        publication = row.publication.model_dump(mode="json")
        publication["authors"] = " | ".join(publication["authors"])
        rows.append({
            "id": row.id, **publication,
            "local_file_path": row.file.relative_path().as_posix() if row.file else None,
            "sha256": row.file.sha256 if row.file else None, "file_type": row.file.file_type if row.file else None,
            "physical_pages": row.file.physical_pages if row.file else None,
            "extraction_status": row.file.extraction_status if row.file else None,
            "submission_date": row.submitted_at.isoformat(),
            "assigned_source_reviewer": current.submission.payload.reviewer if current else None,
            "submitted_to_review": current is not None,
            "approval_status": workflow.source_status(current) if current else "pending_review",
        })
    return rows


def source_status(rows, workflow):
    return {
        "kind": "source_acquisition_status",
        "review_journal_connected": workflow is not None,
        "candidate_documents": len(rows),
        "obtained_readable_documents": sum(row["extraction_status"] == "extracted" for row in rows),
        "topics": {topic: sum(row["topic_group"] == topic for row in rows)
                   for topic in ("ai_ml_nlp", "rag_llm_agents")},
        "permission_classifications": {permission: sum(row["permission_class"] == permission for row in rows)
                                       for permission in sorted({row["permission_class"] for row in rows})},
        "awaiting_submission": sum(not row["submitted_to_review"] for row in rows),
        "approval_status": {status: sum(row["approval_status"] == status for row in rows)
                            for status in ("pending_review", "approved", "rejected", "needs_revision")},
        "registered_questions": len(workflow.questions) if workflow else 0,
        "independently_approved_questions": sum(workflow.question_status(versions[-1]) == "approved"
                                                for versions in workflow.questions.values()) if workflow else 0,
        "unresolved_disagreements": sum(workflow.question_status(versions[-1]) == "disputed"
                                       for versions in workflow.questions.values()) if workflow else 0,
    }


def _csv_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def write_report(out, rows, sources, reviewers):
    fields = ("id", *Publication.model_fields, "local_file_path", "sha256", "file_type", "physical_pages",
              "extraction_status", "submission_date", "assigned_source_reviewer", "submitted_to_review",
              "approval_status")
    out.mkdir(parents=True, exist_ok=True)
    with (out / "candidate-sources.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows({key: _csv_cell(value) for key, value in row.items()} for row in rows)
    output(out / "source-intake-status.json", sources)
    output(out / "reviewer-recruitment-status.json", reviewers)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path("../.local/retrieval-evaluation/source-acquisition"))
    commands = parser.add_subparsers(dest="command", required=True)
    register = commands.add_parser("register")
    register.add_argument("--record", type=Path, required=True)
    register.add_argument("--file", type=Path)
    register.add_argument("--update", action="store_true")
    draft = commands.add_parser("draft")
    draft.add_argument("--cohort", type=Path, required=True)
    draft.add_argument("--id", required=True)
    draft.add_argument("--actor", required=True)
    draft.add_argument("--reviewer", required=True)
    draft.add_argument("--reason")
    draft.add_argument("--out", type=Path, required=True)
    report = commands.add_parser("status")
    report.add_argument("--cohort", type=Path)
    report.add_argument("--prospects", type=Path)
    report.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    intake = Intake(args.workspace)
    try:
        if args.command == "register":
            identifier, publication = candidate_input(args.record)
            row = intake.register(identifier, publication, args.file, update=args.update)
            print(f"{row.id} recorded in source intake.")
        elif args.command == "draft":
            output(args.out, intake.draft(Journal(args.cohort), args.id, args.actor, args.reviewer, args.reason))
        else:
            workflow, _, _ = Journal(args.cohort).read() if args.cohort else (None, None, None)
            require(workflow is None or workflow.root.acquisition_required,
                    "Use an acquisition-enabled human-review cohort")
            records = intake.records()
            for row in records:
                if row.file:
                    intake.original(row.file)
            rows = candidate_snapshot(records, workflow)
            write_report(args.out, rows, source_status(rows, workflow), reviewer_status(args.prospects, workflow))
    except (ValueError, OSError, KeyError, AttributeError, sqlite3.Error, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Source acquisition: {exc}\n")


if __name__ == "__main__":
    main()
