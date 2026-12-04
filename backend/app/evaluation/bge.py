import hashlib
import math
import os
import shutil
import signal
import socket
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Thread
from time import perf_counter, sleep
from typing import Literal

import httpx2

BGE_MODEL = "BAAI/bge-m3"
BGE_UPSTREAM_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
BGE_REPOSITORY = "gpustack/bge-m3-GGUF"
BGE_REVISION = "2d48f1737679ad900d5c26c5aad5410e9c70fdca"
BGE_FILENAME = "bge-m3-Q5_K_M.gguf"
BGE_ASSET_SHA256 = "f93897db57c4385f1cde3f59234bececa234c0f9bafc646dfdaeebe7f65ea84d"
BGE_ASSET_BYTES = 467_662_912
BGE_DIMENSIONS = 1024
BGE_TAG = "researchos-bge-m3:q5-k-m"
BGE_CONTEXT_TOKENS = 512
OLLAMA_VERSION = "0.20.4"
Device = Literal["cpu", "auto", "gpu"]


class BgeFailure(Exception):
    """Sanitized local model failure."""


@dataclass(frozen=True)
class EmbeddingMeasurement:
    items: int
    wall_ms: float
    runtime_ms: float | None
    load_ms: float | None
    tokens: int | None
    max_input_norm_error: float


@dataclass(frozen=True)
class EmbeddingBatch:
    vectors: list[list[float]]
    measurement: EmbeddingMeasurement


def duration_ms(payload: dict, name: str) -> float | None:
    value = payload.get(name)
    return value / 1_000_000 if type(value) is int and value >= 0 else None


def checked_response(client: httpx2.Client, path: str, payload: dict) -> dict:
    try:
        response = client.post(path, json=payload)
        body = response.json()
    except (httpx2.HTTPError, ValueError):
        raise BgeFailure("runtime_response") from None
    if not isinstance(body, dict):
        raise BgeFailure("runtime_response")
    if response.is_error:
        error = str(body.get("error", "")).casefold()
        if "out of memory" in error or "allocate" in error:
            raise BgeFailure("memory")
        if "context" in error and ("length" in error or "window" in error):
            raise BgeFailure("context_limit")
        raise BgeFailure("inference_failed")
    return body


class BgeEmbedder:
    def __init__(self, client: httpx2.Client, *, batch_size: int = 8, threads: int = 4, device: Device = "cpu"):
        if not 1 <= batch_size <= 16 or threads < 1 or device not in ("cpu", "auto", "gpu"):
            raise BgeFailure("invalid_runtime_options")
        self.client = client
        self.batch_size = batch_size
        self.threads = threads
        self.device = device

    def embed(self, contents: list[str]) -> EmbeddingBatch:
        if not 1 <= len(contents) <= self.batch_size or not all(item.strip() for item in contents):
            raise BgeFailure("invalid_batch")
        options = {"num_ctx": BGE_CONTEXT_TOKENS, "num_thread": self.threads}
        if self.device != "auto":
            options["num_gpu"] = 0 if self.device == "cpu" else 999
        start = perf_counter()
        payload = checked_response(self.client, "/api/embed", {
            "model": BGE_TAG, "input": contents, "options": options, "truncate": False, "keep_alive": "5m",
        })
        vectors, norm_error = validate_dense(payload.get("embeddings"), len(contents))
        tokens = payload.get("prompt_eval_count")
        return EmbeddingBatch(vectors, EmbeddingMeasurement(
            items=len(contents),
            wall_ms=(perf_counter() - start) * 1000,
            runtime_ms=duration_ms(payload, "total_duration"),
            load_ms=duration_ms(payload, "load_duration"),
            tokens=tokens if type(tokens) is int and tokens >= 0 else None,
            max_input_norm_error=norm_error,
        ))


def validate_dense(data, count: int) -> tuple[list[list[float]], float]:
    if not isinstance(data, list) or len(data) != count:
        raise BgeFailure("invalid_vectors")
    vectors, errors = [], []
    for row in data:
        if not isinstance(row, list) or len(row) != BGE_DIMENSIONS:
            raise BgeFailure("invalid_vectors")
        try:
            if not all(type(value) in (float, int) and math.isfinite(value) for value in row):
                raise ValueError
            norm = math.hypot(*row)
        except (ValueError, OverflowError):
            raise BgeFailure("invalid_vectors") from None
        if not math.isfinite(norm) or norm <= 1e-10:
            raise BgeFailure("invalid_vectors")
        vectors.append([value / norm for value in row])
        errors.append(abs(norm - 1))
    return vectors, max(errors)


def verify_gguf_metadata(payload: dict) -> dict:
    info = payload.get("model_info", {})
    details = payload.get("details", {})
    if not isinstance(info, dict) or not isinstance(details, dict):
        raise BgeFailure("model_metadata")
    arch = info.get("general.architecture")
    if (
        not isinstance(arch, str) or arch not in {"bert", "xlm-roberta"}
        or info.get(f"{arch}.embedding_length") != BGE_DIMENSIONS
        or info.get(f"{arch}.pooling_type") != 2
        or details.get("quantization_level") != "Q5_K_M"
    ):
        raise BgeFailure("model_metadata")
    return {"architecture": arch, "pooling": "cls", "quantization": "Q5_K_M"}


def verify_asset(path: Path) -> None:
    if not path.is_file() or path.stat().st_size != BGE_ASSET_BYTES:
        raise BgeFailure("missing_or_wrong_model_file")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != BGE_ASSET_SHA256:
            raise BgeFailure("model_checksum")


class MemorySampler:
    """Sample the combined RSS of the isolated server and its runner processes."""

    def __init__(self, pid: int):
        self.done = Event()
        self.peak_bytes = None
        self.thread = Thread(target=self.collect, args=(pid,), daemon=True)

    def collect(self, pid: int):
        try:
            import psutil
        except ImportError:
            return
        try:
            parent = psutil.Process(pid)
            while not self.done.is_set():
                usage = 0
                for process in [parent, *parent.children(recursive=True)]:
                    try:
                        usage += process.memory_info().rss
                    except psutil.Error:
                        continue
                self.peak_bytes = max(usage, self.peak_bytes or 0)
                self.done.wait(.05)
        except psutil.Error:
            return


@dataclass
class LocalRuntime:
    client: httpx2.Client
    memory: MemorySampler
    startup_ms: float
    import_ms: float
    metadata: dict

    def placement(self, requested: Device) -> dict:
        try:
            response = self.client.get("/api/ps")
            response.raise_for_status()
            active = next(row for row in response.json()["models"] if row["name"] == BGE_TAG)
            gpu_bytes = active["size_vram"]
            model_bytes = active["size"]
        except (httpx2.HTTPError, KeyError, TypeError, ValueError, StopIteration):
            raise BgeFailure("runtime_placement") from None
        if (
            type(gpu_bytes) is not int or type(model_bytes) is not int or not 0 <= gpu_bytes <= model_bytes
            or (requested == "gpu" and gpu_bytes == 0) or (requested == "cpu" and gpu_bytes != 0)
        ):
            raise BgeFailure("runtime_placement")
        return {
            "requested_device": requested,
            "observed_device": "gpu_or_mixed" if gpu_bytes else "cpu",
            "ollama_model_bytes": model_bytes,
            "ollama_model_vram_bytes": gpu_bytes,
        }


def wait_for_runtime(client: httpx2.Client, process: subprocess.Popen):
    deadline = perf_counter() + 20
    while perf_counter() < deadline and process.poll() is None:
        try:
            response = client.get("/api/version", timeout=1)
            if response.is_success:
                if response.json().get("version") != OLLAMA_VERSION:
                    raise BgeFailure("runtime_version")
                return
        except (httpx2.HTTPError, ValueError):
            pass
        sleep(.15)
    raise BgeFailure("runtime_start")


def stop_runtime(process: subprocess.Popen):
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=8)
    else:
        os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=8)


@contextmanager
def local_runtime(asset: Path, work: Path, *, executable: str = "ollama") -> Iterator[LocalRuntime]:
    verify_asset(asset)
    runtime = shutil.which(executable)
    if runtime is None:
        raise BgeFailure("runtime_missing")
    work.mkdir(parents=True, exist_ok=True)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        address = f"127.0.0.1:{listener.getsockname()[1]}"
    environment = {
        key: value for key, value in os.environ.items()
        if not key.upper().startswith("OLLAMA_") and key.upper() not in {"GEMINI_API_KEY", "JWT_SECRET", "POSTGRES_PASSWORD"}
    }
    environment.update({
        "OLLAMA_HOST": address, "OLLAMA_MODELS": str((work / "models").resolve()),
        "OLLAMA_NO_CLOUD": "1", "OLLAMA_NUM_PARALLEL": "1", "OLLAMA_MAX_LOADED_MODELS": "1",
    })
    args = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    modelfile = work / "Modelfile"
    modelfile.write_text(f"FROM {asset.resolve().as_posix()}\n", encoding="utf-8")
    with (work / "runtime.log").open("wb") as logs:
        start = perf_counter()
        process = subprocess.Popen([runtime, "serve"], env=environment, stdout=logs, stderr=logs, **args)
        memory = MemorySampler(process.pid)
        memory.thread.start()
        try:
            with httpx2.Client(base_url=f"http://{address}", trust_env=False, timeout=35) as client:
                wait_for_runtime(client, process)
                startup_ms = (perf_counter() - start) * 1000
                imported = perf_counter()
                created = subprocess.run(
                    [runtime, "create", BGE_TAG, "-f", str(modelfile.resolve())],
                    env=environment, capture_output=True, timeout=130,
                )
                if created.returncode:
                    raise BgeFailure("model_import")
                import_ms = (perf_counter() - imported) * 1000
                model = verify_gguf_metadata(checked_response(client, "/api/show", {"model": BGE_TAG}))
                yield LocalRuntime(client, memory, startup_ms, import_ms, model)
        finally:
            memory.done.set()
            memory.thread.join(timeout=2)
            stop_runtime(process)
