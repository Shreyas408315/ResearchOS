import argparse
import asyncio
import json
import sys
from dataclasses import asdict
from pathlib import Path

from app.core.config import settings
from app.evaluation.__main__ import DEFAULT_DATASET, write_json
from app.evaluation.compare_context_compression import freeze, restore_sources
from app.evaluation.compare_embeddings import DATASET_SHA256, fingerprint
from app.evaluation.dataset import load_dataset
from app.evaluation.expanded_benchmark import DEFAULT_EXPANDED, load_expanded
from app.evaluation.retrieval import VectorSnapshot, isolated_database, seed
from app.evaluation.retrieval_probes import embedding_probe, grounded_fixtures, grounding_limitations, lifecycle_checks
from app.evaluation.retrieval_tuning import (
    candidate_statement, catalog_indexes, chunk_sensitivity, plan_summary, production_parameters, run_group, variants,
)
from app.services.ai.providers.gemini import GeminiProvider
from app.services.research_embeddings import GeminiEmbedder

KIND = "stage7-retrieval-readiness"
HISTORY = {
    "stage1": "baseline-v1/report.json", "stage2": "stage2-comparison/comparison.json",
    "stage3": "stage3-hybrid/comparison.json", "stage4": "stage4-reranking/comparison.json",
    "stage5": "stage5-query-rewriting/comparison.json", "stage5_mock": "stage5-query-rewriting-mock/comparison.json",
    "stage6": "stage6-context-compression/comparison.json",
}


def historical_evidence(root, dataset_hash):
    paths = {key: root / path for key, path in HISTORY.items()}
    reports = {key: json.loads(path.read_bytes()) for key, path in paths.items()}
    if any(report["dataset"]["sha256"] != dataset_hash for report in reports.values()):
        raise ValueError("Historical reports differ from the frozen benchmark.")
    a, b, c, d, e, f, g = (reports[key] for key in HISTORY)
    hybrid = max((name for name in c["methods"] if name.startswith("rrf-")),
                 key=lambda name: c["methods"][name]["summary"]["scores"]["ndcg"]["5"])
    bge = b["bge_m3"]["summary"]["scores"]
    rerank = d["reranked"][d["best_pool_by_ndcg_at_5"]]
    best_context = g["methods"]["focused-50"]["summary"]
    decisions = {
        "stage1": {"decision": "Freeze the original Gemini vector baseline", "scores": a["summary"]["scores"],
                   "case_count": a["summary"]["query_count"], "capture_ms_mixed_batches": a["run"]["embedding_capture_ms"],
                   "failure_counts": a["failure_counts"]},
        "stage2": {"decision": b["recommendation"], "tested_bge_ndcg_at_5": bge["ndcg"]["5"], "tested_bge_mrr": bge["mrr"]},
        "stage3": {"decision": c["recommendation"], "best_hybrid": hybrid,
                   "best_hybrid_ndcg_at_5": c["methods"][hybrid]["summary"]["scores"]["ndcg"]["5"]},
        "stage4": {"decision": d["recommendation"], "best_ndcg_at_5": rerank["summary"]["scores"]["ndcg"]["5"],
                   "best_median_ms": rerank["timing"]["query_total_ms"]["p50"]},
        "stage5": {"decision": e["recommendation"], "live_changed_query_quality": e["live_changed_query_quality"],
                   "live_attempts": sum(method["provider"]["provider_attempts"] for method in e["methods"].values()),
                   "live_changed_vectors": e["live_changed_query_vectors"],
                   "mock_changed": f["methods"]["multi"]["rewriting"]["changed_queries"]},
        "stage6": {"decision": g["recommendation"], "context_reduction": best_context["context_reduction"],
                   "prompt_reduction": best_context["prompt_reduction"], "live_answer_quality": g["live_answer_quality"]},
    }
    return a, {
        key: {"relative_path": HISTORY[key], "sha256": fingerprint(paths[key]), "findings": value}
        for key, value in decisions.items()
    } | {"stage5_mock": {"relative_path": HISTORY["stage5_mock"], "sha256": fingerprint(paths["stage5_mock"])}}


async def run_live_probe(db, config, benchmark, scopes):
    if not config.gemini_api_key:
        return {"status": "NOT VERIFIED", "reason": "missing_credentials", "samples": []}
    provider = GeminiProvider(config.gemini_api_key.get_secret_value())
    try:
        samples = await embedding_probe(db, config, benchmark, scopes, GeminiEmbedder(provider.aio.models, config))
    finally:
        await provider.aclose()
    return {"status": "MEASURED LOCALLY" if any(row["outcome"] == "succeeded" for row in samples) else "NOT VERIFIED",
            "samples": samples}


def capture(args, benchmark, config):
    originals = args.history_root/"baseline-v1"/"embeddings.json"
    baseline_archive, history = historical_evidence(args.history_root, benchmark.sha256)
    if benchmark.sha256 != DATASET_SHA256 or fingerprint(originals) != baseline_archive["run"]["snapshot_sha256"]:
        raise ValueError("Original Stage 1 dataset or embedding snapshot differs.")
    snapshot = VectorSnapshot.model_validate_json(originals.read_bytes())
    baseline, frozen = freeze(benchmark, config, snapshot, baseline_archive)
    print("PASS frozen Stage 1 ranks, distances, text, scope and citation identities.", flush=True)
    production = production_parameters(config)
    singles, combos = variants(production)
    parameters = {"production": production, **singles, **combos}
    sample = benchmark.questions[0]
    with isolated_database(config) as db:
        scopes = seed(db, benchmark, snapshot, config)
        observations = run_group(db, config, benchmark, snapshot, scopes, {"production": production, **singles})
        print(f"Measured {len(singles)} single-parameter alternatives.", flush=True)
        observations.update(run_group(db, config, benchmark, snapshot, scopes, combos))
        print(f"Measured {len(combos)} planned combinations.", flush=True)
        scope, vector = scopes[sample.scope], snapshot.queries[sample.id]
        plan = plan_summary(db, candidate_statement(config, scope.owner, scope.project, vector, production))
        indexes = catalog_indexes(db)
        live = (asyncio.run(run_live_probe(db, config, benchmark, scopes)) if args.live_embedding_probe else {
            "status": "NOT VERIFIED", "reason": "offline_capture", "samples": [],
        })
    with isolated_database(config) as db:
        scopes = seed(db, benchmark, snapshot, config)
        scope = scopes[sample.scope]
        unrelated = next(value.owner for value in scopes.values() if value.owner != scope.owner)
        lifecycle = lifecycle_checks(db, config, scope, snapshot.queries[sample.id], unrelated)
    if not all(lifecycle.values()):
        raise ValueError("The scoped retrieval lifecycle check failed.")
    fixture = asyncio.run(grounded_fixtures(benchmark, config, baseline, frozen))
    source = restore_sources(benchmark, sample, frozen[sample.id], baseline["questions"][0]["ranking"])[0].passage
    expanded = load_expanded(args.expanded)
    return {
        "baseline": baseline, "frozen": frozen, "history": history,
        "inputs": {"dataset_sha256": benchmark.sha256, "saved_vectors_sha256": fingerprint(originals),
                   "expanded_manifest_sha256": fingerprint(args.expanded)},
        "parameters": {name: asdict(value) for name, value in parameters.items()},
        "single_parameter_methods": list(singles), "combined_methods": list(combos),
        "experiment_rationale": {
            "threshold-and-scan": "Test tighter admission and a smaller scan cap together while keeping final depth fixed.",
            "threshold-and-depth": "Test whether a tighter distance cutoff can control noise when final depth expands.",
        },
        "observations": observations, "chunking": chunk_sensitivity(benchmark, config),
        "plan": plan, "public_indexes": indexes, "live_embedding": live,
        "lifecycle": lifecycle, "grounded_fixture": fixture, "citation_limitations": grounding_limitations(source),
        "expanded_benchmark": expanded.summary(),
    }


def parser():
    cli = argparse.ArgumentParser(description="Verify the final Phase 4 retrieval configuration.")
    commands = cli.add_subparsers(dest="command", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    shared.add_argument("--output", type=Path, required=True)
    run = commands.add_parser("run", parents=[shared])
    run.add_argument("--history-root", type=Path, required=True)
    run.add_argument("--expanded", type=Path, default=DEFAULT_EXPANDED)
    run.add_argument("--live-embedding-probe", action="store_true",
                     help="Time up to six Gemini query embeddings. Retrieval experiments still use saved vectors.")
    replay = commands.add_parser("replay", parents=[shared])
    replay.add_argument("--capture", type=Path, required=True)
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    stage = "input verification"
    try:
        target = args.output / "production-readiness.json"
        if (args.output/"report.json").exists() or (args.output/"comparison.json").exists() or (
            target.exists() and json.loads(target.read_bytes()).get("kind") != KIND
        ):
            raise ValueError("Output directory belongs to another benchmark.")
        benchmark = load_dataset(args.dataset)
        args.output.mkdir(parents=True, exist_ok=True)
        stage = "controlled capture"
        if args.command == "run":
            captured = capture(args, benchmark, settings())
            write_json(args.output/"capture.json", captured)
        else:
            source = json.loads(args.capture.read_bytes())
            captured = source.get("capture", source)
        stage = "readiness report"
        from app.evaluation.retrieval_readiness_report import markdown, report

        result = report(benchmark, captured, args.command)
        write_json(target, result)
        (args.output/"production-readiness.md").write_text(markdown(result), encoding="utf-8")
        print(f"{result['status']} readiness report exported.", flush=True)
        return 0 if result["status"] == "PASS" else 1
    except Exception as exc:
        print(f"FAIL {stage} ({type(exc).__name__}); details withheld to protect configuration.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
