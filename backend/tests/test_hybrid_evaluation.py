from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.evaluation.compare_hybrid import run_query, strategies, verify_output_directory
from app.evaluation.dataset import load_dataset
from app.evaluation.hybrid import Candidate, LexicalMode, build_lexical_index, lexical_search, reciprocal_rank_fusion
from app.evaluation.hybrid_report import evidence_change
from app.evaluation.retrieval import VectorSnapshot, isolated_database, seed, stable_id

DATASET = Path(__file__).resolve().parents[1] / "evaluation" / "datasets" / "retrieval-v1.json"


def candidate(value, *, distance=None, lexical_score=None, page=2):
    return Candidate(UUID(int=value), UUID(int=900), page, distance=distance, lexical_score=lexical_score)


def test_rrf_merges_by_passage_and_preserves_both_scores_and_provenance():
    first = candidate(2, distance=.21)
    second = candidate(1, distance=.28)
    ranks = reciprocal_rank_fusion(
        [first, second], [candidate(1, lexical_score=.4), candidate(2, lexical_score=.2)],
        constant=30, limit=5,
    )
    assert [hit.passage.id.int for hit in ranks] == [1, 2]
    hit = ranks[0]
    assert hit.vector_rank == 2 and hit.lexical_rank == 1
    assert hit.rrf_score == pytest.approx(1 / 32 + 1 / 31)
    assert hit.passage.document_id == UUID(int=900) and hit.passage.page == 2
    assert hit.passage.distance == .28 and hit.passage.lexical_score == .4
    assert ranks == reciprocal_rank_fusion(
        [first, second], [candidate(1, lexical_score=.4), candidate(2, lexical_score=.2)],
        constant=30, limit=5,
    )


def test_rrf_empty_lists_and_duplicates_keep_original_source_ranks():
    first, second = candidate(4, distance=.1), candidate(2, distance=.3)
    fused = reciprocal_rank_fusion([first, first, second], [], constant=10, limit=5)
    assert [(hit.passage.id.int, hit.vector_rank, hit.lexical_rank) for hit in fused] == [(4, 1, None), (2, 3, None)]
    only_lexical = reciprocal_rank_fusion([], [candidate(3, lexical_score=.5)], constant=10, limit=1)
    assert only_lexical[0].lexical_rank == 1 and only_lexical[0].vector_rank is None
    both_empty = reciprocal_rank_fusion([], [], constant=10, limit=5)
    assert both_empty == ()


def test_rrf_rejects_conflicting_metadata():
    with pytest.raises(ValueError, match="provenance"):
        reciprocal_rank_fusion([candidate(1)], [candidate(1, page=3)], constant=30, limit=5)
    with pytest.raises(ValueError, match="positive"):
        reciprocal_rank_fusion([], [], constant=0, limit=5)


def test_lexical_index_refuses_non_benchmark_schemas(engine):
    with Session(engine) as db:
        with pytest.raises(ValueError, match="isolated"):
            build_lexical_index(db)


@pytest.fixture
def indexed(request):
    if not request.config.getoption("--postgres"):
        pytest.skip("requires PostgreSQL text search")
    benchmark, config = load_dataset(DATASET), settings()
    vector = [1.0, *[0.0] * (config.research_embedding_dimensions - 1)]
    snapshot = VectorSnapshot(
        dataset_sha256=benchmark.sha256, model=config.research_embedding_model,
        dimensions=config.research_embedding_dimensions,
        passages=dict.fromkeys(benchmark.catalog, vector),
        queries=dict.fromkeys((case.id for case in benchmark.questions), vector),
    )
    with isolated_database(config) as db:
        scopes = seed(db, benchmark, snapshot, config)
        sizes = build_lexical_index(db)
        yield db, config, benchmark, scopes, sizes


def test_lexical_queries_handle_phrase_terms_stopwords_and_safe_syntax(indexed):
    db, config, benchmark, scopes, sizes = indexed
    alder = scopes["alder"]

    def search(query, mode=LexicalMode.ENGLISH_TERMS):
        return lexical_search(db, config, alder.owner, alder.project, query, mode=mode, limit=10)

    results = search('"sample intervals"')
    assert [hit.id for hit in results] == [stable_id(benchmark, "passage", "alder-flow-1")]
    assert (results[0].document_id, results[0].page) == (stable_id(benchmark, "document", "alder-flow"), 1)
    assert stable_id(benchmark, "passage", "alder-field-2") in {hit.id for hit in search('"RT-28"', LexicalMode.SIMPLE_TERMS)}
    assert stable_id(benchmark, "passage", "alder-quality-1") in {hit.id for hit in search("NTU")}
    assert search("the and a") == []
    assert search("unmatchedxyzztoken") == []
    search('samples "); DROP TABLE research_chunks; --')
    assert db.scalar(text("SELECT count(*) FROM research_chunks")) == 40
    assert sizes["rows"] == 40 and sizes["index_bytes"] > 0


def test_lexical_isolation_has_positive_sibling_control(indexed):
    db, config, _, scopes, _ = indexed
    alder, linden = scopes["alder"], scopes["linden"]
    options = {"mode": LexicalMode.ENGLISH_WEBSEARCH, "limit": 10}
    target = "synthetic isolation canary"
    assert lexical_search(db, config, linden.owner, alder.canary_project, target, **options) == []
    assert lexical_search(db, config, alder.owner, alder.project, target, **options) == []
    sibling = lexical_search(db, config, alder.owner, alder.canary_project, target, **options)
    assert [hit.id for hit in sibling] == [alder.canary_chunk]
    assert lexical_search(db, config, linden.owner, alder.project, "turbidity", **options) == []


def test_lexical_schema_rolls_back_after_failure(request):
    if not request.config.getoption("--postgres"):
        pytest.skip("requires PostgreSQL text search")
    with pytest.raises(RuntimeError, match="fixture failure"):
        with isolated_database(settings()) as db:
            schema = db.scalar(text("SELECT current_schema()"))
            build_lexical_index(db)
            assert db.scalar(text("SELECT to_regclass('eval_lexical') IS NOT NULL"))
            raise RuntimeError("fixture failure")
    with isolated_database(settings()) as db:
        assert db.scalar(text("SELECT to_regnamespace(:name)"), {"name": schema}) is None


def test_strategy_grid_always_keeps_configured_primary_and_production_vector_limit():
    config = settings().model_copy(update={"research_top_k": 5})
    methods, primary = strategies(config, [10, 30, 60], [3, 5], [5, 10])
    assert len(methods) == 17
    assert primary == "rrf-english-k30-v5-l10"
    assert methods[0].name == "vector" and methods[0].vector_limit == 5
    with pytest.raises(ValueError, match="production shortlist"):
        strategies(config, [30], [6], [10])


def test_evidence_accounting_excludes_irrelevant_candidates_and_keeps_cases_separate():
    gold = [{"passage": "a"}, {"passage": "b"}]
    baseline = {"case": {"ranking": [{"passage": "a"}, {"passage": "noise"}]}}
    target = [{"id": "case", "expected_evidence": gold,
               "ranking": [{"passage": "b"}, {"passage": "noise"}]}]
    result = evidence_change(target, baseline)
    assert result["counts"]["5"] == {"recovered": 1, "lost": 1}
    assert result["by_question"]["case"]["1"] == {"recovered": ["b"], "lost": ["a"]}


def test_output_guard_preserves_an_existing_embedding_comparison(tmp_path):
    existing = tmp_path / "comparison.json"
    existing.write_text('{"models": {}}', encoding="utf-8")
    with pytest.raises(ValueError, match="different comparison"):
        verify_output_directory(tmp_path)
    assert existing.read_text(encoding="utf-8") == '{"models": {}}'


def test_actual_hybrid_is_stable_with_empty_lexical_pool_and_keeps_vector_metadata(indexed):
    db, config, benchmark, scopes, _ = indexed
    methods, primary = strategies(config, [30], [5], [10])
    strategy = next(item for item in methods if item.name == primary)
    vector = [1.0, *[0.0] * (config.research_embedding_dimensions - 1)]
    args = (db, config, scopes["alder"], "unmatchedxyzztoken", vector, strategy)
    first, second = run_query(*args), run_query(*args)
    assert not first.lexical and first.ranked == second.ranked
    assert len(first.ranked) == config.research_top_k
    allowed = {stable_id(benchmark, "passage", key) for key, item in benchmark.catalog.items() if item.scope == "alder"}
    assert {row.passage.id for row in first.ranked} <= allowed
    assert all(row.passage.distance == pytest.approx(0) for row in first.ranked)
