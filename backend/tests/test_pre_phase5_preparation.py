import pytest
from pydantic import ValidationError

from app.evaluation.pre_phase5_preparation import (
    CandidatePaper, DraftQuestion, source_index, validate_draft, validate_metadata,
)
from test_source_acquisition import publication


def paper(**updates):
    data = {
        "id": "fixture", "publication": publication(),
        "local_pdf_path": "preparation/sources/fixture.pdf", "sha256": "f" * 64, "file_size": 100,
        "page_count": 1, "selection_reason": "Traceable evidence", "document_quality": "Readable PDF",
        "suggested_question_areas": ["Evaluation"], "reviewer_attention": "Check evidence scope",
    }
    return CandidatePaper.model_validate({**data, **updates})


def draft(**updates):
    data = {
        "id": "prep-001", "question": "What was recorded?",
        "source_candidate_ids": ["fixture"], "source_publication_titles": [publication().title],
        "expected_answer": "The deadline was recorded.",
        "expected_facts": [{"text": "The authors recorded the deadline.", "citations": ["e1"]}],
        "evidence": [{"id": "e1", "candidate_id": "fixture", "page": 1, "section": "Methods",
                      "excerpt": "deadline", "start": 4, "end": 12}],
        "expected_citations": ["e1"], "category": "direct_factual", "answerability": "answerable",
        "difficulty": "basic", "qualifiers": ["Applies to the cited study"],
        "reviewer_notes": "Confirm the claim in the original paragraph.",
    }
    return DraftQuestion.model_validate({**data, **updates})


@pytest.mark.parametrize("field", ["doi", "arxiv_id", "sha256"])
def test_duplicate_source_identity_is_rejected(field):
    original = paper()
    details = {"doi": "10.12345/different", "arxiv_id": "2401.32345v1", "original_source_url": "https://example.org/second"}
    if field != "sha256":
        details[field] = getattr(original.publication, field)
    another = paper(id="second", publication=publication(**details),
                    sha256=original.sha256 if field == "sha256" else "a" * 64)
    with pytest.raises(ValueError, match="duplicate"):
        source_index([original, another])


def test_bibliographic_checks_detect_mislabeled_original():
    source = paper()
    title = source.publication.title
    validate_metadata(source, [f"{title} Fixture author 2024"])
    for page in (f"{title} Anonymous 2024", f"{title} Fixture author 2020", "Wrong title Fixture author 2024"):
        with pytest.raises(ValueError, match="mismatch"):
            validate_metadata(source, [page])


def test_exact_offsets_and_every_expected_fact_are_verified():
    annotation = draft()
    indexed = {"fixture": paper()}
    pages = {"fixture": ["The deadline was recorded."]}
    validate_draft(annotation, indexed, pages)
    with pytest.raises(ValueError, match="does not match"):
        validate_draft(annotation, indexed, {"fixture": ["The date was recorded."]})
    with pytest.raises(ValueError, match="does not exist"):
        validate_draft(annotation, indexed, {"fixture": []})
    audit = draft(expected_facts=[{"text": "An unsupported claim", "citations": ["unknown"]}])
    with pytest.raises(ValueError, match="fact citations"):
        validate_draft(audit, indexed, pages)


def test_multidocument_questions_require_evidence_from_all_sources():
    old = paper()
    other = paper(id="second", publication=publication(title="Second document"))
    annotation = draft(source_candidate_ids=["fixture", "second"],
                       source_publication_titles=[old.publication.title, other.publication.title],
                       category="multi_document")
    with pytest.raises(ValueError, match="every declared source"):
        validate_draft(annotation, {"fixture": old, "second": other}, {"fixture": [], "second": []})


def test_draft_prevents_fake_approval_and_requires_uncertainty_context():
    with pytest.raises(ValidationError):
        draft(status="approved")
    with pytest.raises(ValidationError):
        draft(category="ambiguous", answerability="ambiguous", limitation="Two possible meanings")
    with pytest.raises(ValidationError):
        draft(category="unanswerable", answerability="unanswerable", expected_facts=[], limitation="Absent result")
    with pytest.raises(ValidationError):
        draft(category="contradictory_evidence", limitation="Conflicting findings")


def test_original_path_must_stay_inside_evaluation_root(tmp_path):
    with pytest.raises(ValueError, match="isolated evaluation directory"):
        paper(local_pdf_path="../outside.pdf").path_in(tmp_path)
