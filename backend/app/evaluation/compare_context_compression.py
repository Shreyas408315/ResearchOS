import argparse
import asyncio
import json
import sys
import tracemalloc
from dataclasses import asdict
from math import isfinite
from pathlib import Path
from time import perf_counter

from sqlalchemy import and_, select

from app.core.config import settings
from app.evaluation.__main__ import DEFAULT_DATASET, retrieval_settings, write_json
from app.evaluation.compare_embeddings import CONTROLS, DATASET_SHA256, fingerprint, replay_matches
from app.evaluation.compression_answers import fixture_settings, gateway_fixture, prepare_prompt, testable_answer
from app.evaluation.context_compression import Source, compress, llm_compress, model_records, render
from app.evaluation.dataset import load_dataset
from app.evaluation.reports import build_report
from app.evaluation.retrieval import VectorSnapshot, execute, isolated_database, stable_id
from app.models import Project, ResearchChunk, ResearchDocument
from app.repositories.research import Passage
from app.services.ai.catalog import Task
from app.services.ai.routing import ModelRouter

KIND = "stage6-context-compression"
METHODS = (("original", 100), *((strategy, budget) for strategy in ("extractive", "focused", "llm_mock")
                                for budget in (75, 50, 25)))


def export_source(source: Source) -> dict:
    row = asdict(source)
    for key in ("owner_id", "project_id"):
        row[key] = str(row[key])
    for key in ("id", "document_id"):
        row["passage"][key] = str(row["passage"][key])
    return row


def restore_sources(benchmark, question, rows, baseline_ranking) -> tuple[Source, ...]:
    if len(rows) != len(baseline_ranking):
        raise ValueError("Frozen passage count differs from Stage 1.")
    documents = {item.id: item.title for item in benchmark.documents}
    restored = []
    for index, (row, ranked) in enumerate(zip(rows, baseline_ranking, strict=True), 1):
        key = ranked["passage"]
        entry = benchmark.catalog[key]
        document = entry.document
        if ranked["rank"] != index or not isfinite(ranked["distance"]):
            raise ValueError("Invalid frozen retrieval rank or distance.")
        check = Source(
            key, document, question.scope, stable_id(benchmark, "user", question.scope),
            stable_id(benchmark, "project", question.scope),
            Passage(stable_id(benchmark, "passage", key), stable_id(benchmark, "document", document),
                    documents[document], entry.page, entry.text, ranked["distance"]),
        )
        if entry.scope != question.scope or ranked["document"] != document or ranked["page"] != entry.page:
            raise ValueError("Frozen retrieval metadata differs from the scoped benchmark.")
        if export_source(check) != row:
            raise ValueError("Frozen source identity or exact text differs.")
        restored.append(check)
    return tuple(restored)


def freeze(benchmark, config, snapshot, archive):
    known = {stable_id(benchmark, "passage", key): key for key in benchmark.catalog}
    chunks, docs = ResearchChunk, ResearchDocument
    statement = (
        select(chunks.id, chunks.document_id, chunks.project_id, chunks.page, chunks.content, docs.title,
               Project.owner_id)
        .join(docs, and_(chunks.project_id == docs.project_id, chunks.document_id == docs.id))
        .join(Project, Project.id == chunks.project_id)
        .where(chunks.id.in_(known))
    )
    with isolated_database(config) as db:
        run = execute(db, benchmark, snapshot, config)
        baseline = build_report(benchmark, run, retrieval_settings(config))
        if (
            not replay_matches(baseline, archive) or not all(run.authorization.values())
            or any(baseline["retrieval"][key] != archive["retrieval"][key] for key in CONTROLS)
        ):
            raise ValueError("Stage 1 ranking, settings, or scope controls differ.")
        stored = {known[row.id]: row for row in db.execute(statement)}
        frozen = {}
        for question, current, previous in zip(benchmark.questions, baseline["questions"], archive["questions"], strict=True):
            if current["id"] != question.id or previous["ranking"] != current["ranking"]:
                raise ValueError("Stage 1 passage order or distances differ.")
            rows = []
            for hit in current["ranking"]:
                saved = stored[hit["passage"]]
                rows.append(export_source(Source(
                    hit["passage"], hit["document"], question.scope, saved.owner_id, saved.project_id,
                    Passage(saved.id, saved.document_id, saved.title, saved.page, saved.content, hit["distance"]),
                )))
            restore_sources(benchmark, question, rows, current["ranking"])
            frozen[question.id] = rows
    return baseline, frozen


def routing(config) -> dict:
    tier, deployments = ModelRouter(config).route(Task.ANALYZE)
    return {"task": Task.ANALYZE, "tier": tier, "models": [
        {"id": model.model_id, "max_input_chars": model.max_input_chars,
         "max_output_tokens": model.max_output_tokens, "timeout_s": model.timeout_seconds}
        for model in deployments
    ], "total_timeout_s": config.ai_total_timeout_seconds, "max_retries": config.ai_max_retries,
            "max_fallbacks": config.ai_max_fallbacks}


def stage5_gate(path: Path) -> dict:
    artifact = json.loads(path.read_bytes())
    if artifact.get("comparison_kind") != "stage5-query-rewriting":
        raise ValueError("Stage 5 live verification report is required.")
    methods = artifact["methods"]
    return {
        "report_sha256": fingerprint(path),
        "live_changed_query_quality": artifact["live_changed_query_quality"],
        "rate_limited": any(value["rewriting"]["fallback_reasons"].get("provider_rate_limited") for value in methods.values()),
        "structured_output_verified_for_grounded_answers": False,
        "live_provider_requests": 0,
    }


async def capture_case(config, question, sources, strategy, budget, original_map, limit):
    attempts = 0
    start = perf_counter()
    if strategy == "llm_mock":
        async def selected(prompt):
            nonlocal attempts

            def reply(_prompt):
                fixture = compress(question.question, sources, "focused", budget)
                return json.dumps({"items": model_records(sources, fixture.spans)})

            output, count = await gateway_fixture(config, sources[0].owner_id, prompt, reply)
            attempts += count
            return output

        result = await llm_compress(question.question, sources, budget, selected)
    else:
        result = compress(question.question, sources, strategy, budget)
    compression_ms = (perf_counter() - start) * 1000
    passages = render(sources, result.spans)
    prompt, evidence = prepare_prompt(question.question, passages, limit)
    prepared_ms = (perf_counter() - start) * 1000
    answer = await testable_answer(config, question, sources, prompt, evidence, original_map)
    return {
        "spans": [asdict(span) for span in result.spans], "fallback": result.fallback,
        "fixture_answer": answer, "compression_ms": compression_ms, "context_preparation_ms": prepared_ms,
        "mock_compression_attempts": attempts,
    }


async def capture_strategies(benchmark, config, baseline, frozen):
    fixture = fixture_settings(config)
    route = routing(fixture)
    limit = route["models"][0]["max_input_chars"]
    results = {}
    for question, original in zip(benchmark.questions, baseline["questions"], strict=True):
        sources = restore_sources(benchmark, question, frozen[question.id], original["ranking"])
        _, originals = prepare_prompt(question.question, tuple(item.passage for item in sources), limit)
        results[question.id] = {}
        for strategy, budget in METHODS:
            results[question.id][f"{strategy}-{budget}"] = await capture_case(
                fixture, question, sources, strategy, budget, originals, limit,
            )
    sample = benchmark.questions[0]
    sources = restore_sources(benchmark, sample, frozen[sample.id], baseline["questions"][0]["ranking"])
    _, originals = prepare_prompt(sample.question, tuple(item.passage for item in sources), limit)
    tracemalloc.start()
    try:
        await capture_case(fixture, sample, sources, "focused", 25, originals, limit)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return results, route, {"sample": sample.id, "method": "focused-25", "peak_python_allocated_bytes": peak}


def prepare(args, benchmark, config):
    snapshot = VectorSnapshot.model_validate_json(args.gemini_snapshot.read_bytes())
    snapshot.validate_for(benchmark, config)
    reference = json.loads(args.gemini_baseline.read_bytes())
    if (
        benchmark.sha256 != DATASET_SHA256 or reference["dataset"]["sha256"] != benchmark.sha256
        or reference["run"]["snapshot_sha256"] != fingerprint(args.gemini_snapshot)
    ):
        raise ValueError("Historical Stage 1 snapshot or judgments differ.")
    gate = stage5_gate(args.stage5)
    baseline, frozen = freeze(benchmark, config, snapshot, reference)
    print("PASS exact frozen rankings, distances, source texts, and isolation.", flush=True)
    rows, routing_fixture, memory = asyncio.run(capture_strategies(benchmark, config, baseline, frozen))
    return {
        "baseline": baseline, "frozen": frozen, "rows": rows,
        "inputs": {"dataset_sha256": benchmark.sha256, "stage1_report_sha256": fingerprint(args.gemini_baseline),
                   "stage1_vector_sha256": fingerprint(args.gemini_snapshot)},
        "stage5_gate": gate, "configured_answer_route": routing(config),
        "fixture_answer_route": routing_fixture, "memory": memory,
    }


def parser():
    cli = argparse.ArgumentParser(description="Evaluate context compression over the archived Gemini vector retrieval.")
    commands = cli.add_subparsers(dest="command", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    shared.add_argument("--output", type=Path, required=True)
    run = commands.add_parser("run", parents=[shared])
    run.add_argument("--gemini-baseline", type=Path, required=True)
    run.add_argument("--gemini-snapshot", type=Path, required=True)
    run.add_argument("--stage5", type=Path, required=True)
    replay = commands.add_parser("replay", parents=[shared])
    replay.add_argument("--comparison", type=Path, required=True)
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    phase = "input verification"
    try:
        previous = args.output/"comparison.json"
        if (args.output/"report.json").exists() or (previous.exists()
            and json.loads(previous.read_bytes()).get("comparison_kind") != KIND):
            raise ValueError("Output belongs to a historical evaluation.")
        benchmark = load_dataset(args.dataset)
        phase = "frozen capture"
        if args.command == "run":
            captured = prepare(args, benchmark, settings())
        else:
            captured = json.loads(args.comparison.read_bytes())["capture"]
        phase = "comparison"
        from app.evaluation.context_compression_report import comparison, markdown

        result = comparison(benchmark, captured, args.command)
        args.output.mkdir(parents=True, exist_ok=True)
        write_json(previous, result)
        (args.output/"comparison.md").write_text(markdown(result), encoding="utf-8")
        print(f"{result['status']} comparison exported.", flush=True)
        return 0 if result["status"] == "PASS" else 1
    except Exception as exc:
        print(f"FAIL {phase} ({type(exc).__name__}). Details withheld to protect configuration.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
