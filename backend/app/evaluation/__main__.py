import argparse
import asyncio
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from pydantic import ValidationError

from app.core.config import Settings, settings
from app.evaluation.dataset import Benchmark, load_dataset
from app.evaluation.reports import CitationReview, build_report, compare_baseline, markdown
from app.evaluation.retrieval import BACKEND, VectorSnapshot, capture_vectors, execute, isolated_database, payloads
from app.repositories import research
from app.services import research_embeddings
from app.services.ai.providers.gemini import GeminiProvider
from app.services.research_embeddings import EmbeddingFailure, GeminiEmbedder

DEFAULT_DATASET = BACKEND / "evaluation" / "datasets" / "retrieval-v1.json"


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description="Evaluate ResearchOS retrieval against isolated synthetic data.")
    commands = cli.add_subparsers(dest="command", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--dataset", type=Path, default=DEFAULT_DATASET, help="Versioned synthetic dataset JSON.")
    commands.add_parser("validate", parents=[shared], help="Validate the corpus and its manual judgments offline.")
    run = commands.add_parser("run", parents=[shared], help="Evaluate the current PostgreSQL retrieval pipeline.")
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("--live-embeddings", action="store_true", help="Opt in to Gemini embedding calls only.")
    source.add_argument("--snapshot", type=Path, help="Replay compatible recorded vectors offline.")
    run.add_argument("--output", type=Path, required=True, help="Directory for JSON and Markdown reports.")
    run.add_argument("--baseline", type=Path, help="Compare with a previous report.json from the same dataset.")
    run.add_argument("--citation-review", type=Path, help="Optional manually reviewed generation citations.")
    return cli


async def capture_live(benchmark: Benchmark, config: Settings) -> VectorSnapshot:
    if not config.gemini_api_key:
        raise EmbeddingFailure("missing_credentials")
    provider = GeminiProvider(config.gemini_api_key.get_secret_value())
    try:
        return await capture_vectors(benchmark, config, GeminiEmbedder(provider.aio.models, config))
    finally:
        await provider.aclose()


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def retrieval_settings(config: Settings) -> dict:
    return {
        "embedding_model": config.research_embedding_model,
        "dimensions": config.research_embedding_dimensions,
        "top_k": config.research_top_k,
        "max_cosine_distance": config.research_max_cosine_distance,
        "candidate_limit": config.research_top_k * research.CANDIDATE_MULTIPLIER,
        "overlap_threshold": research.OVERLAP_THRESHOLD,
        "chunk_chars": config.research_chunk_chars,
        "chunk_overlap": config.research_chunk_overlap,
        "retrieval_source_sha256": hashlib.sha256(Path(research.__file__).read_bytes()).hexdigest(),
        "embedding_source_sha256": hashlib.sha256(Path(research_embeddings.__file__).read_bytes()).hexdigest(),
    }


def benchmark_run(args: argparse.Namespace, benchmark: Benchmark, config: Settings) -> dict:
    tuple(payloads(benchmark, config))
    review = CitationReview.model_validate_json(args.citation_review.read_bytes()) if args.citation_review else None
    reference = args.baseline.read_bytes() if args.baseline else None
    args.output.mkdir(parents=True, exist_ok=True)
    if args.live_embeddings:
        if not config.gemini_api_key:
            raise EmbeddingFailure("missing_credentials")
        print("Capturing live Gemini embeddings for the synthetic benchmark.", flush=True)
        start = perf_counter()
        snapshot = asyncio.run(capture_live(benchmark, config))
        capture_ms = (perf_counter() - start) * 1000
        snapshot_bytes = snapshot.model_dump_json().encode()
        (args.output / "embeddings.json").write_bytes(snapshot_bytes)
    else:
        capture_ms = None
        snapshot_bytes = args.snapshot.read_bytes()
        snapshot = VectorSnapshot.model_validate_json(snapshot_bytes)
    snapshot.validate_for(benchmark, config)
    with isolated_database(config) as db:
        run = execute(db, benchmark, snapshot, config)
    report = build_report(benchmark, run, retrieval_settings(config), review)
    report["run"] = {
        "mode": "live_gemini" if args.live_embeddings else "snapshot_replay",
        "timestamp": datetime.now(UTC).isoformat(),
        "embedding_capture_ms": capture_ms,
        "snapshot_sha256": hashlib.sha256(snapshot_bytes).hexdigest(),
    }
    if reference is not None:
        report["comparison"] = compare_baseline(report, json.loads(reference))
        report["comparison"]["baseline_sha256"] = hashlib.sha256(reference).hexdigest()
    write_json(args.output / "report.json", report)
    (args.output / "report.md").write_text(markdown(report), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        benchmark = load_dataset(args.dataset)
        if args.command == "validate":
            print(f"Validated dataset {benchmark.version}: {len(benchmark.questions)} questions, "
                  f"{len(benchmark.catalog)} passages, {len(benchmark.scopes)} scopes.")
            print(f"Dataset SHA-256: {benchmark.sha256}")
            return 0
        report = benchmark_run(args, benchmark, settings())
        if not all(report["authorization"].values()):
            print("Retrieval scope verification failed. The sanitized report is available.", file=sys.stderr)
            return 1
        print(f"Evaluated {report['summary']['query_count']} questions. Wrote report.json and report.md.")
        return 0
    except ValidationError as exc:
        print(f"Evaluation input validation failed ({exc.error_count()} errors).", file=sys.stderr)
    except EmbeddingFailure as exc:
        if exc.args == ("missing_credentials",):
            print("Live embeddings require a locally configured Gemini API key. No provider call was made.",
                  file=sys.stderr)
        else:
            print("Embedding capture or validation failed. No retrieval scores were generated.", file=sys.stderr)
    except Exception as exc:
        print(f"Evaluation failed ({type(exc).__name__}). Details withheld to protect configuration.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
