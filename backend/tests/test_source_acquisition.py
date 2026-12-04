import csv
import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.evaluation.human_review.__main__ import run
from app.evaluation.human_review.journal import Journal, baseline_hashes, prepare_source, sign
from app.evaluation.human_review.provenance import Publication
from app.evaluation.human_review.records import Event, Reference, Root, SourceChecklist, SourceReview, now
from app.evaluation.human_review.reporting import verify_manifest
from app.evaluation.source_acquisition import (
    Intake, Prospect, candidate_input, candidate_snapshot, reviewer_status, source_status, write_report,
)
from test_human_review import EXCERPT, SOURCE_META, Scenario, checklist, roster_and_keys


def publication(**updates):
    data = {
        "title": "Controlled intake test fixture",
        "authors": ["Fixture author"],
        "publication_year": 2024,
        "venue": "Fixture proceedings",
        "topic_group": "rag_llm_agents",
        "doi": "10.12345/test-paper",
        "arxiv_id": "2401.01234v2",
        "discovery_source": "Fixture catalogue",
        "discovery_url": "https://example.org/search",
        "original_source_url": "https://example.org/record",
        "full_text_url": "https://example.org/paper.txt",
        "permission_class": "open_license_verified",
        "licence": "CC BY 4.0",
        "permission_reference": "https://example.org/reuse",
        "permission_evidence": "The fixture record declares the licence for this exact file",
        "reuse_scope": "Attributed excerpts for private evaluation",
        "provenance_notes": "Fixture with a known passage",
    }
    return Publication.model_validate({**data, **updates})


@pytest.fixture
def intake(tmp_path):
    return Intake(tmp_path / "intake")


@pytest.fixture
def raw(tmp_path):
    path = tmp_path / "paper.txt"
    path.write_text(EXCERPT, encoding="utf-8")
    return path


@pytest.fixture
def cohort(tmp_path, roster_and_keys):
    class Cohort(Scenario):
        def __init__(self):
            roster, self.keys = roster_and_keys
            self.journal = Journal(tmp_path / "cohort")
            self.root = Root(dataset_version="acquisition-test", baseline=baseline_hashes(),
                             roster=roster, acquisition_required=True)
            self.root_hash = self.journal.initialize(self.root)
            self.source = Reference(id="source", revision=1)
            self.question = Reference(id="question", revision=1)

    return Cohort()


def register_signed_source(intake, cohort, raw):
    row = intake.register("source", publication(), raw)
    draft = intake.draft(cohort.journal, "source", "author", "source-reader")
    event = Event.model_validate({**draft, "signed_at": now()})
    cohort.journal.append([sign(event, cohort.keys["author"])])
    return row


def source_decision(cohort, status):
    payload = SourceReview(decision=status, checklist=checklist(SourceChecklist, status == "approved"),
                           comments="Recorded the exact publication and permission evidence",
                           reason="Restricted reuse" if status == "rejected" else None)
    cohort.append(cohort.decision(cohort.source, "source-reader", payload))


def test_register_from_editable_csv_and_stage_present_file(intake, raw, tmp_path):
    seed = publication().model_dump(mode="json")
    seed["authors"] = "Fixture author | Second author"
    path = tmp_path / "manual-row.csv"
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["id", *seed])
        writer.writeheader()
        writer.writerow({"id": "source", **seed})
    identifier, metadata = candidate_input(path)
    row = intake.register(identifier, metadata, raw)
    assert row.publication.authors == ("Fixture author", "Second author")
    assert intake.original(row.file).read_bytes() == raw.read_bytes()
    assert intake.records() == [row]
    assert candidate_snapshot([row], None)[0]["approval_status"] == "pending_review"


@pytest.mark.parametrize("missing", ["provenance_notes", "discovery_url", "original_source_url",
                                     "licence", "permission_evidence", "permission_reference", "reuse_scope"])
def test_incomplete_provenance_or_permission_is_rejected(missing):
    with pytest.raises(ValidationError):
        publication(**{missing: None})


@pytest.mark.parametrize("classification", ["restricted_or_paywalled", "permission_unclear",
                                            "personal_evaluation_only"])
def test_nonshareable_sources_stay_discovery_only(intake, raw, classification):
    details = publication(permission_class=classification)
    with pytest.raises(ValueError, match="shareable"):
        intake.register("source", details, raw)
    row = intake.register("source", details)
    assert row.file is None
    assert not (intake.directory / "files").exists()


@pytest.mark.parametrize(("field", "duplicate"), [
    ("doi", "https://doi.org/10.12345/TEST-PAPER"),
    ("arxiv_id", "2401.01234v3"),
    ("original_source_url", "https://example.org/record/"),
])
def test_duplicate_identifiers_block_alternate_candidates(intake, field, duplicate):
    intake.register("source", publication())
    new_fields = {"doi": None, "arxiv_id": None, "original_source_url": "https://example.org/another", field: duplicate}
    with pytest.raises(ValueError, match="Duplicate candidate"):
        intake.register("other", publication(**new_fields))
    assert len(intake.records()) == 1


def test_duplicate_hash_blocks_same_bytes_under_new_identifiers(intake, raw):
    intake.register("source", publication(), raw)
    distinct = publication(doi="10.12345/different", arxiv_id=None, original_source_url="https://example.com/other")
    with pytest.raises(ValueError, match="SHA-256"):
        intake.register("other", distinct, raw)


def test_discovery_record_can_be_updated_when_full_text_is_available(intake, raw):
    row = intake.register("source", publication(permission_class="permission_unclear"))
    found = intake.register("source", publication(), raw, update=True)
    assert row.submitted_at == found.submitted_at
    assert found.file.extraction_status == "extracted"
    assert len(intake.records()) == 1


def test_pdf_must_be_full_text_not_html(intake, tmp_path):
    fake = tmp_path / "download.pdf"
    fake.write_text("<html>sign in to view paper</html>", encoding="utf-8")
    with pytest.raises(ValueError, match="PDF header"):
        intake.register("source", publication(), fake)


def test_draft_refuses_tampered_original_and_self_assignment(intake, cohort, raw):
    row = intake.register("source", publication(), raw)
    with pytest.raises(ValueError, match="cannot review"):
        intake.draft(cohort.journal, "source", "author", "author")
    intake.original(row.file).write_text("Changed", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        intake.draft(cohort.journal, "source", "author", "source-reader")


def test_signed_source_approval_and_two_independent_question_reviews(intake, cohort, raw, tmp_path):
    row = register_signed_source(intake, cohort, raw)
    workflow, _, _ = cohort.journal.read()
    snapshot = candidate_snapshot([row], workflow)
    assert snapshot[0]["submitted_to_review"] and snapshot[0]["approval_status"] == "pending_review"
    packet = workflow.packet("source_review", cohort.source, "source-reader")
    assert packet["sources"][0]["source"]["publication"]["permission_evidence"]
    with pytest.raises(ValueError, match="registration requires approved real sources"):
        cohort.submit(cohort.question, cohort.question_payload())
    source_decision(cohort, "approved")
    workflow, _, _ = cohort.journal.read()
    rows = candidate_snapshot([row], workflow)
    statuses = source_status(rows, workflow)
    assert statuses["approval_status"]["approved"] == 1
    assert statuses["registered_questions"] == 0
    assert cohort.artifact()["eligible_sources"] == []
    changed = intake.register("source", publication(licence="Updated terms"), raw, update=True)
    assert candidate_snapshot([changed], workflow)[0]["approval_status"] == "pending_review"
    cohort.submit(cohort.question, cohort.question_payload())
    vote = cohort.vote("reader-a")
    cohort.append(vote)
    with pytest.raises(ValueError, match="already exists"):
        cohort.append(vote)
    assert cohort.artifact()["eligible_questions"] == []
    cohort.append(cohort.vote("reader-b"))
    manifest = cohort.artifact()
    assert manifest["eligible_questions"][0]["id"] == "question"
    write_report(tmp_path / "report", rows, statuses, reviewer_status(None, workflow))
    with pytest.raises(ValueError, match="Manifest does not match"):
        verify_manifest(cohort.journal, statuses, expected_root=cohort.root_hash, expected_head=manifest["head_sha256"])


def test_rejected_source_blocks_question_registration(intake, cohort, raw):
    register_signed_source(intake, cohort, raw)
    source_decision(cohort, "rejected")
    with pytest.raises(ValueError, match="registration requires approved real sources"):
        cohort.submit(cohort.question, cohort.question_payload())


def test_older_source_draft_cannot_bypass_strict_cohort_or_make_synthetic_count(cohort, raw):
    source = prepare_source(cohort.journal.directory, raw, {**SOURCE_META, "origin": "synthetic"})
    with pytest.raises(ValueError, match="requires signed acquisition provenance"):
        cohort.submit(cohort.source, source)
    assert cohort.artifact()["eligible_sources"] == []


def test_human_review_draft_entry_points_apply_the_cohort_gates(intake, cohort, raw, tmp_path):
    register_signed_source(intake, cohort, raw)
    metadata = tmp_path / "question.json"
    metadata.write_text(cohort.question_payload().model_dump_json(), encoding="utf-8")
    args = SimpleNamespace(command="question-draft", workspace=cohort.journal.directory, metadata=metadata,
                           id="question", revision=1, actor="author", reason=None, out=tmp_path / "draft.json")
    with pytest.raises(ValueError, match="requires approved real sources"):
        run(args)
    args.command = "source-draft"
    with pytest.raises(ValueError, match="Use the source acquisition CLI"):
        run(args)
    assert not args.out.exists()


def test_prospect_validation_keeps_contacts_and_confirmations_out_of_roster(cohort, tmp_path):
    path = tmp_path / "private-prospects.csv"
    data = {
        "id": "candidate-one", "full_name": "Test candidate", "affiliation": "Fixture group",
        "expertise": "IR", "research_reading_experience": "Methods review", "contact": "test@example.org",
        "conflict_declaration": "None disclosed", "independent_review_agreement": "agreed",
        "role": "question_reviewer", "status": "confirmed",
    }
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=Prospect.model_fields)
        writer.writeheader()
        writer.writerow(data)
    workflow, _, _ = cohort.journal.read()
    status = reviewer_status(path, workflow)
    assert status["roles"]["question_reviewer"]["confirmed_interest"] == 1
    assert status["roles"]["question_reviewer"]["enrolled"] == 4
    assert status["roles"]["adjudicator"]["enrolled"] == 2
    assert "test@example.org" not in json.dumps(status) and "candidate-one" not in workflow.roster
    with pytest.raises(ValidationError):
        Prospect.model_validate({**data, "independent_review_agreement": "pending"})
    with pytest.raises(ValidationError):
        Prospect.model_validate({**data, "conflict_declaration": ""})
    with pytest.raises(ValidationError):
        Prospect.model_validate({**data, "role": "question_reviewer,adjudicator"})
