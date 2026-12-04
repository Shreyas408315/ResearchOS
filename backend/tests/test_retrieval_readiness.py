import json
from copy import deepcopy
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.endpoints import ai, research as endpoint
from app.core.config import settings
from app.evaluation.__main__ import DEFAULT_DATASET
from app.evaluation.compression_answers import FixtureProvider, fixture_settings
from app.evaluation.dataset import load_dataset
from app.evaluation.expanded_benchmark import ExpandedBenchmark, load_expanded
from app.evaluation.retrieval import VectorSnapshot, isolated_database, seed
from app.evaluation.retrieval_probes import grounding_limitations, lifecycle_checks
from app.evaluation.retrieval_tuning import Parameters, select_hits, variants
from app.main import app
from app.models import ResearchChunk, ResearchDocument
from app.repositories import research
from app.services.ai.gateway import Gateway
from app.services.research_processing import finish


def item(index, text, distance, *, document=1, page=1):
    return research.Passage(UUID(int=index), UUID(int=document), "Fixture", page, text, distance)


def test_parameter_sweep_changes_one_field_at_a_time():
    baseline = Parameters(.65, 20, .85, 5)
    singles, combinations = variants(baseline)
    fields = ("distance", "scan", "overlap", "top_k")
    assert set(sum(getattr(baseline, key) != getattr(value, key) for key in fields) for value in singles.values()) == {1}
    assert set(sum(getattr(baseline, key) != getattr(value, key) for key in fields) for value in combinations.values()) == {2}


def test_distance_boundary_scan_overlap_and_top_k_are_independent():
    first = item(1, "one two three four five six", .10)
    near_duplicate = item(2, "one two three four extra", .15)
    different_page = item(3, first.content, .30, page=2)
    outside = item(4, "Outside cutoff", .31, document=2)
    rows = (first, near_duplicate, different_page, outside)
    ranked, count, pruned = select_hits(rows, Parameters(.30, 4, .80, 5))
    assert ranked == (first, different_page) and count == 3 and pruned == (near_duplicate,)
    assert select_hits(rows, Parameters(.30, 4, .85, 3))[0] == (first, near_duplicate, different_page)
    assert select_hits(rows, Parameters(.30, 2, .80, 5))[0] == (first,)


def test_expanded_manifest_requires_document_rights_review_and_correct_pages():
    assert load_expanded().summary()["reviewed_questions"] == 0
    data = {
        "version": "1.0.0", "target_reviewed_questions": 150,
        "documents": [{
            "id": "fixture-doc", "title": "Unit test only", "source_url_or_reference": "test fixture",
            "distribution_rights_basis": "documented_permission", "rights_evidence_reference": "test fixture",
            "rights_reviewed_by": "Fixture rights reviewer", "rights_reviewed_on": "2025-05-01",
            "original_bytes_sha256": "a"*64, "passages": [{"id": "fixture-p", "page": 3, "text_sha256": "b"*64}],
        }],
        "questions": [{
            "id": "fixture-q", "question": "What temperature was measured?", "category": "numeric_or_qualified",
            "answerability": "answerable", "sources": ["fixture-doc"],
            "judgments": [{"passage": "fixture-p", "document": "fixture-doc", "page": 3, "grade": 2}],
            "review": {"status": "reviewed", "author": "First fixture reviewer",
                       "reviewer": "Independent fixture reviewer", "reviewed_on": "2025-05-02"},
        }],
    }
    assert ExpandedBenchmark.model_validate(data).summary()["reviewed_questions"] == 1
    wrong_page = deepcopy(data)
    wrong_page["questions"][0]["judgments"][0]["page"] = 2
    with pytest.raises(ValidationError, match="passage or page"):
        ExpandedBenchmark.model_validate(wrong_page)
    no_rights = deepcopy(data)
    del no_rights["documents"][0]["rights_evidence_reference"]
    with pytest.raises(ValidationError, match="rights_evidence_reference"):
        ExpandedBenchmark.model_validate(no_rights)
    same_reviewer = deepcopy(data)
    same_reviewer["questions"][0]["review"]["reviewer"] = "First fixture reviewer"
    with pytest.raises(ValidationError, match="another named reviewer"):
        ExpandedBenchmark.model_validate(same_reviewer)


def test_grounding_distinguishes_quote_provenance_from_claim_entailment():
    verdict = grounding_limitations(item(1, "The survey recorded six readings.", .10))
    assert verdict["invented_quote_rejected"] and verdict["unknown_reference_rejected"]
    assert verdict["unrelated_claim_with_real_quote_accepted"]
    assert not verdict["claim_to_quote_entailment_checked_by_validator"]


def test_postgres_lifecycle_and_same_page_replacement(request):
    if not request.config.getoption("--postgres"):
        pytest.skip("requires PostgreSQL pgvector")
    config = settings()
    benchmark = load_dataset(DEFAULT_DATASET)
    first = [1.0, 0.0] + [0.0] * (config.research_embedding_dimensions - 2)
    other = [.8, .6] + first[2:]
    best = {next(doc.pages[0].id for doc in benchmark.documents if doc.scope == key) for key in benchmark.scopes}
    snapshot = VectorSnapshot(
        dataset_sha256=benchmark.sha256, model=config.research_embedding_model, dimensions=config.research_embedding_dimensions,
        passages={key: first if key in best else other for key in benchmark.catalog},
        queries=dict.fromkeys((question.id for question in benchmark.questions), first),
    )
    with isolated_database(config) as db:
        scopes = seed(db, benchmark, snapshot, config)
        results = lifecycle_checks(db, config, scopes["alder"], first, scopes["juniper"].owner)
    assert all(results.values())


def test_authenticated_ask_abstains_when_reindex_replaces_its_cited_chunk(client, account, engine, monkeypatch):
    assert client.post("/api/v1/auth/register", json=account).status_code == 201
    login = client.post("/api/v1/auth/login", json={key: account[key] for key in ("email", "password")})
    assert login.status_code == 200
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    project = client.post("/api/v1/projects", headers=headers, json={"name": "Revision test"})
    assert project.status_code == 201
    project_id = UUID(project.json()["id"])
    document_id, chunk_id, claim_token = uuid4(), uuid4(), uuid4()
    config = fixture_settings(settings())
    vector = [1.0] + [0.0] * (config.research_embedding_dimensions - 1)
    sentence = "Pressure stayed below 20 psi."
    with Session(engine) as db:
        db.add(ResearchDocument(
            id=document_id, project_id=project_id, filename="reading.pdf", title="Pressure log", sha256="a"*64,
            size_bytes=24, page_count=2, chunk_count=1, status="ready", processing_token=claim_token,
            embedding_model=config.research_embedding_model, embedding_dimensions=config.research_embedding_dimensions,
        ))
        db.flush()
        db.add(ResearchChunk(id=chunk_id, project_id=project_id, document_id=document_id, page=2,
                             position=0, content=sentence, embedding=vector))
        db.commit()

    class StubEmbedder:
        async def embed_many(self, contents):
            return [vector]

    def generation(_prompt):
        finish(engine, document_id, project_id, claim_token, config,
               {"title": "Pressure log", "author": "", "pages": ["", sentence]}, [(2, sentence, vector)])
        return json.dumps({"status": "answered", "claims": [{
            "text": sentence, "evidence": [{"reference": 1, "quote": sentence}],
        }]})

    monkeypatch.setitem(app.dependency_overrides, endpoint.get_embedder, lambda: StubEmbedder())
    monkeypatch.setitem(app.dependency_overrides, ai.get_gateway, lambda: Gateway(config, FixtureProvider(generation)))
    base = f"/api/v1/projects/{project_id}"
    response = client.post(base + "/research/ask", headers=headers, json={"question": "What was the pressure limit?"})
    assert response.status_code == 200
    assert response.json()["reason"] == "evidence_changed" and response.json()["citations"] == []
    source = base + f"/documents/{document_id}/sources/"
    assert client.get(source + str(chunk_id), headers=headers).status_code == 404
    with Session(engine) as db:
        replacement = db.scalar(select(ResearchChunk.id).where(ResearchChunk.document_id == document_id))
    assert replacement != chunk_id
    fresh = client.get(source + str(replacement), headers=headers)
    assert fresh.status_code == 200 and fresh.json()["page"] == 2
