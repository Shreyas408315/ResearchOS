import argparse
import hashlib
import json
import os
import platform
import re
import sys
from dataclasses import asdict
from math import ceil
from pathlib import Path
from statistics import fmean, median

from sqlalchemy import text

from app.core.config import Settings, settings
from app.evaluation.__main__ import DEFAULT_DATASET, retrieval_settings, write_json
from app.evaluation.bge import (
    BGE_ASSET_BYTES, BGE_ASSET_SHA256, BGE_CONTEXT_TOKENS, BGE_DIMENSIONS, BGE_FILENAME,
    BGE_MODEL, BGE_REPOSITORY, BGE_REVISION, BGE_UPSTREAM_REVISION, OLLAMA_VERSION,
    BgeEmbedder, BgeFailure, local_runtime,
)
from app.evaluation.dataset import Benchmark, load_dataset
from app.evaluation.metrics import RANK_METRICS
from app.evaluation.reports import build_report, compare_baseline
from app.evaluation.retrieval import VectorSnapshot, execute, isolated_database, payloads

DATASET_SHA256 = "055f8a0c01b31e4e7ff5c7fa2fc0b567559d90a9242a481f897f43ac98e44d62"
GEMINI_MODEL = "gemini-embedding-2"
GEMINI_DIMENSIONS = 768
WEIGHTS_URL = f"https://huggingface.co/{BGE_REPOSITORY}/resolve/{BGE_REVISION}/{BGE_FILENAME}"
CONTROLS = ("top_k", "max_cosine_distance", "candidate_limit", "overlap_threshold",
            "chunk_chars", "chunk_overlap", "engine", "distance", "server_version", "pgvector",
            "retrieval_source_sha256", "embedding_source_sha256")


def evaluation_config(production: Settings) -> Settings:
    # Both repositories consume the same shape. The candidate ID is deliberately
    # kept out of production settings validation and used only in the private schema.
    return production.model_copy(update={
        "research_embedding_model": BGE_MODEL, "research_embedding_dimensions": BGE_DIMENSIONS,
    })


def constrain_vector_column(db, dimensions: int) -> str:
    if db.get_bind().dialect.name != "postgresql" or dimensions not in (GEMINI_DIMENSIONS, BGE_DIMENSIONS):
        raise ValueError("A vector dimension can only be selected inside an isolated benchmark schema.")
    schema = db.scalar(text("SELECT current_schema()"))
    if not isinstance(schema, str) or not re.fullmatch(r"retrieval_eval_[0-9a-f]{32}", schema):
        raise ValueError("Refusing to alter a vector column outside an isolated benchmark schema.")
    db.execute(text(f"ALTER TABLE {schema}.research_chunks ALTER COLUMN embedding TYPE public.vector({dimensions})"))
    typmod = db.scalar(text(
        "SELECT atttypmod FROM pg_attribute WHERE attrelid = to_regclass('research_chunks') "
        "AND attname = 'embedding' AND atttypid = 'public.vector'::regtype"
    ))
    if typmod != dimensions:
        raise RuntimeError("Candidate vector storage dimension could not be verified.")
    return f"public.vector({dimensions})"


def evaluate(benchmark: Benchmark, vectors: VectorSnapshot, production: Settings, model: Settings) -> dict:
    with isolated_database(production) as db:
        column = constrain_vector_column(db, model.research_embedding_dimensions)
        run = execute(db, benchmark, vectors, model)
    report = build_report(benchmark, run, retrieval_settings(model))
    report["retrieval"]["isolated_vector_column"] = column
    return report


def replay_matches(current: dict, reference: dict) -> bool:
    def identities(report):
        return {
            item["id"]: [(hit["rank"], hit["passage"], hit.get("document"), hit.get("page")) for hit in item["ranking"]]
            for item in report["questions"]
        }

    return (
        current["summary"]["scores"] == reference["summary"]["scores"]
        and identities(current) == identities(reference)
        and current["summary"].get("empty_result_rate") == reference["summary"].get("empty_result_rate")
    )


def summarize_timings(values: list[float]) -> dict | None:
    if not values:
        return None
    ordered = sorted(values)
    return {"count": len(ordered), "mean": fmean(ordered), "p50": median(ordered),
            "p95": ordered[ceil(.95 * len(ordered)) - 1], "max": ordered[-1]}


def fingerprint(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def hardware() -> dict:
    processor = platform.processor()
    if os.name == "nt":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                processor = winreg.QueryValueEx(key, "ProcessorNameString")[0]
        except OSError:
            pass
    memory = None
    try:
        import psutil

        memory = psutil.virtual_memory().total
    except ImportError:
        pass
    return {
        "os": platform.platform(), "architecture": platform.machine(), "cpu": processor,
        "logical_cpus": os.cpu_count(), "host_ram_bytes": memory, "python": platform.python_version(),
    }


def capture_bge(args, benchmark: Benchmark, candidate: Settings) -> tuple[VectorSnapshot, dict]:
    raw_passages, raw_queries = {}, {}
    document_batches, query_samples = [], {}
    docs = tuple(payloads(benchmark, candidate))
    with local_runtime(args.model_file, args.output / "local-runtime", executable=args.ollama) as runtime:
        embedder = BgeEmbedder(runtime.client, batch_size=args.batch_size, threads=args.threads, device=args.device)
        for document in docs:
            for start in range(0, len(document.pages), args.batch_size):
                pages = document.pages[start:start + args.batch_size]
                result = embedder.embed([f"{document.title}\n{page.text}" for page in pages])
                raw_passages.update((page.id, row) for page, row in zip(pages, result.vectors, strict=True))
                document_batches.append(asdict(result.measurement))
        for item in benchmark.questions:
            result = embedder.embed([item.question])
            raw_queries[item.id], = result.vectors
            query_samples[item.id] = asdict(result.measurement)
        placement = runtime.placement(args.device)

    snapshot = VectorSnapshot(
        dataset_sha256=benchmark.sha256, model=BGE_MODEL, dimensions=BGE_DIMENSIONS,
        passages=raw_passages, queries=raw_queries,
    )
    snapshot.validate_for(benchmark, candidate)
    telemetry = {
        "source": "local_ollama",
        "runtime_version": OLLAMA_VERSION,
        "model_file_sha256": BGE_ASSET_SHA256,
        "model_file_bytes": BGE_ASSET_BYTES,
        "hardware": hardware(),
        "threads": args.threads,
        "batch_size_limit": args.batch_size,
        "context_tokens": BGE_CONTEXT_TOKENS,
        "truncation": "reject",
        "pooling": runtime.metadata["pooling"],
        "normalization": "L2; adapter also validates and re-normalizes",
        "server_startup_ms": runtime.startup_ms,
        "local_model_import_ms": runtime.import_ms,
        "peak_sampled_process_tree_rss_bytes": runtime.memory.peak_bytes,
        "process_rss_sample_interval_ms": 50 if runtime.memory.peak_bytes is not None else None,
        **placement,
        "document_batches": document_batches,
        "query_samples": query_samples,
    }
    return snapshot, telemetry


def throughput(items: int, elapsed_ms: float) -> float | None:
    return 1000 * items / elapsed_ms if elapsed_ms else None


def bge_performance(telemetry: dict | None, report: dict) -> dict:
    if not telemetry:
        return {"status": "NOT VERIFIED", "retrieval_ms": report["summary"]["retrieval_ms"],
                "reason": "Snapshot replay measured database retrieval only."}
    docs = telemetry["document_batches"]
    warmed = docs[1:]
    queries = telemetry["query_samples"]
    query_ms = [item["wall_ms"] for item in queries.values()]
    total_ms = [item["retrieval_ms"] + queries[item["id"]]["wall_ms"] for item in report["questions"]]
    return {
        "status": "PASS",
        "cold_first_document_batch_ms": docs[0]["wall_ms"],
        "first_local_model_load_ms": docs[0]["load_ms"],
        "warm_document_batch_ms": summarize_timings([item["wall_ms"] for item in warmed]),
        "warm_document_ms_per_passage_amortized": summarize_timings(
            [item["wall_ms"] / item["items"] for item in warmed],
        ),
        "document_passages_per_s": throughput(sum(item["items"] for item in docs), sum(item["wall_ms"] for item in docs)),
        "warm_document_passages_per_s": throughput(
            sum(item["items"] for item in warmed), sum(item["wall_ms"] for item in warmed),
        ),
        "query_embedding_ms": summarize_timings(query_ms),
        "query_embeddings_per_s": throughput(len(query_ms), sum(query_ms)),
        "retrieval_ms": report["summary"]["retrieval_ms"],
        "query_embedding_plus_retrieval_ms": summarize_timings(total_ms),
    }


def compare(gemini: dict, bge: dict, archived: dict, telemetry: dict | None) -> dict:
    if any(gemini["retrieval"][key] != bge["retrieval"][key] for key in CONTROLS):
        raise ValueError("Candidate and baseline retrieval controls differ.")
    delta = compare_baseline(bge, gemini)
    failure_keys = gemini["failure_counts"].keys() | bge["failure_counts"].keys()
    before, after = (item["summary"]["scores"] for item in (gemini, bge))
    changes = {
        "recall@5": after["recall"]["5"] - before["recall"]["5"],
        "precision@1": after["precision"]["1"] - before["precision"]["1"],
        "MRR": after["mrr"] - before["mrr"],
        "nDCG@5": after["ndcg"]["5"] - before["ndcg"]["5"],
    }
    for category in ("multi_document", "paraphrase", "terminology"):
        old, new = (item["by_category"][category]["scores"]["mrr"] for item in (gemini, bge))
        changes[f"{category} MRR"] = new - old
    wins = [label for label, change in changes.items() if change > 0]
    losses = [label for label, change in changes.items() if change < 0]
    decision = "Retain Gemini Embedding 2 in production pending a larger benchmark and a production-host cost and capacity comparison."
    analysis = {
        "candidate_improvements": wins,
        "candidate_regressions": losses,
        "candidate_untied_metrics": changes,
    }
    reference_cases = {item["id"]: item for item in gemini["questions"]}
    changed_cases = []
    for current in bge["questions"]:
        old = reference_cases[current["id"]]
        if old["failures"] == current["failures"] and old["metrics"] == current["metrics"]:
            continue
        changed_cases.append({
            "id": current["id"],
            "gemini_first_three": [hit["passage"] for hit in old["ranking"][:3]],
            "bge_first_three": [hit["passage"] for hit in current["ranking"][:3]],
            "gemini_failures": old["failures"],
            "bge_failures": current["failures"],
        })
    return {
        "comparison_version": 1,
        "dataset": gemini["dataset"],
        "gemini_reproduced": replay_matches(gemini, archived),
        "models": {
            "gemini": {
                "id": GEMINI_MODEL, "dimensions": GEMINI_DIMENSIONS, "revision": None,
                "revision_status": "NOT VERIFIED; the API uses a managed model ID",
                "preprocessing": "Production title/text and task/query formatting",
                "pooling": "Provider-managed", "normalization": "Provider output used as returned with pgvector cosine",
            },
            "bge_m3": {
                "id": BGE_MODEL, "dimensions": BGE_DIMENSIONS, "upstream_reference_revision": BGE_UPSTREAM_REVISION,
                "artifact_repo": BGE_REPOSITORY, "artifact_revision": BGE_REVISION,
                "artifact_sha256": BGE_ASSET_SHA256, "artifact_bytes": BGE_ASSET_BYTES,
                "artifact_url": WEIGHTS_URL,
                "quantization": "Q5_K_M", "preprocessing": "Title and unchanged passage body separated by newline; bare queries",
                "pooling": "CLS", "normalization": "L2", "context_tokens": BGE_CONTEXT_TOKENS, "truncation": "reject",
            },
        },
        "gemini": gemini, "bge_m3": bge, "delta": delta,
        "failure_deltas": {
            key: bge["failure_counts"].get(key, 0) - gemini["failure_counts"].get(key, 0)
            for key in sorted(failure_keys)
        },
        "performance": {
            "gemini": {
                "status": "PASS", "retrieval_ms": gemini["summary"]["retrieval_ms"],
                "historical_live_embedding_capture_ms": archived["run"].get("embedding_capture_ms"),
                "document_embedding_ms": None, "query_embedding_ms": None,
                "query_embedding_plus_retrieval_ms": None, "peak_memory_bytes": None,
                "details_status": "NOT VERIFIED; Stage 1 stored aggregate capture time only",
            },
            "bge_m3": bge_performance(telemetry, bge),
        },
        "bge_runtime": telemetry,
        "operational": {
            "gemini": {"provider_dependency": "Gemini API credentials, network, provider quotas and rate limits",
                       "cost_status": "NOT VERIFIED", "retry_policy": "Existing Stage 1 embedding adapter"},
            "bge_m3": {"provider_dependency": "Local Ollama and a pinned model file",
                       "cost_status": "NOT VERIFIED", "requirements": "Runtime host, model storage, compute, process capacity and updates"},
        },
        "recommendation": decision,
        "recommendation_evidence": analysis,
        "changed_cases": changed_cases,
    }


def value(number) -> str:
    return "—" if number is None else f"{number:.4f}"


def markdown(result: dict) -> str:
    gemini, bge = result["gemini"], result["bge_m3"]
    dataset = result["dataset"]
    lines = [
        "# ResearchOS Phase 4 Stage 2 embedding comparison", "",
        f"Dataset {dataset['version']} · {dataset['questions']} questions · {dataset['scopes']} scopes · SHA-256 {dataset['sha256']}", "",
        "## Configuration", "",
        f"Gemini Embedding 2 at 768 dimensions used the Stage 1 snapshot. Reproduction **{'PASS' if result['gemini_reproduced'] else 'FAIL'}**.",
        f"BGE-M3 used CLS pooling, L2 normalization, dense 1024-dimensional Q5_K_M weights from revision {BGE_REVISION}.",
        f"The {BGE_ASSET_BYTES:,}-byte model SHA-256 is {BGE_ASSET_SHA256}. The benchmark rejected inputs beyond {BGE_CONTEXT_TOKENS} tokens.",
        "Gemini used its production title/text and task/query wrappers. BGE-M3 used a title and passage body separated by a newline, and a bare question.",
        f"Both used PostgreSQL {gemini['retrieval']['server_version']}, pgvector {gemini['retrieval']['pgvector']}, cosine distance, "
        f"top K of {gemini['retrieval']['top_k']}, distance limit {gemini['retrieval']['max_cosine_distance']}, "
        f"candidate cap {gemini['retrieval']['candidate_limit']}, and overlap threshold {gemini['retrieval']['overlap_threshold']}.", "",
        "## Retrieval quality", "",
        "| Metric | Gemini | BGE-M3 | BGE-M3 − Gemini |", "| --- | ---: | ---: | ---: |",
    ]
    for metric in RANK_METRICS:
        for k in ("1", "3", "5"):
            first = gemini["summary"]["scores"][metric][k]
            second = bge["summary"]["scores"][metric][k]
            lines.append(f"| {metric.replace('_', ' ')}@{k} | {value(first)} | {value(second)} | {value(second - first)} |")
    old, new = (item["summary"]["scores"]["mrr"] for item in (gemini, bge))
    lines.append(f"| MRR | {value(old)} | {value(new)} | {value(new - old)} |")
    lines.extend(["", "### Question categories", "",
                  "| Category | Gemini R@3 | BGE R@3 | Gemini nDCG@5 | BGE nDCG@5 |",
                  "| --- | ---: | ---: | ---: | ---: |"])
    for key, group in gemini["by_category"].items():
        first, second = group["scores"], bge["by_category"][key]["scores"]
        lines.append(f"| {key} | {value(first['recall']['3'] if first else None)} | {value(second['recall']['3'] if second else None)} | "
                     f"{value(first['ndcg']['5'] if first else None)} | {value(second['ndcg']['5'] if second else None)} |")
    lines.extend(["", "### Expected answerability", "",
                  "| Group | Gemini R@5 | BGE R@5 | Gemini empty | BGE empty |",
                  "| --- | ---: | ---: | ---: | ---: |"])
    for key, group in gemini["by_answerability"].items():
        other = bge["by_answerability"][key]
        first, second = group["scores"], other["scores"]
        lines.append(f"| {key} | {value(first['recall']['5'] if first else None)} | {value(second['recall']['5'] if second else None)} | "
                     f"{group['empty_results']}/{group['query_count']} | {other['empty_results']}/{other['query_count']} |")
    lines.extend(["", "No-evidence cases use empty-result and distractor counts. Generation and abstention were outside this evaluation.", "",
                  "### Failure categories", "", "| Flag | Gemini | BGE-M3 |", "| --- | ---: | ---: |"])
    for key in result["failure_deltas"]:
        lines.append(f"| {key.replace('_', ' ')} | {gemini['failure_counts'].get(key, 0)} | {bge['failure_counts'].get(key, 0)} |")
    lines.extend(["", "### Cases with changed scores or failure flags", ""])
    for item in result["changed_cases"]:
        first = ", ".join(value for value in item["gemini_first_three"] if value) or "no passages"
        second = ", ".join(value for value in item["bge_first_three"] if value) or "no passages"
        lines.append(f"- {item['id']} · Gemini top three {first} · BGE-M3 top three {second}")
    lines.extend(["", "## Timing and operating requirements", "",
                  "Gemini live capture from Stage 1 included all document and query embedding calls. Per-call Gemini latency, "
                  "query total, memory, and billing remain **NOT VERIFIED**. Gemini requires API access and is subject to provider rate limits.", "",
                  "| Series in milliseconds | Median | p95 | Max |", "| --- | ---: | ---: | ---: |"])
    timing = result["performance"]
    for label, stats in (
        ("Gemini replay repository retrieval", timing["gemini"]["retrieval_ms"]),
        ("BGE-M3 repository retrieval", timing["bge_m3"]["retrieval_ms"]),
        ("BGE-M3 warm document batch", timing["bge_m3"].get("warm_document_batch_ms")),
        ("BGE-M3 query embedding", timing["bge_m3"].get("query_embedding_ms")),
        ("BGE-M3 query embedding + retrieval", timing["bge_m3"].get("query_embedding_plus_retrieval_ms")),
    ):
        lines.append(f"| {label} | " + " | ".join(value((stats or {}).get(key)) for key in ("p50", "p95", "max")) + " |")
    lines.append(f"\nGemini Stage 1 capture total {value(timing['gemini']['historical_live_embedding_capture_ms'])} ms.")
    if runtime := result["bge_runtime"]:
        sampler = runtime["peak_sampled_process_tree_rss_bytes"]
        lines.extend([
            "", f"BGE-M3 ran on {runtime['hardware']['cpu']} using {runtime['threads']} threads, "
            f"{runtime['observed_device']}, Ollama {runtime['runtime_version']} and Python {runtime['hardware']['python']}.",
            f"First model load {value(timing['bge_m3']['first_local_model_load_ms'])} ms. "
            f"Warm document throughput {value(timing['bge_m3']['warm_document_passages_per_s'])} passages/s. "
            f"Query throughput {value(timing['bge_m3']['query_embeddings_per_s'])} queries/s.",
            f"Sampled peak process-tree working set {sampler:,} bytes." if sampler is not None else "Peak process memory **NOT VERIFIED**.",
            "The query total sums measured embedding and repository times for the same case. It excludes API routing and authentication.",
            "Local deployment requires storage, memory, compute, maintenance and capacity planning. Hosting costs remain **NOT VERIFIED**.",
        ])
    lines.extend(["", "## Scope checks", ""])
    for label, model in (("Gemini", gemini), ("BGE-M3", bge)):
        lines.append(f"- {label}: **{'PASS' if all(model['authorization'].values()) else 'FAIL'}** for owner, sibling project and returned scope.")
    evidence = result["recommendation_evidence"]
    lines.extend(["", "## Recommendation", "", result["recommendation"], "",
                  f"Candidate improvements: {', '.join(evidence['candidate_improvements']) or 'none'}. "
                  f"Candidate regressions: {', '.join(evidence['candidate_regressions']) or 'none'}.",
                  "The comparison covers one small synthetic corpus and one quantized CPU candidate.", "",
                  "Reproduce the run using docs/phase-4-embedding-comparison.md and the saved BGE-M3 vector snapshot."])
    return "\n".join(lines) + "\n"


def parser():
    cli = argparse.ArgumentParser(description="Compare pinned dense BGE-M3 with the Stage 1 Gemini baseline.")
    cli.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    cli.add_argument("--gemini-snapshot", type=Path, required=True)
    cli.add_argument("--gemini-baseline", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--model-file", type=Path, help="Verified pinned GGUF file; runs local BGE-M3 inference.")
    source.add_argument("--bge-snapshot", type=Path, help="Replay saved BGE-M3 vectors without starting Ollama.")
    cli.add_argument("--ollama", default="ollama")
    cli.add_argument("--device", choices=["cpu", "auto", "gpu"], default="cpu")
    cli.add_argument("--threads", type=int, default=4)
    cli.add_argument("--batch-size", type=int, default=8)
    return cli


def run_comparison(args) -> dict:
    benchmark = load_dataset(args.dataset)
    original = json.loads(args.gemini_baseline.read_bytes())
    if (
        benchmark.sha256 != DATASET_SHA256 or original["dataset"]["sha256"] != DATASET_SHA256
        or fingerprint(args.gemini_snapshot) != original["run"]["snapshot_sha256"]
        or args.output.resolve() == args.gemini_baseline.resolve().parent
    ):
        raise ValueError("The Stage 1 dataset, capture, and archived baseline must match.")
    production = settings()
    if (production.research_embedding_model, production.research_embedding_dimensions) != (GEMINI_MODEL, GEMINI_DIMENSIONS):
        raise ValueError("The active embedding configuration does not match Stage 1.")
    snapshot = VectorSnapshot.model_validate_json(args.gemini_snapshot.read_bytes())
    gemini = evaluate(benchmark, snapshot, production, production)
    if not replay_matches(gemini, original) or not all(gemini["authorization"].values()):
        raise ValueError("Gemini reproduction or authorization verification failed.")
    if any(gemini["retrieval"][key] != original["retrieval"][key] for key in CONTROLS):
        raise ValueError("Current retrieval controls differ from the archived Stage 1 run.")
    print("PASS Gemini baseline reproduced from saved vectors.", flush=True)
    args.output.mkdir(parents=True, exist_ok=True)
    candidate = evaluation_config(production)
    if args.model_file:
        print("Capturing dense BGE-M3 embeddings in a private local Ollama process.", flush=True)
        vectors, telemetry = capture_bge(args, benchmark, candidate)
        stored = args.output / "bge-embeddings.json"
        stored.write_text(vectors.model_dump_json(), encoding="utf-8")
    else:
        stored = args.bge_snapshot
        vectors = VectorSnapshot.model_validate_json(stored.read_bytes())
        telemetry = None
    bge = evaluate(benchmark, vectors, production, candidate)
    result = compare(gemini, bge, original, telemetry)
    result["snapshots"] = {"gemini_sha256": fingerprint(args.gemini_snapshot), "bge_sha256": fingerprint(stored),
                           "gemini_reference_report_sha256": fingerprint(args.gemini_baseline)}
    write_json(args.output / "comparison.json", result)
    (args.output / "comparison.md").write_text(markdown(result), encoding="utf-8")
    return result


def main(argv=None) -> int:
    try:
        result = run_comparison(parser().parse_args(argv))
        if not all(result["bge_m3"]["authorization"].values()):
            print("FAIL candidate scope checks. See the sanitized report.", file=sys.stderr)
            return 1
        print("PASS evaluation complete. Wrote comparison.json and comparison.md.")
        return 0
    except BgeFailure as exc:
        print(f"FAIL local BGE-M3 ({exc}). No comparison scores were generated.", file=sys.stderr)
    except Exception as exc:
        print(f"FAIL comparison ({type(exc).__name__}); sensitive diagnostics withheld.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
