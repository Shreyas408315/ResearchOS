import asyncio
import json
from collections import Counter
from contextlib import contextmanager
from math import log2
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.evaluation import __main__ as cli
from app.evaluation.dataset import Benchmark, Category, load_dataset
from app.evaluation.metrics import aggregate, score
from app.evaluation.reports import CitationReview, build_report, compare_baseline, markdown
from app.evaluation.retrieval import (
    Observation, RankedPassage, RetrievalRun, VectorSnapshot, capture_vectors, execute, isolated_database,
)
from app.repositories import research


DATASET = Path(__file__).resolve().parents[1] / "evaluation" / "datasets" / "retrieval-v1.json"


@pytest.fixture(scope="module")
def benchmark():
    return load_dataset(DATASET)


def test_benchmark_coverage_and_stable_ground_truth(benchmark):
    categories = Counter(question.category for question in benchmark.questions)
    assert sum(categories.values()) >= 30
    assert set(categories) == set(Category)
    assert all(count >= 3 for count in categories.values())
    assert len(benchmark.sha256) == 64
    assert benchmark.sha256 == load_dataset(DATASET).sha256
    assert all(question.scope in benchmark.scopes for question in benchmark.questions)
    for question in benchmark.questions:
        assert all(benchmark.catalog[passage].scope == question.scope for passage in question.grades)


@pytest.mark.parametrize("mutation", ["foreign_passage", "duplicate_passage", "unjudged_passage",
                                      "missing_evidence_has_gold", "invalid_fact", "duplicate_question",
                                      "invalid_page_number", "grade_out_of_range", "category_mismatch",
                                      "incomplete_judgments", "invented_fact_excerpt"])
def test_rejects_broken_manual_ground_truth(benchmark, mutation):
    data = benchmark.model_dump(mode="json")
    first = data["questions"][0]
    positive = next(j for j in first["judgments"] if j["grade"] > 0)
    if mutation == "foreign_passage":
        foreign = next(doc for doc in data["documents"] if doc["scope"] != first["scope"])
        positive["passage"] = foreign["pages"][0]["id"]
    elif mutation == "duplicate_passage":
        data["documents"][0]["pages"][1]["id"] = data["documents"][0]["pages"][0]["id"]
    elif mutation == "unjudged_passage":
        positive["passage"] = "unknown"
    elif mutation == "missing_evidence_has_gold":
        first["answerability"] = "unanswerable"
    elif mutation == "invalid_fact":
        first["facts"][0]["supports"] = ["unknown"]
    elif mutation == "duplicate_question":
        data["questions"][1]["id"] = first["id"]
    elif mutation == "invalid_page_number":
        data["documents"][0]["pages"][0]["page"] = 0
    elif mutation == "grade_out_of_range":
        positive["grade"] = 3
    elif mutation == "category_mismatch":
        first["category"] = "multi_document"
    elif mutation == "incomplete_judgments":
        first["judgments"].pop()
    else:
        first["facts"][0]["excerpt"] = "This phrase does not appear in the benchmark."
    with pytest.raises(ValidationError):
        Benchmark.model_validate(data)


def test_rank_metrics_use_graded_labels_and_fixed_cutoffs():
    result = score(["weak", "noise", "strong"], {"strong": 2, "weak": 1, "noise": 0})
    assert result["recall"] == {"1": .5, "3": 1, "5": 1, "10": 1}
    assert result["precision"] == {"1": 1, "3": 2 / 3, "5": .4, "10": .2}
    assert result["mrr"] == 1
    assert result["hit_rate"] == dict.fromkeys(("1", "3", "5", "10"), 1)
    assert result["ndcg"]["3"] == pytest.approx((1 + 3 / log2(4)) / (3 + 1 / log2(3)))


def test_empty_duplicates_and_no_positive_queries_have_explicit_semantics():
    grades = {"gold": 2, "noise": 0}
    duplicate = score(["noise", "gold", "gold"], grades)
    assert duplicate["mrr"] == .5
    assert duplicate["precision"]["3"] == 1 / 3
    empty = score([], grades)
    assert empty["ndcg"]["5"] == 0
    assert empty["hit_rate"]["5"] == 0
    missing = score(["noise"], {"noise": 0})
    assert missing is None
    assert aggregate([duplicate, empty, missing])["mrr"] == .25
    assert aggregate([missing]) is None


@pytest.fixture
def vectors(benchmark):
    dimensions = settings().research_embedding_dimensions
    ordinals = {key: index for index, key in enumerate(benchmark.catalog)}
    passages = {}
    for key, ordinal in ordinals.items():
        vector = [0.0] * dimensions
        vector[ordinal] = 1.0
        passages[key] = vector
    queries = {}
    for question in benchmark.questions:
        vector = [0.0] * dimensions
        for key, grade in question.grades.items():
            vector[ordinals[key]] = 1.5 if grade == 1 else float(grade)
        if not any(vector):
            vector[-1] = 1.0
        queries[question.id] = vector
    return VectorSnapshot(
        dataset_sha256=benchmark.sha256,
        model=settings().research_embedding_model,
        dimensions=dimensions,
        passages=passages,
        queries=queries,
    )


def test_runner_uses_real_project_search_and_keeps_negative_cases_separate(engine, benchmark, vectors):
    with Session(engine) as db:
        run = execute(db, benchmark, vectors, settings())
    assert all(run.authorization.values())
    report = build_report(benchmark, run, {"top_k": 5, "max_cosine_distance": .65})
    assert report["summary"]["relevance_query_count"] == 32
    assert report["summary"]["scores"]["recall"]["5"] == 1
    assert report["by_answerability"]["unanswerable"]["query_count"] == 4
    assert report["by_answerability"]["unanswerable"]["scores"] is None
    assert report["by_answerability"]["unanswerable"]["empty_result_rate"] == 1
    assert report["citation_accuracy"]["status"] == "not_measured"
    assert run.database["engine"] == engine.dialect.name


def test_canary_checks_detect_leakage_without_exporting_foreign_provenance(monkeypatch, engine, benchmark, vectors):
    fake = research.Passage(uuid4(), uuid4(), "untrusted title", 1, "untrusted content", 0)
    monkeypatch.setattr(research, "retrieve", lambda *args, **kwargs: [fake])
    with Session(engine) as db:
        run = execute(db, benchmark, vectors, settings())
    assert not run.authorization["cross_owner_rejected"]
    assert not run.authorization["scope_canaries_excluded"]
    report = build_report(benchmark, run, {"top_k": 5})
    assert "project_scope_filtering_issue" in report["questions"][0]["failures"]
    assert report["questions"][0]["ranking"][0]["passage"] is None
    assert "untrusted" not in json.dumps(report)
    assert str(fake.id) not in json.dumps(report)


def test_embeddings_use_production_inputs_and_detect_incompatible_snapshot(benchmark, vectors):
    config = settings()

    class FakeEmbeddings:
        def __init__(self):
            self.batches = []

        async def embed_many(self, contents):
            self.batches.append(contents)
            return [[1.0, *[0.0] * (config.research_embedding_dimensions - 1)] for _ in contents]

    fake = FakeEmbeddings()
    captured = asyncio.run(capture_vectors(benchmark, config, fake))
    first_document = benchmark.documents[0]
    first_question = benchmark.questions[0]
    assert fake.batches[0][0] == f"title: {first_document.title} | text: {first_document.pages[0].text}"
    assert fake.batches[len(benchmark.documents)] == [f"task: question answering | query: {first_question.question}"]
    assert captured.dataset_sha256 == benchmark.sha256
    assert set(captured.passages) == set(benchmark.catalog)
    incompatible = vectors.model_copy(update={"dataset_sha256": "0" * 64})
    with pytest.raises(ValueError, match="snapshot"):
        incompatible.validate_for(benchmark, config)


def test_postgres_benchmark_schema_rolls_back_even_if_evaluation_fails(request):
    if not request.config.getoption("--postgres"):
        pytest.skip("requires pgvector on PostgreSQL")
    schema_name = None
    with pytest.raises(RuntimeError, match="synthetic evaluation failure"):
        with isolated_database(settings()) as db:
            schema_name = db.scalar(text("SELECT current_schema()"))
            assert schema_name.startswith("retrieval_eval_")
            assert db.scalar(text("SELECT count(*) FROM users")) == 0
            raise RuntimeError("synthetic evaluation failure")
    with isolated_database(settings()) as db:
        assert db.scalar(text("SELECT to_regnamespace(:schema)"), {"schema": schema_name}) is None


def test_reports_show_failures_rankings_and_baseline_deltas(benchmark):
    def run(hits, case_id="alder-direct"):
        return RetrievalRun(
            {case_id: Observation(tuple(hits), 3.75)},
            {"scope_canaries_excluded": True, "cross_owner_rejected": True},
            {"engine": "postgresql", "pgvector": "fixture"},
        )

    incorrect = RankedPassage("alder-field-1", "alder-field", 1, .1)
    wrong_page = RankedPassage("alder-flow-2", "alder-flow", 2, .2)
    correct = RankedPassage("alder-flow-1", "alder-flow", 1, .3)
    config = {"top_k": 5, "max_cosine_distance": .65}
    bad = build_report(benchmark, run([incorrect, wrong_page]), config)
    good = build_report(benchmark, run([correct]), config)
    assert set(bad["questions"][0]["failures"]) == {
        "relevant_passage_not_retrieved", "semantically_similar_irrelevant_passage", "correct_document_incorrect_page",
    }
    late = build_report(benchmark, run([incorrect, correct]), config)
    assert "relevant_passage_ranked_too_low" in late["questions"][0]["failures"]
    multi = build_report(benchmark, run([correct], "alder-multi-document"), config)
    assert "multi_document_evidence_incomplete" in multi["questions"][0]["failures"]
    negative = build_report(benchmark, run([incorrect], "alder-no-evidence"), config)
    assert "missing_evidence_detection_issue" in negative["questions"][0]["failures"]
    assert compare_baseline(good, bad)["score_delta"]["mrr"] == 1
    with pytest.raises(ValueError, match="comparable"):
        compare_baseline(good, {**bad, "dataset": {**bad["dataset"], "sha256": "different"}})
    encoded = json.dumps(bad)
    assert benchmark.questions[0].question not in encoded
    assert "alder-field-1" in markdown(bad)
    assert bad["summary"]["retrieval_ms"]["p95"] == 3.75


def test_citation_review_separates_provenance_from_manual_claim_support(benchmark):
    citation = {
        "document": "alder-flow", "passage": "alder-flow-1", "page": 1,
    }
    reviews = CitationReview.model_validate({
        "dataset_sha256": benchmark.sha256,
        "questions": {
            "alder-direct": [
                {**citation, "claim_review": "matches_fact", "fact": "stations"},
                citation,
                {**citation, "page": 2, "claim_review": "unsupported"},
                {**citation, "passage": "alder-flow-2", "page": 2, "claim_review": "matches_fact", "fact": "stations"},
                {**citation, "document": "invented", "claim_review": "unsupported"},
            ],
        },
    })
    run = RetrievalRun(
        {"alder-direct": Observation((RankedPassage("alder-flow-1", "alder-flow", 1, .05),), 1)},
        {"scope_canaries_excluded": True, "cross_owner_rejected": True},
        {"engine": "postgresql", "pgvector": "fixture"},
    )
    result = build_report(benchmark, run, {"top_k": 5}, reviews)["citation_accuracy"]
    assert result["citations"] == 5
    assert result["valid_document_rate"] == .8
    assert result["valid_page_rate"] == .8
    assert result["retrieved_evidence_rate"] == .4
    assert result["reviewed_claims"] == 4
    assert result["claim_support_rate"] == .25
    assert result["fully_supported_rate"] == .25


def test_cli_replays_and_exports_both_report_formats_without_provider(monkeypatch, engine, vectors, tmp_path):
    @contextmanager
    def use_isolated_test_db(_):
        with Session(engine) as db:
            yield db

    def provider_not_allowed(*args, **kwargs):
        pytest.fail("Snapshot replay must not construct a Gemini client.")

    monkeypatch.setattr(cli, "isolated_database", use_isolated_test_db)
    monkeypatch.setattr(cli, "GeminiProvider", provider_not_allowed)
    snapshot = tmp_path / "vectors.json"
    snapshot.write_text(vectors.model_dump_json(), encoding="utf-8")
    first = tmp_path / "first"
    second = tmp_path / "second"
    assert cli.main(["validate"]) == 0
    assert cli.main(["run", "--snapshot", str(snapshot), "--output", str(first)]) == 0
    assert cli.main([
        "run", "--snapshot", str(snapshot), "--output", str(second),
        "--baseline", str(first / "report.json"),
    ]) == 0
    replay = json.loads((second / "report.json").read_text(encoding="utf-8"))
    assert replay["run"]["mode"] == "snapshot_replay"
    assert replay["comparison"]["score_delta"]["mrr"] == 0
    assert "Failure analysis" in (second / "report.md").read_text(encoding="utf-8")
    assert "title:" not in (second / "report.json").read_text(encoding="utf-8")


def test_live_embeddings_require_explicit_opt_in_and_local_credentials(monkeypatch, tmp_path, capsys):
    with pytest.raises(SystemExit):
        cli.main(["run", "--output", str(tmp_path)])
    no_api_key = settings().model_copy(update={"gemini_api_key": None})
    monkeypatch.setattr(cli, "settings", lambda: no_api_key)
    assert cli.main(["run", "--live-embeddings", "--output", str(tmp_path)]) == 1
    assert "No provider call was made." in capsys.readouterr().err
    assert not (tmp_path / "report.json").exists()
