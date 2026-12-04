import hashlib
import math
import os
import socket
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter, sleep
from uuid import UUID

import httpx2

from app.evaluation.bge import MemorySampler, stop_runtime

MODEL_ID = "BAAI/bge-reranker-v2-m3"
UPSTREAM_REFERENCE = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
ARTIFACT_REPOSITORY = "gpustack/bge-reranker-v2-m3-GGUF"
ARTIFACT_REVISION = "3093af03b1a635e67b084b1d8c03c5f5e020fd05"
ARTIFACT_FILE = "bge-reranker-v2-m3-Q5_K_M.gguf"
ARTIFACT_BYTES = 468_392_352
ARTIFACT_SHA256 = "1a212007526c7083627eed92b39dd4472e90ff1374a03fb068733378220813ef"
RUNTIME_BUILD = "b12774"
RUNTIME_COMMIT = "171527522610996f5f0acf12334e185156ca8f44"
CPU_ARCHIVE_SHA256 = "44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836"
PAIR_TOKENS = 512
SPECIAL_TOKEN_RESERVE = 8


class RerankFailure(Exception):
    """An evaluation failure with a safe, fixed diagnostic code."""


@dataclass(frozen=True)
class Candidate:
    key: str
    chunk_id: UUID
    document: str
    page: int
    scope: str
    owner_id: UUID
    project_id: UUID
    vector_rank: int
    distance: float
    content: str


@dataclass(frozen=True)
class Reranked:
    ranking: tuple[Candidate, ...]
    scores: tuple[float, ...]
    status: str
    failure: str | None
    truncated: int
    model_ms: float | None
    rerank_ms: float | None


def valid_score(value) -> bool:
    if type(value) not in (float, int):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def rank_scores(candidates: tuple[Candidate, ...], scores: tuple[float, ...], limit: int):
    if len(scores) != len(candidates) or not all(map(valid_score, scores)):
        raise RerankFailure("invalid_scores")
    ordered = sorted(
        zip(candidates, scores, strict=True),
        key=lambda pair: (-pair[1], pair[0].vector_rank, pair[0].chunk_id),
    )
    return tuple(candidate for candidate, _ in ordered[:limit])


def rerank(question: str, candidates: tuple[Candidate, ...], limit: int, score) -> Reranked:
    if not candidates:
        return Reranked((), (), "no_candidates", None, 0, None, None)
    start = perf_counter()
    try:
        values, truncated, model_ms = score(question, [hit.content for hit in candidates])
        ranking = rank_scores(candidates, values, limit)
    except (RerankFailure, MemoryError) as exc:
        code = exc.args[0] if isinstance(exc, RerankFailure) and exc.args else "memory"
        return Reranked(candidates[:limit], (), "vector_fallback", code, 0, None, (perf_counter() - start) * 1000)
    return Reranked(ranking, values, "scored", None, truncated, model_ms, (perf_counter() - start) * 1000)


def parse_scores(payload, count: int) -> tuple[float, ...]:
    if not isinstance(payload, list) or len(payload) != count:
        raise RerankFailure("invalid_scores")
    values = {}
    for row in payload:
        if not isinstance(row, dict):
            raise RerankFailure("invalid_scores")
        index, score = row.get("index"), row.get("score")
        if type(index) is not int or not 0 <= index < count or index in values or not valid_score(score):
            raise RerankFailure("invalid_scores")
        values[index] = float(score)
    return tuple(values[index] for index in range(count))


class Reranker:
    def __init__(self, client: httpx2.Client, *, pair_tokens: int = PAIR_TOKENS):
        self.client = client
        self.pair_tokens = pair_tokens
        self.tokens: dict[str, list[int]] = {}

    def request(self, path: str, payload: dict):
        try:
            response = self.client.post(path, json=payload)
            response.raise_for_status()
            return response.json()
        except (httpx2.HTTPError, ValueError):
            raise RerankFailure("runtime_response") from None

    def tokenize(self, content: str) -> list[int]:
        if content not in self.tokens:
            result = self.request("/tokenize", {"content": content, "add_special": False, "parse_special": False})
            tokens = result.get("tokens") if isinstance(result, dict) else None
            if not isinstance(tokens, list) or not all(type(token) is int for token in tokens):
                raise RerankFailure("invalid_tokens")
            self.tokens[content] = tokens
        return self.tokens[content]

    def prepare_passage(self, passage: str, capacity: int) -> tuple[str, bool]:
        tokens = self.tokenize(passage)
        if len(tokens) <= capacity:
            return passage, False
        for count in range(capacity, 0, -1):
            response = self.request("/detokenize", {"tokens": tokens[:count]})
            value = response.get("content") if isinstance(response, dict) else None
            if not isinstance(value, str):
                raise RerankFailure("invalid_tokens")
            if value and len(self.tokenize(value)) <= capacity:
                return value, True
        raise RerankFailure("passage_budget")

    def score(self, question: str, passages: list[str]) -> tuple[tuple[float, ...], int, float]:
        capacity = self.pair_tokens - SPECIAL_TOKEN_RESERVE - len(self.tokenize(question))
        if capacity < 1:
            raise RerankFailure("query_too_long")
        prepared = [self.prepare_passage(passage, capacity) for passage in passages]
        started = perf_counter()
        result = self.request("/rerank", {
            "query": question, "texts": [passage for passage, _ in prepared],
            "top_n": len(prepared), "return_text": False,
        })
        model_ms = (perf_counter() - started) * 1000
        return parse_scores(result, len(prepared)), sum(changed for _, changed in prepared), model_ms


def file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_model(model: Path):
    if not model.is_file() or model.stat().st_size != ARTIFACT_BYTES:
        raise RerankFailure("model_file")
    if file_digest(model) != ARTIFACT_SHA256:
        raise RerankFailure("model_checksum")


def verify_runtime(executable: Path):
    if not executable.is_file():
        raise RerankFailure("runtime_missing")
    try:
        result = subprocess.run([str(executable.resolve()), "--version"], capture_output=True, timeout=12)
    except (OSError, subprocess.TimeoutExpired):
        raise RerankFailure("runtime_version") from None
    if result.returncode or RUNTIME_COMMIT[:7].encode() not in result.stdout + result.stderr:
        raise RerankFailure("runtime_version")


@dataclass
class Runtime:
    scorer: Reranker
    cold_load_ms: float
    memory: MemorySampler
    process: subprocess.Popen

    def cpu_seconds(self) -> float | None:
        try:
            import psutil
        except ImportError:
            return None
        try:
            parent = psutil.Process(self.process.pid)
            return sum(item.user + item.system for item in (
                target.cpu_times() for target in [parent, *parent.children(recursive=True)]
            ))
        except psutil.Error:
            return None


@contextmanager
def local_server(model: Path, executable: Path, log: Path, threads: int) -> Iterator[Runtime]:
    verify_model(model)
    verify_runtime(executable)
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    environment = {
        key: value for key, value in os.environ.items()
        if not key.upper().startswith(("LLAMA_", "GGML_"))
        and key.upper() not in {"GEMINI_API_KEY", "JWT_SECRET", "POSTGRES_PASSWORD", "HF_TOKEN"}
    }
    command = [
        str(executable.resolve()), "--model", str(model.resolve()), "--reranking", "--host", "127.0.0.1",
        "--port", str(port), "--threads", str(threads), "--threads-batch", str(threads), "--parallel", "1",
        "--ctx-size", str(PAIR_TOKENS), "--batch-size", str(PAIR_TOKENS), "--ubatch-size", str(PAIR_TOKENS),
        "--n-gpu-layers", "0", "--no-webui", "--no-warmup", "--cache-ram", "0",
    ]
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    with log.open("wb") as stream:
        start = perf_counter()
        try:
            child = subprocess.Popen(command, env=environment, stdout=stream, stderr=stream, **options)
        except OSError:
            raise RerankFailure("model_start") from None
        memory = MemorySampler(child.pid)
        memory.thread.start()
        try:
            with httpx2.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=60) as http:
                deadline = start + 45
                while child.poll() is None and perf_counter() < deadline:
                    try:
                        ready = http.get("/health", timeout=1)
                        if ready.is_success and ready.json().get("status") == "ok":
                            break
                    except (httpx2.HTTPError, ValueError):
                        pass
                    sleep(.2)
                else:
                    raise RerankFailure("model_load")
                yield Runtime(Reranker(http), (perf_counter() - start) * 1000, memory, child)
        finally:
            memory.done.set()
            memory.thread.join(timeout=2)
            stop_runtime(child)
