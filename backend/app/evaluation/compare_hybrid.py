import argparse
import json
import sys
from dataclasses import asdict, dataclass
from itertools import product
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.evaluation.__main__ import DEFAULT_DATASET, retrieval_settings, write_json
from app.evaluation.compare_embeddings import CONTROLS, DATASET_SHA256, fingerprint, replay_matches
from app.evaluation.dataset import Benchmark, load_dataset
from app.evaluation.hybrid import (
    Candidate, LexicalMode, RankedCandidate, build_lexical_index, lexical_search, reciprocal_rank_fusion,
)
from app.evaluation.hybrid_report import build_comparison, markdown
from app.evaluation.reports import build_report
from app.evaluation.retrieval import (
    Observation, RankedPassage, RetrievalRun, Scope, VectorSnapshot, isolated_database, seed, stable_id,
)
from app.repositories import projects, research


@dataclass(frozen=True)
class Strategy:
    name: str
    vector_limit: int = 0
    lexical_limit: int = 0
    lexical_mode: LexicalMode | None = None
    rank_constant: int | None = None


@dataclass(frozen=True)
class QueryRun:
    ranked: tuple[RankedCandidate, ...]
    vector: tuple[Candidate, ...]
    lexical: tuple[Candidate, ...]
    timings: dict[str, float]


def strategies(config, rank_constants, vector_limits, lexical_limits) -> tuple[list[Strategy], str]:
    if any(limit > config.research_top_k for limit in vector_limits):
        raise ValueError("Vector candidate limits must fit the unchanged production shortlist.")
    top_k = config.research_top_k
    entries = [Strategy("vector", vector_limit=top_k)]
    entries.extend(Strategy(f"lexical-{mode}", lexical_limit=top_k, lexical_mode=mode) for mode in LexicalMode)

    def hybrid(mode, k, v, l):
        label = "english" if mode == LexicalMode.ENGLISH_TERMS else "simple"
        return Strategy(f"rrf-{label}-k{k}-v{v}-l{l}", v, l, mode, k)

    primary = hybrid(LexicalMode.ENGLISH_TERMS, 30, top_k, 10)
    english = {
        strategy.name: strategy for strategy in (
            hybrid(LexicalMode.ENGLISH_TERMS, k, v, l)
            for k, v, l in product(sorted(set(rank_constants)), sorted(set(vector_limits)), sorted(set(lexical_limits)))
        )
    }
    english.setdefault(primary.name, primary)
    entries.extend(english.values())
    entries.append(hybrid(LexicalMode.SIMPLE_TERMS, 30, top_k, 10))
    return entries, primary.name


def run_query(
    db: Session, config: Settings, scope: Scope, question: str, vector: list[float], strategy: Strategy,
) -> QueryRun:
    started = perf_counter()
    times = {}
    semantic, lexical = [], []
    if strategy.vector_limit:
        start = perf_counter()
        hits = research.retrieve(db, scope.owner, scope.project, vector, config)
        semantic = [
            Candidate(item.id, item.document_id, item.page, distance=item.distance)
            for item in hits[:strategy.vector_limit]
        ]
        times["vector_ms"] = (perf_counter() - start) * 1000
    if strategy.lexical_mode:
        start = perf_counter()
        lexical = lexical_search(
            db, config, scope.owner, scope.project, question, mode=strategy.lexical_mode, limit=strategy.lexical_limit,
        )
        times["lexical_ms"] = (perf_counter() - start) * 1000
    if strategy.rank_constant is not None:
        start = perf_counter()
        ranking = reciprocal_rank_fusion(semantic, lexical, constant=strategy.rank_constant, limit=config.research_top_k)
        times["fusion_ms"] = (perf_counter() - start) * 1000
    elif strategy.vector_limit:
        ranking = tuple(RankedCandidate(item, vector_rank=rank) for rank, item in enumerate(semantic, 1))
    else:
        ranking = tuple(RankedCandidate(item, lexical_rank=rank) for rank, item in enumerate(lexical, 1))
    times["total_ms"] = (perf_counter() - started) * 1000
    return QueryRun(ranking, tuple(semantic), tuple(lexical), times)


def project_canaries(db, config, benchmark, vectors, scopes) -> dict[str, bool]:
    results = dict(owner_check=True, vector_cross_owner=True, vector_sibling=True)
    results.update({f"{mode}_{check}": True for mode in LexicalMode for check in ("cross_owner", "sibling")})
    for key, scope in scopes.items():
        outsider = next(item.owner for item in scopes.values() if item.owner != scope.owner)
        page = next(item.pages[0] for item in benchmark.documents if item.scope == key)
        vector = vectors.passages[page.id]
        try:
            projects.get_owned(db, outsider, scope.project)
        except HTTPException as exc:
            results["owner_check"] &= exc.status_code == 404
        else:
            results["owner_check"] = False
        results["vector_cross_owner"] &= not research.retrieve(db, outsider, scope.project, vector, config)
        matching = research.retrieve(db, scope.owner, scope.canary_project, vector, config)
        visible = research.retrieve(db, scope.owner, scope.project, vector, config)
        results["vector_sibling"] &= (
            [hit.id for hit in matching] == [scope.canary_chunk]
            and bool(visible) and all(hit.id != scope.canary_chunk for hit in visible)
        )
        for mode in LexicalMode:
            token = '"synthetic isolation canary"'
            own = lexical_search(db, config, scope.owner, scope.canary_project, token, mode=mode, limit=5)
            foreign_owner = lexical_search(db, config, outsider, scope.canary_project, token, mode=mode, limit=5)
            sibling = lexical_search(db, config, scope.owner, scope.project, token, mode=mode, limit=5)
            results[f"{mode}_cross_owner"] &= not foreign_owner
            results[f"{mode}_sibling"] &= [hit.id for hit in own] == [scope.canary_chunk] and not sibling
    return results


def observation_reports(benchmark, config, database, probes, checks) -> dict:
    ids = {stable_id(benchmark, "passage", key): key for key in benchmark.catalog}
    documents = {item.id: stable_id(benchmark, "document", item.id) for item in benchmark.documents}
    reports = {}
    for strategy, questions in probes.items():
        observations, details = {}, {}
        in_scope, stable = True, True
        for case in benchmark.questions:
            runs = questions[case.id]
            first = runs[0]
            stable &= all((item.ranked, item.vector, item.lexical) == (first.ranked, first.vector, first.lexical)
                          for item in runs[1:])

            def describe(item: Candidate) -> RankedPassage:
                key = ids.get(item.id)
                entry = benchmark.catalog.get(key)
                if entry is None or entry.scope != case.scope or entry.page != item.page or documents[entry.document] != item.document_id:
                    return RankedPassage(None, None, None, None)
                return RankedPassage(key, entry.document, entry.page, item.distance)

            vector = [describe(hit) for hit in first.vector]
            lexical = [describe(hit) for hit in first.lexical]
            ranking = tuple(describe(row.passage) for row in first.ranked)
            valid = all(hit.passage is not None for hit in [*vector, *lexical, *ranking])
            in_scope &= valid
            observations[case.id] = Observation(ranking, median(item.timings["total_ms"] for item in runs[1:]))
            details[case.id] = {
                "scope_verified": valid,
                "vector_candidates": [hit.passage for hit in vector],
                "lexical_candidates": [hit.passage for hit in lexical],
                "passes_ms": [item.timings for item in runs],
                "source_ranking": [
                    {
                        "vector_rank": row.vector_rank, "lexical_rank": row.lexical_rank,
                        "lexical_score": row.passage.lexical_score, "rrf_score": row.rrf_score,
                    } if description.passage else {}
                    for row, description in zip(first.ranked, ranking, strict=True)
                ],
            }
        auth = {**checks, "rankings_and_candidates_stayed_in_scope": in_scope}
        report = build_report(benchmark, RetrievalRun(observations, auth, database), retrieval_settings(config))
        for item in report["questions"]:
            detail = details[item["id"]]
            for row, provenance in zip(item["ranking"], detail.pop("source_ranking"), strict=True):
                row.update(provenance)
            item.update(detail)
            if not detail["scope_verified"] and "project_scope_filtering_issue" not in item["failures"]:
                item["failures"].append("project_scope_filtering_issue")
                report["failure_counts"]["project_scope_filtering_issue"] = (
                    report["failure_counts"].get("project_scope_filtering_issue", 0) + 1
                )
        report.update(strategy=asdict(strategy), repeated_rankings_match=stable)
        reports[strategy.name] = report
    return reports


def measure(benchmark: Benchmark, vectors: VectorSnapshot, config: Settings, methods: list[Strategy], passes: int):
    vectors.validate_for(benchmark, config)
    probes = {strategy: {case.id: [] for case in benchmark.questions} for strategy in methods}
    with isolated_database(config) as db:
        scopes = seed(db, benchmark, vectors, config)
        resources = build_lexical_index(db)
        database = {
            "engine": "postgresql", "distance": "cosine",
            "server_version": db.scalar(text("SHOW server_version")),
            "pgvector": db.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")),
            "alembic_revision": db.scalar(text("SELECT version_num FROM alembic_version")),
        }
        for sweep in range(passes):
            for index, case in enumerate(benchmark.questions):
                scope = scopes[case.scope]
                projects.get_owned(db, scope.owner, scope.project)
                shift = (index + sweep) % len(methods)
                for strategy in methods[shift:] + methods[:shift]:
                    probes[strategy][case.id].append(run_query(
                        db, config, scope, case.question, vectors.queries[case.id], strategy,
                    ))
        checks = project_canaries(db, config, benchmark, vectors, scopes)
    return observation_reports(benchmark, config, database, probes, checks), resources


def parser():
    cli = argparse.ArgumentParser(description="Compare PostgreSQL lexical, vector and RRF retrieval in isolation.")
    cli.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    cli.add_argument("--gemini-baseline", type=Path, required=True)
    cli.add_argument("--gemini-snapshot", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--passes", type=int, default=4)
    cli.add_argument("--rank-constants", type=int, nargs="+", default=[10, 30, 60])
    cli.add_argument("--vector-limits", type=int, nargs="+", default=[3, 5])
    cli.add_argument("--lexical-limits", type=int, nargs="+", default=[5, 10])
    return cli


def verify_output_directory(output: Path):
    existing_json, existing_markdown = (output / name for name in ("comparison.json", "comparison.md"))
    if existing_json.exists() or existing_markdown.exists():
        if not existing_json.is_file() or "fusion" not in json.loads(existing_json.read_bytes()):
            raise ValueError("Output directory already contains a different comparison report.")


def compare(args) -> dict:
    if not 2 <= args.passes <= 12 or any(
        value < 1 for value in [*args.rank_constants, *args.vector_limits, *args.lexical_limits]
    ):
        raise ValueError("Pass count and strategy parameters are out of range.")
    benchmark = load_dataset(args.dataset)
    reference = json.loads(args.gemini_baseline.read_bytes())
    snapshot_sha = fingerprint(args.gemini_snapshot)
    if (
        benchmark.sha256 != DATASET_SHA256 or reference["dataset"]["sha256"] != DATASET_SHA256
        or reference["run"]["snapshot_sha256"] != snapshot_sha
        or args.output.resolve() == args.gemini_baseline.resolve().parent
    ):
        raise ValueError("Stage 1 dataset, report and saved Gemini vectors do not match.")
    verify_output_directory(args.output)
    config = settings()
    vectors = VectorSnapshot.model_validate_json(args.gemini_snapshot.read_bytes())
    methods, primary = strategies(config, args.rank_constants, args.vector_limits, args.lexical_limits)
    print(f"Evaluating {len(methods)} retrieval configurations across {len(benchmark.questions)} cases.", flush=True)
    results, resources = measure(benchmark, vectors, config, methods, args.passes)
    vector = results["vector"]
    if not replay_matches(vector, reference) or any(
        vector["retrieval"][key] != reference["retrieval"][key] for key in CONTROLS
    ):
        raise ValueError("Vector ranking or production retrieval controls differ from the archived Stage 1 baseline.")
    result = build_comparison(results, primary, resources, args.passes, {
        "dataset_file_sha256": fingerprint(args.dataset),
        "gemini_snapshot_sha256": snapshot_sha,
        "stage1_report_sha256": fingerprint(args.gemini_baseline),
    })
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "comparison.json", result)
    (args.output / "comparison.md").write_text(markdown(result), encoding="utf-8")
    return result


def main(argv=None) -> int:
    try:
        result = compare(parser().parse_args(argv))
        if result["status"] != "PASS":
            print("FAIL ranking stability or authorization checks. See the sanitized comparison.", file=sys.stderr)
            return 1
        print("PASS comparison complete. Wrote comparison.json and comparison.md.")
        return 0
    except Exception as exc:
        print(f"FAIL hybrid evaluation ({type(exc).__name__}); SQL and input details withheld.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
