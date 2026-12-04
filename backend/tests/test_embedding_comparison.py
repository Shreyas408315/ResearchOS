import math
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.evaluation import compare_embeddings as comparison
from app.evaluation.bge import (
    BGE_DIMENSIONS, BGE_TAG, BgeEmbedder, BgeFailure,
    EmbeddingBatch, EmbeddingMeasurement, verify_asset, verify_gguf_metadata,
)
from app.evaluation.compare_embeddings import (
    DATASET_SHA256, constrain_vector_column, evaluation_config, replay_matches, summarize_timings,
)
from app.evaluation.dataset import load_dataset
from app.evaluation.retrieval import VectorSnapshot, execute, isolated_database


def test_bge_preserves_batch_order_and_normalizes_1024_dimensions():
    def serve(request):
        import json

        assert request.url.path == "/api/embed"
        payload = json.loads(request.content)
        assert payload["model"] == BGE_TAG
        assert payload["input"] == ["first passage", "second passage"]
        assert payload["truncate"] is False
        assert payload["options"]["num_gpu"] == 0
        return httpx2.Response(200, json={
            "embeddings": [[3.0, 4.0, *[0.0] * 1022], [0.0, -2.0, *[0.0] * 1022]],
            "load_duration": 2_000_000, "total_duration": 15_000_000, "prompt_eval_count": 12,
        })

    with httpx2.Client(base_url="http://127.0.0.1", transport=httpx2.MockTransport(serve)) as client:
        result = BgeEmbedder(client, batch_size=2).embed(["first passage", "second passage"])
    assert [len(row) for row in result.vectors] == [BGE_DIMENSIONS, BGE_DIMENSIONS]
    assert result.vectors[0][:2] == [.6, .8]
    assert result.vectors[1][1] == -1
    assert math.hypot(*result.vectors[0]) == 1
    assert result.measurement.load_ms == 2
    assert result.measurement.tokens == 12


@pytest.mark.parametrize(("status", "body", "code"), [
    (200, {"embeddings": [[0.0] * 1024]}, "invalid_vectors"),
    (200, {"embeddings": [[1.0] * 768]}, "invalid_vectors"),
    (200, {"embeddings": []}, "invalid_vectors"),
    (400, {"error": "input length exceeds maximum context length"}, "context_limit"),
    (500, {"error": "out of memory local-secret-marker"}, "memory"),
    (500, {"error": "local-secret-marker"}, "inference_failed"),
])
def test_bge_rejects_bad_vectors_context_and_runtime_failure(status, body, code):
    def serve(_):
        return httpx2.Response(status, json=body)

    with httpx2.Client(base_url="http://127.0.0.1", transport=httpx2.MockTransport(serve)) as client:
        with pytest.raises(BgeFailure, match=code) as error:
            BgeEmbedder(client, batch_size=8).embed(["fixture passage"])
    assert "local-secret-marker" not in str(error.value)


def test_bge_enforces_nonempty_bounded_batches_before_transport():
    def fail(_):
        pytest.fail("An invalid batch must not be sent.")

    with httpx2.Client(base_url="http://127.0.0.1", transport=httpx2.MockTransport(fail)) as client:
        adapter = BgeEmbedder(client, batch_size=1)
        for documents in ([], [""], ["first", "second"]):
            with pytest.raises(BgeFailure, match="batch"):
                adapter.embed(documents)


def test_model_metadata_requires_the_documented_pooling_dimension_and_quantization():
    metadata = {
        "details": {"quantization_level": "Q5_K_M"},
        "model_info": {"general.architecture": "bert", "bert.pooling_type": 2, "bert.embedding_length": 1024},
    }
    assert verify_gguf_metadata(metadata)["pooling"] == "cls"
    metadata["model_info"]["bert.pooling_type"] = 1
    with pytest.raises(BgeFailure, match="model_metadata"):
        verify_gguf_metadata(metadata)


def test_model_asset_fails_before_start_on_missing_or_incorrect_file(tmp_path):
    file = tmp_path / "bad.gguf"
    with pytest.raises(BgeFailure, match="missing_or_wrong_model_file"):
        verify_asset(file)
    file.write_bytes(b"wrong")
    with pytest.raises(BgeFailure, match="missing_or_wrong_model_file"):
        verify_asset(file)


def test_candidate_capture_keeps_exact_passage_and_query_text(monkeypatch, tmp_path):
    candidate = evaluation_config(settings())
    benchmark = load_dataset(comparison.DEFAULT_DATASET)
    seen = []
    vector = [1.0, *[0.0] * (BGE_DIMENSIONS - 1)]

    @contextmanager
    def fake_runtime(*args, **kwargs):
        yield SimpleNamespace(
            client=None, memory=SimpleNamespace(peak_bytes=17), startup_ms=1, import_ms=2,
            metadata={"pooling": "cls"}, placement=lambda _: {"observed_device": "cpu"},
        )

    class FakeEmbedder:
        def __init__(self, *args, **kwargs):
            pass

        def embed(self, inputs):
            seen.append(inputs)
            return EmbeddingBatch([vector] * len(inputs), EmbeddingMeasurement(len(inputs), 3, 2, 1, 5, 0))

    monkeypatch.setattr(comparison, "local_runtime", fake_runtime)
    monkeypatch.setattr(comparison, "BgeEmbedder", FakeEmbedder)
    args = SimpleNamespace(model_file=tmp_path/"fake.gguf", output=tmp_path, ollama="unavailable",
                           device="cpu", threads=4, batch_size=8)
    snapshot, timings = comparison.capture_bge(args, benchmark, candidate)
    split = len(benchmark.documents)
    assert seen[:split] == [[f"{doc.title}\n{page.text}" for page in doc.pages] for doc in benchmark.documents]
    assert seen[split:] == [[case.question] for case in benchmark.questions]
    assert set(snapshot.passages) == set(benchmark.catalog) and timings["peak_sampled_process_tree_rss_bytes"] == 17


def test_stage2_pins_stage1_ground_truth_and_compares_rank_identity():
    dataset = Path(__file__).resolve().parents[1] / "evaluation" / "datasets" / "retrieval-v1.json"
    benchmark = load_dataset(dataset)
    assert benchmark.sha256 == DATASET_SHA256
    assert (len(benchmark.questions), len(benchmark.documents), len(benchmark.catalog), len(benchmark.scopes)) == (36, 12, 36, 4)
    report = {"summary": {"scores": {"mrr": .5}}, "questions": [
        {"id": "fixture", "ranking": [{"rank": 1, "passage": "gold", "distance": .2}]},
    ]}
    assert replay_matches(report, report)
    altered = {"summary": report["summary"], "questions": [
        {"id": "fixture", "ranking": [{"rank": 1, "passage": "noise", "distance": .2}]},
    ]}
    assert not replay_matches(altered, report)
    assert summarize_timings([1, 2, 3, 4, 20]) == {
        "count": 5, "mean": 6, "p50": 3, "p95": 20, "max": 20,
    }


def test_vector_typmod_requires_benchmark_schema(engine):
    with Session(engine) as db:
        with pytest.raises(ValueError, match="isolated"):
            constrain_vector_column(db, 1024)


def test_postgres_candidate_uses_1024_vector_storage_and_all_scope_guards(request):
    if not request.config.getoption("--postgres"):
        pytest.skip("requires PostgreSQL pgvector")
    parent = settings()
    candidate = evaluation_config(parent)
    assert parent.research_embedding_dimensions == 768
    assert candidate.research_embedding_dimensions == 1024
    assert parent.research_top_k == candidate.research_top_k
    assert parent.research_max_cosine_distance == candidate.research_max_cosine_distance
    dataset = Path(__file__).resolve().parents[1] / "evaluation" / "datasets" / "retrieval-v1.json"
    benchmark = load_dataset(dataset)
    vector = [1.0, *[0.0] * (BGE_DIMENSIONS - 1)]
    snapshot = VectorSnapshot(
        dataset_sha256=benchmark.sha256, model=candidate.research_embedding_model, dimensions=BGE_DIMENSIONS,
        passages=dict.fromkeys(benchmark.catalog, vector),
        queries=dict.fromkeys((item.id for item in benchmark.questions), vector),
    )
    with isolated_database(parent) as db:
        schema = db.scalar(text("SELECT current_schema()"))
        assert constrain_vector_column(db, BGE_DIMENSIONS) == "public.vector(1024)"
        result = execute(db, benchmark, snapshot, candidate)
        assert len(result.questions) == 36
        assert all(result.authorization.values())
    with isolated_database(parent) as db:
        assert db.scalar(text("SELECT to_regnamespace(:schema)"), {"schema": schema}) is None
