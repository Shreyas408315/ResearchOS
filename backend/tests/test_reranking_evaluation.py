from contextlib import contextmanager
from copy import deepcopy
from types import SimpleNamespace
from uuid import UUID

import httpx2
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.evaluation.__main__ import DEFAULT_DATASET
from app.evaluation import compare_reranking
from app.evaluation.compare_reranking import export_pool, observe_vector
from app.evaluation.dataset import load_dataset
from app.evaluation.rerank_candidates import CandidatePool, CandidateSnapshot, capture_pools, deeper_vector_search, verify_scope
from app.evaluation.reranker import (
    Candidate, RerankFailure, Reranker, parse_scores, rerank, verify_model,
)
from app.evaluation.reranking_report import comparison
from app.evaluation.retrieval import VectorSnapshot, isolated_database, seed, stable_id
from app.repositories import research


def candidate(identifier, rank, *, scope="alder"):
    return Candidate(identifier, UUID(int=rank), "alder-flow", 2, scope, UUID(int=2), UUID(int=3),
                     rank, .3, "Synthetic passage.")


def test_rerank_preserves_provenance_and_breaks_ties_by_original_rank():
    original = (candidate("first", 1), candidate("second", 2), candidate("third", 3))
    outcome = rerank("A synthetic question", original, 5, lambda *_: ((.8, .8, .9), 0, 17))
    assert outcome.status == "scored"
    assert outcome.ranking == (original[2], original[0], original[1])
    assert outcome.ranking[0].page == 2 and outcome.ranking[0].project_id == UUID(int=3)
    assert outcome.ranking[0].owner_id == UUID(int=2) and outcome.ranking[0].distance == .3


def test_short_and_empty_candidate_pools():
    def unavailable(*_):
        pytest.fail("Empty candidates must bypass inference.")
    assert rerank("A synthetic question", (), 5, unavailable).status == "no_candidates"
    one = candidate("first", 1)
    assert rerank("A synthetic question", (one,), 5, lambda *_: ((.1,), 0, 2)).ranking == (one,)


@pytest.mark.parametrize("scores", [(), (.9,), (.9, float("nan")), (.9, float("inf")), (.9, "value"), (.9, True), (.9, 10**400)])
def test_bad_scores_trigger_atomic_vector_fallback(scores):
    original = (candidate("first", 1), candidate("second", 2))
    outcome = rerank("A synthetic question", original, 1, lambda *_: (scores, 0, 2))
    assert outcome.status == "vector_fallback" and outcome.failure == "invalid_scores"
    assert outcome.ranking == original[:1] and outcome.scores == ()


def test_inference_failure_does_not_leak_details_or_change_ranking():
    def unavailable(*_):
        raise RerankFailure("runtime_response")
    original = (candidate("first", 1), candidate("second", 2))
    outcome = rerank("A synthetic question", original, 5, unavailable)
    assert outcome.ranking == original
    assert outcome.status == "vector_fallback" and outcome.failure == "runtime_response"


def test_runtime_scores_must_cover_every_index_even_when_sorted_by_score():
    first = {"index": 1, "score": 7.197362899780273}
    last = {"index": 0, "score": -11.017049789428711}
    assert parse_scores([first, last], 2) == (-11.017049789428711, 7.197362899780273)
    for rows in ([first, first], [first], [{"index": -1, "score": .9}, last]):
        with pytest.raises(RerankFailure, match="invalid_scores"):
            parse_scores(rows, 2)


def test_token_budget_preserves_query_and_records_deterministic_passage_truncation():
    import json

    def endpoint(request):
        data = json.loads(request.content)
        if request.url.path == "/tokenize":
            assert data["add_special"] is False and data["parse_special"] is False
            return httpx2.Response(200, json={"tokens": [ord(c) for c in data["content"]]})
        if request.url.path == "/detokenize":
            return httpx2.Response(200, json={"content": "".join(map(chr, data["tokens"]))})
        assert request.url.path == "/rerank"
        assert data == {"query": "ask", "texts": ["abcdefghijklm", "short"], "top_n": 2, "return_text": False}
        return httpx2.Response(200, json=[{"index": 0, "score": .7}, {"index": 1, "score": .2}])

    with httpx2.Client(base_url="http://127.0.0.1", transport=httpx2.MockTransport(endpoint)) as client:
        scorer = Reranker(client, pair_tokens=24)
        scores, truncated, _ = scorer.score("ask", ["abcdefghijklmnopqrstuv", "short"])
        assert scores == (.7, .2) and truncated == 1
        with pytest.raises(RerankFailure, match="query_too_long"):
            scorer.score("q" * 24, ["short"])


def test_wrong_artifact_rejected_before_loading(tmp_path):
    model = tmp_path / "bad.gguf"
    model.write_bytes(b"wrong")
    with pytest.raises(RerankFailure, match="model_file"):
        verify_model(model)


def test_untrusted_response_is_sanitized():
    def broken(_):
        return httpx2.Response(500, json={"error": "secret from internal runtime"})
    with httpx2.Client(base_url="http://127.0.0.1", transport=httpx2.MockTransport(broken)) as client:
        with pytest.raises(RerankFailure, match="runtime_response") as error:
            Reranker(client).score("query", ["passage"])
    assert "secret" not in str(error.value)


def test_model_start_failure_records_fallback_for_every_pool(monkeypatch, tmp_path):
    benchmark = SimpleNamespace(questions=[SimpleNamespace(id="fixture", question="Fixture question")])
    first = candidate("first", 1)
    pool = CandidatePool((first,), (first,), 1, 2)

    @contextmanager
    def missing_server(*args):
        raise RerankFailure("model_load")
        yield

    monkeypatch.setattr(compare_reranking, "local_server", missing_server)
    args = SimpleNamespace(model=tmp_path/"missing.gguf", server=tmp_path/"missing.exe", output=tmp_path, threads=4)
    runs, runtime, proof = compare_reranking.scoring(
        benchmark, CandidateSnapshot({"fixture": pool}, {}, {}), args, 5,
    )
    assert runtime == {"run_status": "failed", "failure": "model_load"}
    assert proof["observed_pairs"] == 0
    for outcome in runs.values():
        assert outcome["fixture"]["status"] == "vector_fallback"
        assert outcome["fixture"]["ranking"] == ["first"]


def test_results_rebuild_from_saved_scores_and_reject_tampered_order():
    benchmark = load_dataset(DEFAULT_DATASET)
    config = settings()
    titles = {doc.id: doc.title for doc in benchmark.documents}
    pools, runs = {}, {str(depth): {} for depth in (5, 10, 20)}
    for question in benchmark.questions:
        owner = stable_id(benchmark, "user", question.scope)
        project = stable_id(benchmark, "project", question.scope)
        hits = tuple(
            Candidate(key, stable_id(benchmark, "passage", key), row.document, row.page, row.scope,
                      owner, project, rank, .2, f"{titles[row.document]}\n{row.text}")
            for rank, (key, row) in enumerate(
                [(key, row) for key, row in benchmark.catalog.items() if row.scope == question.scope], 1,
            )
        )
        pools[question.id] = CandidatePool(hits[:5], hits, 1, 2)
        for depth, rows in runs.items():
            active = hits[:int(depth)]
            scores = tuple(.1 + rank / 20 for rank in range(len(active)))
            outcome = rerank(question.question, active, 5, lambda *_: (scores, 0, 1))
            rows[question.id] = compare_reranking.export_ranking(outcome)
    stored = CandidateSnapshot(pools, {"fixture_scope": True}, {"engine": "postgresql"})
    capture = {
        "capture_version": "stage4-reranking-v1", "dataset_sha256": benchmark.sha256,
        "pools": {key: export_pool(pool) for key, pool in pools.items()}, "runs": runs,
        "baseline": observe_vector(benchmark, stored, config),
        "runtime": {"run_status": "started"}, "score_reproducibility": {"status": "PASS"},
    }
    result = comparison(benchmark, capture, "replay")
    assert result["status"] == "PASS"
    assert result["reranked"]["10"]["candidate_pool"]["max"] == 9
    assert result["reranked"]["10"]["summary"]["scores"] == result["reranked"]["20"]["summary"]["scores"]
    first_question = benchmark.questions[0]
    first_hit = result["reranked"]["5"]["questions"][0]["ranking"][0]
    source = benchmark.catalog[first_hit["passage"]]
    assert first_hit["document_id"] == str(stable_id(benchmark, "document", source.document))
    assert first_hit["project_id"] == str(stable_id(benchmark, "project", first_question.scope))
    assert first_hit["owner_id"] == str(stable_id(benchmark, "user", first_question.scope))
    assert first_hit["page"] == source.page and first_hit["scope"] == source.scope
    failed = deepcopy(capture)
    failed["runs"]["5"][benchmark.questions[0].id]["ranking"].reverse()
    with pytest.raises(ValueError, match="Saved ranking"):
        comparison(benchmark, failed, "replay")


def test_deep_retrieval_refuses_a_non_benchmark_session(engine):
    with Session(engine) as db, pytest.raises(ValueError, match="isolated"):
        deeper_vector_search(db, settings(), UUID(int=1), UUID(int=2), [1.0])


def test_scope_verification_rejects_foreign_candidate():
    benchmark = load_dataset(DEFAULT_DATASET)
    question = next(row for row in benchmark.questions if row.scope == "alder")
    with pytest.raises(ValueError, match="scope"):
        verify_scope(benchmark, question, [candidate("alder-flow-1", 1, scope="mica")])


def test_postgresql_candidate_prefix_and_authorization(request):
    if not request.config.getoption("--postgres"):
        pytest.skip("requires PostgreSQL pgvector")
    config = settings()
    benchmark = load_dataset(DEFAULT_DATASET)
    vector = [1.0, *[0.0] * (config.research_embedding_dimensions - 1)]
    vectors = VectorSnapshot(
        dataset_sha256=benchmark.sha256, model=config.research_embedding_model,
        dimensions=config.research_embedding_dimensions,
        passages=dict.fromkeys(benchmark.catalog, vector),
        queries=dict.fromkeys((q.id for q in benchmark.questions), vector),
    )
    snapshot = capture_pools(benchmark, vectors, config)
    assert all(snapshot.authorization.values())
    assert all(len(pool.candidates) == 9 and pool.production == pool.candidates[:5] for pool in snapshot.questions.values())
    with isolated_database(config) as db:
        scopes = seed(db, benchmark, vectors, config)
        owner, stranger = scopes["alder"], scopes["mica"]
        assert deeper_vector_search(db, config, stranger.owner, owner.project, vector) == []
        assert [item.id for item in deeper_vector_search(db, config, owner.owner, owner.canary_project, vector)] == [owner.canary_chunk]
        assert research.retrieve(db, owner.owner, owner.project, vector, config) == deeper_vector_search(db, config, owner.owner, owner.project, vector)[:5]
        assert db.scalar(text("SELECT count(*) FROM research_chunks")) == 40
