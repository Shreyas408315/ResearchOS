import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from app.core.config import settings
from app.evaluation.__main__ import DEFAULT_DATASET, retrieval_settings, write_json
from app.evaluation.compare_embeddings import CONTROLS, DATASET_SHA256, fingerprint, hardware, replay_matches
from app.evaluation.dataset import Benchmark, load_dataset
from app.evaluation.reports import build_report
from app.evaluation.rerank_candidates import DEPTHS, CandidateSnapshot, capture_pools
from app.evaluation.reranker import RerankFailure, file_digest, local_server, rerank
from app.evaluation.retrieval import Observation, RankedPassage, RetrievalRun, VectorSnapshot

SCORE_TOLERANCE = 1e-6


def observe_vector(benchmark: Benchmark, snapshot: CandidateSnapshot, config):
    observed = {
        key: Observation(tuple(RankedPassage(hit.key, hit.document, hit.page, hit.distance) for hit in pool.production),
                         pool.vector_ms)
        for key, pool in snapshot.questions.items()
    }
    return build_report(
        benchmark, RetrievalRun(observed, snapshot.authorization, snapshot.database), retrieval_settings(config),
    )


def export_pool(pool):
    candidates = []
    for item in pool.candidates:
        row = asdict(item)
        row.pop("content")
        for key in ("chunk_id", "owner_id", "project_id"):
            row[key] = str(row[key])
        candidates.append(row)
    return {"production_count": len(pool.production), "candidates": candidates,
            "vector_ms": pool.vector_ms, "candidate_ms": pool.candidate_ms}


def export_ranking(result) -> dict:
    return {
        "ranking": [item.key for item in result.ranking],
        "scores": list(result.scores), "status": result.status, "failure": result.failure,
        "truncated": result.truncated, "model_ms": result.model_ms, "rerank_ms": result.rerank_ms,
    }


def scoring(benchmark: Benchmark, snapshot: CandidateSnapshot, args, final_limit: int) -> tuple[dict, dict, dict]:
    runs = {str(depth): {} for depth in DEPTHS}
    resources = {}
    repeated = {"observed_pairs": 0, "max_absolute_delta": None, "matching_rankings": False}
    try:
        with local_server(args.model, args.server, args.output / "runtime.log", args.threads) as runtime:
            sample = benchmark.questions[0]
            cold = rerank(sample.question, snapshot.questions[sample.id].candidates[:5], final_limit, runtime.scorer.score)
            cpu_before = runtime.cpu_seconds()
            began = perf_counter()
            for index, question in enumerate(benchmark.questions):
                pool = snapshot.questions[question.id]
                shift = index % len(DEPTHS)
                for depth in DEPTHS[shift:] + DEPTHS[:shift]:
                    runs[str(depth)][question.id] = export_ranking(
                        rerank(question.question, pool.candidates[:depth], final_limit, runtime.scorer.score)
                    )
                if (index + 1) % 9 == 0:
                    print(f"Scored {index + 1}/{len(benchmark.questions)} questions at all three pool limits.", flush=True)
            elapsed = perf_counter() - began
            cpu_after = runtime.cpu_seconds()
            resources = {
                "run_status": "started",
                "hardware": hardware(), "threads": args.threads, "device": "CPU",
                "gpu_allocation_bytes": 0,
                "cold_load_ms": runtime.cold_load_ms,
                "cold_first_scoring_ms": cold.model_ms, "cold_first_status": cold.status,
                "warm_scoring_wall_s": elapsed,
                "server_cpu_seconds": (cpu_after - cpu_before) if cpu_before is not None and cpu_after is not None else None,
                "peak_sampled_process_tree_rss_bytes": runtime.memory.peak_bytes,
                "runtime_executable_sha256": file_digest(args.server),
                "runtime_directory_bytes": sum(item.stat().st_size for item in args.server.parent.rglob("*") if item.is_file()),
            }
            repeated = verify_scores(snapshot, runs, sample.id, export_ranking(cold))
    except RerankFailure as exc:
        code = exc.args[0] if exc.args else "model_load"
        for depth in DEPTHS:
            for question in benchmark.questions:
                pool = snapshot.questions[question.id].candidates[:depth]
                if question.id not in runs[str(depth)]:
                    runs[str(depth)][question.id] = {
                        "ranking": [hit.key for hit in pool[:final_limit]], "scores": [],
                        "status": "vector_fallback" if pool else "no_candidates", "failure": code if pool else None,
                        "truncated": 0, "model_ms": None, "rerank_ms": None,
                    }
        resources.update(run_status="failed", failure=code)
    return runs, resources, repeated


def verify_scores(snapshot: CandidateSnapshot, runs: dict, sample_id: str, cold: dict) -> dict:
    changes = []
    identical_pools = 0
    same_rankings = True
    for key, pool in snapshot.questions.items():
        first, second, third = (runs[str(depth)][key] for depth in DEPTHS)
        if len(pool.candidates) <= 10 and second["status"] == third["status"] == "scored":
            identical_pools += 1
            same_rankings &= second["ranking"] == third["ranking"]
            changes.extend(abs(a - b) for a, b in zip(second["scores"], third["scores"], strict=True))
        if first["status"] == second["status"] == "scored":
            changes.extend(abs(a - b) for a, b in zip(first["scores"], second["scores"][:5], strict=True))
    hot = runs["5"][sample_id]
    if cold["status"] == hot["status"] == "scored":
        same_rankings &= cold["ranking"] == hot["ranking"]
        changes.extend(abs(a - b) for a, b in zip(cold["scores"], hot["scores"], strict=True))
    largest = max(changes) if changes else None
    return {
        "identical_deep_pools": identical_pools,
        "observed_pairs": len(changes), "max_absolute_delta": largest,
        "absolute_tolerance": SCORE_TOLERANCE,
        "matching_rankings": bool(identical_pools) and same_rankings,
        "status": "PASS" if identical_pools and same_rankings and largest is not None and largest <= SCORE_TOLERANCE else "FAIL",
    }


def prepare_capture(args, benchmark):
    original = json.loads(args.gemini_baseline.read_bytes())
    vector_hash = fingerprint(args.gemini_snapshot)
    if (
        benchmark.sha256 != DATASET_SHA256 or original["dataset"]["sha256"] != DATASET_SHA256
        or vector_hash != original["run"]["snapshot_sha256"]
        or args.output.resolve() == args.gemini_baseline.resolve().parent
    ):
        raise ValueError("The Stage 1 dataset, vectors and archived baseline must match.")
    config = settings()
    vectors = VectorSnapshot.model_validate_json(args.gemini_snapshot.read_bytes())
    snapshot = capture_pools(benchmark, vectors, config)
    vector = observe_vector(benchmark, snapshot, config)
    if not replay_matches(vector, original) or any(
        vector["retrieval"][key] != original["retrieval"][key] for key in CONTROLS
    ):
        raise ValueError("Vector reproduction or retrieval controls differ from the Stage 1 baseline.")
    print("PASS exact baseline and isolated candidate scopes verified before inference.", flush=True)
    pools = {key: export_pool(pool) for key, pool in snapshot.questions.items()}
    runs, resources, repeated = scoring(benchmark, snapshot, args, config.research_top_k)
    return {
        "capture_version": "stage4-reranking-v1",
        "dataset_sha256": benchmark.sha256,
        "baseline": vector, "pools": pools, "runs": runs,
        "runtime": resources, "score_reproducibility": repeated,
        "inputs": {"dataset_file_sha256": fingerprint(args.dataset), "stage1_report_sha256": fingerprint(args.gemini_baseline),
                   "gemini_snapshot_sha256": vector_hash},
    }


def parser():
    cli = argparse.ArgumentParser(description="Compare pinned cross-encoder reranking with Gemini vector retrieval.")
    commands = cli.add_subparsers(dest="command", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    shared.add_argument("--output", type=Path, required=True)
    run = commands.add_parser("run", parents=[shared])
    run.add_argument("--gemini-baseline", type=Path, required=True)
    run.add_argument("--gemini-snapshot", type=Path, required=True)
    run.add_argument("--model", type=Path, required=True)
    run.add_argument("--server", type=Path, required=True)
    run.add_argument("--threads", type=int, default=4)
    replay = commands.add_parser("replay", parents=[shared])
    replay.add_argument("--capture", type=Path, required=True, help="Stage 4 score capture JSON or comparison.json.")
    return cli


def verify_destination(output: Path):
    report = output / "comparison.json"
    if report.exists() or (output / "comparison.md").exists():
        if not report.is_file() or json.loads(report.read_bytes()).get("comparison_kind") != "stage4-reranking":
            raise ValueError("Output directory already contains another comparison.")


def main(argv=None):
    args = parser().parse_args(argv)
    phase = "input verification"
    try:
        verify_destination(args.output)
        benchmark = load_dataset(args.dataset)
        args.output.mkdir(parents=True, exist_ok=True)
        if args.command == "run":
            if not 1 <= args.threads <= 16:
                raise ValueError("Threads must be between one and sixteen.")
            phase = "candidate and model capture"
            capture = prepare_capture(args, benchmark)
            write_json(args.output / "score-capture.json", capture)
        else:
            loaded = json.loads(args.capture.read_bytes())
            capture = loaded.get("capture", loaded)
        phase = "reporting"
        from app.evaluation.reranking_report import comparison, markdown

        report = comparison(benchmark, capture, args.command)
        write_json(args.output / "comparison.json", report)
        (args.output / "comparison.md").write_text(markdown(report), encoding="utf-8")
        print(f"{report['status']} comparison exported.")
        return 0 if report["status"] == "PASS" else 1
    except Exception as exc:
        print(f"FAIL {phase} ({type(exc).__name__}); SQL and input details withheld.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
