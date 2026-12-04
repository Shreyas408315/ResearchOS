"""Replay synthetic data against the running backend without changing its image or public schema."""

import argparse
import inspect
import json
import subprocess
import sys
from pathlib import Path

from app.evaluation.__main__ import DEFAULT_DATASET, write_json
from app.evaluation.retrieval_probes import LIVE_CASES, embedding_probe

WORKER = r"""
import asyncio
import inspect
import json
import re
import sys
import types
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from app.api.v1.endpoints import research as research_endpoint
from app.core.config import settings
from app.repositories import projects, research
from app.services import research_embeddings, research_grounding
from app.services.ai.providers.gemini import GeminiProvider
from app.services.research_embeddings import EmbeddingFailure, GeminiEmbedder
from sqlalchemy import text

def require_isolated(db):
    if not db.scalar(text("SELECT current_schema() LIKE 'retrieval_eval_%'")):
        raise RuntimeError("Temporary deployed replay schema is required.")

def question_input(question):
    helper = getattr(research_embeddings, "question_input", None)
    if helper:
        return helper(question)
    if 'task: question answering | query:' not in inspect.getsource(research_endpoint.ask):
        raise ValueError("Unknown deployed query formatting.")
    return f"task: question answering | query: {question}"

def run(data):
    package = types.ModuleType("app.evaluation")
    package.__path__ = []
    sys.modules[package.__name__] = package
    for name, source in data["modules"].items():
        module = types.ModuleType(f"app.evaluation.{name}")
        module.__file__ = str(Path.cwd() / "app" / "evaluation" / f"{name}.py")
        sys.modules[module.__name__] = module
        if name == "retrieval" and not hasattr(research_embeddings, "passage_input"):
            # Archived vectors require validation, but the deploy's inline formatters
            # are only used by fresh embedding calls. This worker never indexes text.
            source = source.replace(
                "import Embedder, passage_input, question_input, validate_vector",
                "import Embedder, validate_vector",
            )
        exec(compile(source, module.__file__, "exec"), module.__dict__)
    from app.evaluation.dataset import Benchmark
    from app.evaluation.retrieval import VectorSnapshot, execute, isolated_database, stable_id

    config = settings()
    benchmark = Benchmark.model_validate(data["dataset"])
    snapshot = VectorSnapshot.model_validate(data["snapshot"])
    if benchmark.sha256 != data["dataset_hash"]:
        raise ValueError("Unexpected dataset.")
    documents = {doc.id: doc.title for doc in benchmark.documents}
    records = {}
    with isolated_database(config) as db:
        captured = execute(db, benchmark, snapshot, config)
        for case in benchmark.questions:
            rows = []
            for item in captured.questions[case.id].ranking:
                entry = benchmark.catalog[item.passage]
                rows.append({
                    **asdict(item), "title": documents[entry.document],
                    "chunk_id": str(stable_id(benchmark, "passage", item.passage)),
                    "document_id": str(stable_id(benchmark, "document", entry.document)),
                })
            records[case.id] = rows
        factor = getattr(research, "CANDIDATE_MULTIPLIER", None)
        if factor is None:
            factor = int(re.search(r"limit = config.research_top_k \* (\d+)", inspect.getsource(research.retrieve))[1])
        threshold = getattr(research, "OVERLAP_THRESHOLD", None)
        if threshold is None:
            threshold = float(re.search(r">= ([.\d]+)", inspect.getsource(research.overlapping))[1])
        settings_observed = {
            "embedding_model": config.research_embedding_model, "dimensions": config.research_embedding_dimensions,
            "max_cosine_distance": config.research_max_cosine_distance, "top_k": config.research_top_k,
            "candidate_limit": config.research_top_k * factor, "overlap_threshold": threshold,
            "chunk_chars": config.research_chunk_chars, "chunk_overlap": config.research_chunk_overlap,
        }
        from app.evaluation.retrieval import Scope
        scopes = {key: Scope(
            stable_id(benchmark, "user", key), stable_id(benchmark, "project", key),
            stable_id(benchmark, "shadow-project", key), stable_id(benchmark, "shadow-passage", key),
        ) for key in benchmark.scopes}
        live = {"status": "NOT VERIFIED", "reason": "offline_deployed_replay", "samples": []}
        if data["live"] and all(captured.authorization.values()) and config.gemini_api_key:
            async def sample():
                provider = GeminiProvider(config.gemini_api_key.get_secret_value())
                try:
                    exec(data["live_function"], globals())
                    globals()["LIVE_CASES"] = tuple(data["live_cases"])
                    return await embedding_probe(db, config, benchmark, scopes, GeminiEmbedder(provider.aio.models, config))
                finally:
                    await provider.aclose()
            measurements = asyncio.run(sample())
            live = {"status": "MEASURED LOCALLY" if any(x["outcome"] == "succeeded" for x in measurements) else "NOT VERIFIED",
                    "samples": measurements}
    return {
        "settings": settings_observed, "dataset_sha256": benchmark.sha256,
        "readiness_hashes": {name: sha256(Path(module.__file__).read_bytes()).hexdigest()
                              for name, module in (("retrieval", research), ("embedding", research_embeddings),
                                                   ("grounding", research_grounding), ("endpoint", research_endpoint))},
        "rankings": records, "authorization": captured.authorization, "database": captured.database,
        "live": live,
    }

try:
    print(json.dumps(run(json.load(sys.stdin)), allow_nan=False))
except Exception as exc:
    import traceback
    print(json.dumps({"diagnostic_error": type(exc).__name__,
                      "locations": [(frame.name, frame.lineno) for frame in traceback.extract_tb(exc.__traceback__)[-3:]]}))
    sys.exit(1)
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--live-embedding-probe", action="store_true")
    args = parser.parse_args(argv)
    modules = Path(__file__).parent
    snapshot = json.loads(args.snapshot.read_bytes())
    payload = {
        "dataset": json.loads(args.dataset.read_bytes()), "dataset_hash": snapshot["dataset_sha256"],
        "snapshot": snapshot, "live": args.live_embedding_probe,
        "modules": {name: (modules/f"{name}.py").read_text(encoding="utf-8") for name in ("dataset", "retrieval")},
        "live_function": inspect.getsource(embedding_probe), "live_cases": list(LIVE_CASES),
    }
    result = subprocess.run(["docker", "exec", "-i", "-e", "PYTHONDONTWRITEBYTECODE=1", args.container,
                             "python", "-c", WORKER], input=json.dumps(payload).encode(), capture_output=True, timeout=115)
    try:
        data = json.loads(result.stdout.splitlines()[-1])
    except (IndexError, ValueError):
        print("FAIL deployed replay produced no structured audit.", file=sys.stderr)
        return 1
    if result.returncode or "diagnostic_error" in data:
        print(f"FAIL deployed replay ({data.get('diagnostic_error', 'process_error')}). "
              f"Locations {data.get('locations', [])}.", file=sys.stderr)
        return 1
    write_json(args.output, data)
    print(f"PASS deployed replay captured {len(data['rankings'])} cases. "
          f"Live embedding attempts {len(data['live']['samples'])}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
