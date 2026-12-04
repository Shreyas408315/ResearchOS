import asyncio
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
import httpx2
from google import genai

from app.core.config import settings
from app.evaluation.__main__ import DEFAULT_DATASET, retrieval_settings
from app.evaluation.compare_query_rewriting import capture, capture_rankings, search_branch
from app.evaluation.dataset import load_dataset
from app.evaluation.query_rewriting import choose_queries, fuse, normalize, review
from app.evaluation.query_rewriting_report import comparison
from app.evaluation.reports import build_report
from app.evaluation.retrieval import RankedPassage, VectorSnapshot, execute, isolated_database, seed, stable_id
from app.evaluation.rewrite_capture import RewriteGeminiProvider
from app.services.ai.errors import AIError, Fault


def test_normalization_only_strips_recognizable_filler():
    original = "  Could you tell me what ISO  1234 says about AB-12, please?  "
    assert normalize(original) == "what ISO 1234 says about AB-12?"
    assert original.startswith("  Could")
    assert normalize("How did 'please' function in the 2020 example?") == "How did 'please' function in the 2020 example?"


@pytest.mark.parametrize("candidate", [
    "What did ISO 1234 report for AB-13 on 2025-05-02 above 12.5 °C, excluding Alder Brook?",
    "What did ISO 1234 report for AB-12 on 2025-05-03 above 12.5 °C, excluding Alder Brook?",
    "What did ISO 1234 report for AB-12 on 2025-05-02 below 12.5 °C, excluding Alder Brook?",
    "What did ISO 1234 report for AB-12 on 2025-05-02 above 12.5 °C, including Alder Brook?",
    "What did ISO 1234 report for AB-12 on 2025-05-02 above 12.5 °C, excluding Juniper Hall?",
    "What did ISO 1234 report for AB-12 on 2025-05-02 above 12.6 °C, excluding Alder Brook?",
    "What did 1234 report for AB-12 on 2025-05-02 above 12.5 °C, excluding Alder Brook?",
    "What did ISO 1234 report for AB-12 on 2025-05-02 above 12.5 °C, excluding alder brook?",
])
def test_semantic_gate_rejects_changed_entities_constraints_or_negation(candidate):
    original = "What did ISO 1234 report for AB-12 on 2025-05-02 above 12.5 °C, excluding Alder Brook?"
    assert review(original, candidate) == "semantic_drift"


@pytest.mark.parametrize(("output", "failure"), [
    ('{"queries":[""]}', "empty_query"),
    ('{"queries":["   "]}', "empty_query"),
    ('{"queries":["foo"],"debug":"value"}', "malformed_output"),
    ('{"queries":["foo"],"queries":["bar"]}', "malformed_output"),
    ('{"queries":["first","second"]}', "malformed_output"),
    ('plain text', "malformed_output"),
    (json.dumps({"queries": ["x"*481]}), "oversized_query"),
    ('{"queries":["What voltage was used?"]}', "semantic_drift"),
])
def test_invalid_response_uses_original(output, failure):
    async def generate(*_):
        return output

    original = "What temperature was used?"
    result = asyncio.run(choose_queries(original, "single", generate))
    assert result.queries == (original,)
    assert result.failure == failure


@pytest.mark.parametrize(("error", "failure"), [
    (TimeoutError(), "deadline_exceeded"),
    (AIError(Fault.AMBIGUOUS), "ambiguous_timeout"),
    (AIError(Fault.UPSTREAM), "upstream_error"),
    (RuntimeError("sensitive fixture"), "upstream_error"),
])
def test_gateway_failures_keep_original(error, failure):
    async def generate(*_):
        raise error

    result = asyncio.run(choose_queries("What was typical?", "multi", generate))
    assert result.queries == ("What was typical?",) and result.failure == failure


def test_multi_keeps_original_first_and_deduplicates_queries_atomically():
    original = "What was the typical dwell time?"

    async def generate(*_):
        return json.dumps({"queries": ["What was the usual dwell time?", original]})

    result = asyncio.run(choose_queries(original, "multi", generate))
    assert result.queries == (original, "What was the usual dwell time?")
    assert result.failure is None


def test_single_json_fence_allows_only_the_structured_envelope():
    original = "What was the typical dwell time?"
    framed = "\x60\x60\x60json\n{\"queries\":[\"What was the usual dwell time?\"]}\n\x60\x60\x60"

    async def generate(*_):
        return framed

    assert asyncio.run(choose_queries(original, "single", generate)).queries == ("What was the usual dwell time?",)
    framed += "\nAdditional text"
    assert asyncio.run(choose_queries(original, "single", generate)).failure == "malformed_output"


def test_sdk_structure_preserves_gateway_timeout_and_output_limit(monkeypatch):
    client_factory = genai.Client
    requests = []

    async def transport(request):
        requests.append((request.url.path, request.extensions["timeout"], json.loads(request.content)))
        return httpx2.Response(200, json={
            "candidates": [{"finishReason": "STOP", "content": {"parts": [
                {"text": '{"queries":["What was the usual dwell time?"]}'}
            ]}}],
        })

    async def run():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(transport)) as client:
            def factory(**kwargs):
                kwargs["http_options"].httpx_async_client = client
                return client_factory(**kwargs)

            monkeypatch.setattr(genai, "Client", factory)
            provider = RewriteGeminiProvider("offline-test-key")
            try:
                return await provider.generate(
                    model_id="gemini-fixture", content="fixture", system_instruction="fixture",
                    timeout=.67, output_limit=87,
                )
            finally:
                await provider.aclose()

    result = asyncio.run(run())
    assert json.loads(result.text) == {"queries": ["What was the usual dwell time?"]}
    [(path, timeout, payload)] = requests
    assert path.endswith("/v1/models/gemini-fixture:generateContent")
    generation = payload["generationConfig"]
    assert generation["responseMimeType"] == "application/json"
    assert generation["responseJsonSchema"]["required"] == ["queries"]
    assert generation["responseJsonSchema"]["additionalProperties"] is False
    assert generation["maxOutputTokens"] == 87 and timeout["read"] == pytest.approx(.67)


def test_fusion_deduplicates_and_honors_primary_then_stable_identity():
    a, b, c = (RankedPassage(key, key, 1, .2) for key in ("a", "b", "c"))
    fused = fuse(((a, b), (b, c), (c, b)), 3)
    assert [hit.passage for hit in fused] == ["b", "a", "c"]
    assert fuse(((a,), (b, c), (c, b)), 3) == (a, b, c)
    assert fuse(((a, b),), 1) == (a,)


def test_multi_rejects_the_entire_set_if_one_alternate_changes_intent():
    original = "What was the typical dwell time?"

    async def generate(*_):
        return '{"queries":["What was the usual dwell time?","What was the usual ticket price?"]}'

    result = asyncio.run(choose_queries(original, "multi", generate))
    assert result.queries == (original,) and result.failure == "semantic_drift"


@pytest.fixture
def fixture_benchmark():
    config = settings()
    benchmark = load_dataset(DEFAULT_DATASET)
    vector = [1.0, *[0.0] * (config.research_embedding_dimensions - 1)]
    snapshot = VectorSnapshot(
        dataset_sha256=benchmark.sha256, model=config.research_embedding_model,
        dimensions=config.research_embedding_dimensions,
        passages=dict.fromkeys(benchmark.catalog, vector),
        queries=dict.fromkeys((question.id for question in benchmark.questions), vector),
    )
    return config, benchmark, snapshot


def test_mock_capture_runs_existing_gateway_and_keeps_reserved_vectors(fixture_benchmark):
    config, benchmark, snapshot = fixture_benchmark
    before = snapshot.queries.copy()
    observed = asyncio.run(capture(benchmark, snapshot, config, live=False))
    assert observed["source"] == "mock" and observed["vectors"] == {}
    assert snapshot.queries == before
    rows = [strategies["multi"] for strategies in observed["rows"].values()]
    assert all(row["generation"][0]["model"] == "gemini-rewrite-fixture" for row in rows)
    assert all(row["generation"][0]["attempts"] == 1 for row in rows)
    assert any(len(row["queries"]) > 1 for row in rows)


def test_pg_multibranch_scope_checks_and_replay(request, fixture_benchmark, monkeypatch):
    if not request.config.getoption("--postgres"):
        pytest.skip("requires PostgreSQL pgvector")
    config, benchmark, snapshot = fixture_benchmark
    with isolated_database(config) as db:
        run = execute(db, benchmark, snapshot, config)
        assert all(run.authorization.values())
        assert run.authorization["cross_owner_rejected"] and run.authorization["scope_canaries_excluded"]
        baseline = build_report(benchmark, run, retrieval_settings(config))
    captured = asyncio.run(capture(benchmark, snapshot, config, live=False))
    captured["baseline"] = capture_rankings(benchmark, snapshot, config, captured, baseline)
    captured["inputs"] = {"dataset_sha256": benchmark.sha256}
    measured = comparison(benchmark, captured, "run")
    replay = comparison(benchmark, deepcopy(captured), "replay")
    for key, result in measured["methods"].items():
        assert result["summary"]["scores"] == replay["methods"][key]["summary"]["scores"]
        for case, recaptured in zip(result["questions"], replay["methods"][key]["questions"], strict=True):
            assert case["ranking"] == recaptured["ranking"]
            assert all(benchmark.catalog[hit["passage"]].scope == case["scope"] for hit in case["ranking"])
            assert len({row["passage"] for row in case["ranking"]}) == len(case["ranking"])

    question = benchmark.questions[0]
    foreign, entry = next((key, item) for key, item in benchmark.catalog.items() if item.scope != question.scope)
    forged = SimpleNamespace(id=stable_id(benchmark, "passage", foreign), page=entry.page, distance=.1)
    with isolated_database(config) as db:
        seed(db, benchmark, snapshot, config)
        known = {stable_id(benchmark, "passage", key): key for key in benchmark.catalog}
        monkeypatch.setattr("app.evaluation.compare_query_rewriting.research.retrieve", lambda *_: [forged])
        with pytest.raises(ValueError, match="outside the evaluated scope"):
            search_branch(db, config, benchmark, question, snapshot.queries[question.id], known)
