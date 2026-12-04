from hashlib import sha256
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.evaluation.__main__ import DEFAULT_DATASET
from app.evaluation.dataset import load_dataset
from app.evaluation.validation_live import check_answer, safe_value
from app.evaluation.validation_load import stats
from app.evaluation.validation_review import ReviewEvent, ReviewPacket, apply_event
from app.evaluation.validation_sprint_cases import NO_EVIDENCE, live_cases


def test_live_schedule_has_twenty_distinct_no_evidence_questions_across_four_scopes():
    dataset = load_dataset(DEFAULT_DATASET)
    all_cases = live_cases(dataset)
    assert len(all_cases) == len({case.id for case in all_cases}) == 34
    assert len(NO_EVIDENCE) == 20 and len({case.question for case in NO_EVIDENCE}) == 20
    assert {case.scope for case in NO_EVIDENCE} == set(dataset.scopes)
    assert len({case.category for case in NO_EVIDENCE}) == 8


@pytest.mark.parametrize(("status","body","timing","expected"), [
    (429, {"error":{"code":"provider_rate_limited"}}, {}, "NOT VERIFIED"),
    (504, {"error":{"code":"ambiguous_timeout"}}, {}, "NOT VERIFIED"),
    (200, {"status":"insufficient_evidence","reason":"no_relevant_passages","citations":[]}, {}, "retrieval_only_abstention"),
    (200, {"status":"insufficient_evidence","reason":"not_supported_by_passages","citations":[]}, {"generation_ms":2}, "PASS"),
    (200, {"status":"answered","citations":[{"reference":1}]}, {"generation_ms":2}, "REVIEW"),
])
def test_no_evidence_does_not_count_provider_errors_or_retrieval_only_as_live_pass(status, body, timing, expected):
    response = SimpleNamespace(status_code=status, json=lambda: body)
    assert check_answer(NO_EVIDENCE[0], response, timing)["result"] == expected


def test_capture_redacts_known_secrets_recursively():
    assert safe_value({"claims": ["hello secret marker"]}, ["secret marker"]) == {"claims":["hello [redacted]"]}


def test_load_p99_eligibility():
    assert stats(list(range(99)))["p99"] is None
    assert stats(list(range(100)))["p99"] == 98


def test_review_queue_checks_rights_source_hashes_independent_human_and_page():
    passage = "The fixture reports six stations."
    packet = ReviewPacket.model_validate({
        "version":"1.0.0", "target":150, "source_text":{"fixture-p":passage},
        "documents":[{
            "id":"fixture-doc","title":"Review unit fixture","source_url_or_reference":"fixture",
            "distribution_rights_basis":"documented_permission","rights_evidence_reference":"fixture",
            "rights_reviewed_by":"Rights reviewer","rights_reviewed_on":"2025-05-01",
            "original_bytes_sha256":"a"*64,"passages":[{"id":"fixture-p","page":2,
                                                       "text_sha256":sha256(passage.encode()).hexdigest()}],
        }],
        "candidates":[{
            "id":"fixture-q","question":"How many stations does the fixture report?","author":"Author A",
            "origin":"generated_proposal","source_documents":["fixture-doc"],"suggested_category":"direct",
        }],
    })
    assert packet.counts()["reviewed_accepted"] == 0
    packet = apply_event(packet,"fixture-q",ReviewEvent.model_validate({
        "status":"awaiting_human_review","actor":"Author A","actor_type":"automated",
        "timestamp":"2025-05-02T09:10:00Z","notes":"Submitted for human review.",
    }))
    accepted = {
        "status":"reviewed_accepted","actor":"Reviewer B","actor_type":"human","timestamp":"2025-05-03T12:00:00Z",
        "notes":"Checked original source.","answerability":"answerable","category":"direct","ambiguity":"none",
        "judgments":[{"passage":"fixture-p","document":"fixture-doc","page":2,"grade":2,"evidence":"six stations"}],
    }
    revised = apply_event(packet,"fixture-q",ReviewEvent.model_validate(accepted))
    assert revised.counts()["reviewed_accepted"] == 1
    with pytest.raises(ValidationError, match="independent human"):
        apply_event(packet,"fixture-q",ReviewEvent.model_validate({**accepted,"actor_type":"automated"}))
    wrong = {**accepted,"judgments":[{**accepted["judgments"][0],"page":3}]}
    with pytest.raises(ValidationError, match="page"):
        apply_event(packet,"fixture-q",ReviewEvent.model_validate(wrong))
