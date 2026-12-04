import argparse
import asyncio
import json
import sys
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from app.core.config import settings
from app.evaluation.__main__ import DEFAULT_DATASET, retrieval_settings, write_json
from app.evaluation.compare_embeddings import CONTROLS, DATASET_SHA256, fingerprint, replay_matches
from app.evaluation.dataset import load_dataset
from app.evaluation.query_rewriting import STRATEGIES
from app.evaluation.reports import build_report
from app.evaluation.retrieval import RankedPassage, VectorSnapshot, execute, isolated_database, stable_id
from app.evaluation.rewrite_capture import Capture, MockRewriteProvider, RewriteGeminiProvider
from app.repositories import projects, research
from app.services.ai.catalog import Task, Tier
from app.services.ai.gateway import Gateway
from app.services.research_embeddings import GeminiEmbedder

KIND = "stage5-query-rewriting"


def baseline_run(benchmark, snapshot, config, reference):
    with isolated_database(config) as db:
        baseline = build_report(benchmark, execute(db, benchmark, snapshot, config), retrieval_settings(config))
    if (
        not replay_matches(baseline, reference)
        or any(baseline["retrieval"][key] != reference["retrieval"][key] for key in CONTROLS)
        or not all(baseline["authorization"].values())
    ):
        raise ValueError("Archived baseline or scope controls differ.")
    for current, old in zip(baseline["questions"], reference["questions"], strict=True):
        if current["ranking"] != old["ranking"]:
            raise ValueError("Archived vector distances differ.")
    return baseline


async def capture(benchmark, snapshot, config, live):
    if not live:
        fixture = config.model_copy(update={
            "ai_gateway_enabled": True, "ai_task_general_model": Tier.FAST,
            "gemini_model_fast": "gemini-rewrite-fixture", "gemini_model_fast_fallback": None,
            "gemini_model_options": {},
        })
        return await Capture(fixture, Gateway(fixture, MockRewriteProvider()), None, "mock").collect(benchmark, snapshot)
    gateway = Gateway(config, None)
    _, models = gateway.router.route(Task.GENERAL)
    provider = None
    if config.ai_gateway_enabled and config.gemini_api_key and models:
        provider = RewriteGeminiProvider(config.gemini_api_key.get_secret_value())
    try:
        gateway.provider = provider
        embedder = GeminiEmbedder(provider.embedding_models, config) if provider else None
        return await Capture(config, gateway, embedder, "live").collect(benchmark, snapshot)
    finally:
        if provider:
            await provider.aclose()


def verify_hit(benchmark, question, hit: RankedPassage):
    known = benchmark.catalog.get(hit.passage)
    if known is None or known.scope != question.scope or (known.document, known.page) != (hit.document, hit.page):
        raise ValueError("Passage is outside the evaluated scope or has invalid provenance.")


def search_branch(db, config, benchmark, question, vector, known):
    owner = stable_id(benchmark, "user", question.scope)
    project = stable_id(benchmark, "project", question.scope)
    projects.get_owned(db, owner, project)
    start = perf_counter()
    rows = research.retrieve(db, owner, project, vector, config)
    elapsed = (perf_counter() - start) * 1000
    hits = []
    for row in rows:
        key = known.get(row.id)
        hit = RankedPassage(key, benchmark.catalog[key].document if key else None, row.page, row.distance)
        verify_hit(benchmark, question, hit)
        if stable_id(benchmark, "document", hit.document) != row.document_id:
            raise ValueError("Passage document UUID does not match the benchmark scope.")
        hits.append(asdict(hit))
    return {"hits": hits, "retrieval_ms": elapsed}


def capture_rankings(benchmark, snapshot, config, prepared, reference):
    known = {stable_id(benchmark, "passage", key): key for key in benchmark.catalog}
    with isolated_database(config) as db:
        # The normal benchmark run seeds this transaction and verifies both authorization canaries.
        run = execute(db, benchmark, snapshot, config)
        baseline = build_report(benchmark, run, retrieval_settings(config))
        if not replay_matches(baseline, reference) or not all(run.authorization.values()):
            raise ValueError("Live candidate schema did not reproduce the original baseline and isolation.")
        for question in benchmark.questions:
            obs = run.questions[question.id]
            row = prepared["rows"][question.id]
            original = question.question
            row["original"] = {
                "queries": (original,), "validated_queries": [original], "failure": None, "elapsed_ms": 0.0,
                "generation": [], "embedding_requests": 0, "embedded_queries": 0, "embedding_ms": 0.0,
                "branches": [{"hits": list(map(asdict, obs.ranking)), "retrieval_ms": obs.retrieval_ms}],
            }
            for method in STRATEGIES[1:]:
                current = row[method]
                current["branches"] = [
                    search_branch(
                        db, config, benchmark, question,
                        snapshot.queries[question.id] if query == original or prepared["source"] == "mock"
                        else prepared["vectors"][query], known,
                    )
                    for query in current["queries"]
                ]
    return baseline


def prepare(args, benchmark, config):
    snapshot = VectorSnapshot.model_validate_json(args.gemini_snapshot.read_bytes())
    snapshot.validate_for(benchmark, config)
    reference = json.loads(args.gemini_baseline.read_bytes())
    if (
        benchmark.sha256 != DATASET_SHA256 or reference["dataset"]["sha256"] != benchmark.sha256
        or reference["run"]["snapshot_sha256"] != fingerprint(args.gemini_snapshot)
    ):
        raise ValueError("Stage 1 judgments, report, and saved vectors must match.")
    baseline = baseline_run(benchmark, snapshot, config, reference)
    print("PASS exact baseline and authorized scope controls before rewriting.", flush=True)
    prepared = asyncio.run(capture(benchmark, snapshot, config, args.live))
    prepared["baseline"] = capture_rankings(benchmark, snapshot, config, prepared, baseline)
    prepared["inputs"] = {
        "dataset_sha256": benchmark.sha256, "original_report_sha256": fingerprint(args.gemini_baseline),
        "original_vectors_sha256": fingerprint(args.gemini_snapshot),
    }
    return prepared


def verify_destination(output):
    if (output/"report.json").exists() or (output/"embeddings.json").exists():
        raise ValueError("Output is a previous benchmark directory.")
    path = output/"comparison.json"
    if path.exists() and json.loads(path.read_bytes()).get("comparison_kind") != KIND:
        raise ValueError("Output is a previous benchmark directory.")


def parser():
    cli = argparse.ArgumentParser(description="Compare query rewriting on the original Gemini vector benchmark.")
    commands = cli.add_subparsers(dest="command", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    shared.add_argument("--output", type=Path, required=True)
    run = commands.add_parser("run", parents=[shared])
    run.add_argument("--gemini-snapshot", type=Path, required=True)
    run.add_argument("--gemini-baseline", type=Path, required=True)
    run.add_argument("--live", action="store_true", help="Opt in to Gemini generation and changed-query embeddings.")
    replay = commands.add_parser("replay", parents=[shared])
    replay.add_argument("--comparison", type=Path, required=True, help="Stage 5 comparison or raw capture JSON.")
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    phase = "input verification"
    try:
        verify_destination(args.output)
        benchmark = load_dataset(args.dataset)
        if args.command == "run":
            phase = "retrieval and provider capture"
            prepared = prepare(args, benchmark, settings())
            args.output.mkdir(parents=True, exist_ok=True)
            write_json(args.output/"capture.json", prepared)
        else:
            loaded = json.loads(args.comparison.read_bytes())
            prepared = loaded.get("capture", loaded)
        phase = "comparison"
        from app.evaluation.query_rewriting_report import comparison, markdown

        result = comparison(benchmark, prepared, args.command)
        args.output.mkdir(parents=True, exist_ok=True)
        write_json(args.output/"comparison.json", result)
        (args.output/"comparison.md").write_text(markdown(result), encoding="utf-8")
        print(f"{result['status']} comparison exported.", flush=True)
        return 0 if result["status"] == "PASS" else 1
    except Exception as exc:
        print(f"FAIL {phase} ({type(exc).__name__}). Details withheld to protect configuration.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
