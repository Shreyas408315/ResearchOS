# Phase 4 Stage 2 · Dense embedding comparison

This evaluation compares Stage 1 Gemini Embedding 2 with a CPU-friendly BGE-M3 build. The Stage 1 dataset, saved Gemini vectors, and baseline remain the reference. It uses 36 questions, 12 documents, 36 passages, and four scopes at canonical dataset SHA-256 `055f8a0c01b31e4e7ff5c7fa2fc0b567559d90a9242a481f897f43ac98e44d62`.

## Model and runtime pins

| Component | Pin |
| --- | --- |
| Gemini | `gemini-embedding-2` at 768 dimensions, with the recorded Stage 1 vectors. Its provider checkpoint revision is unavailable. |
| BGE-M3 | `gpustack/bge-m3-GGUF` revision `2d48f1737679ad900d5c26c5aad5410e9c70fdca`, `bge-m3-Q5_K_M.gguf`, 467,662,912 bytes |
| BGE-M3 SHA-256 | `f93897db57c4385f1cde3f59234bececa234c0f9bafc646dfdaeebe7f65ea84d` |
| Local inference | Ollama `0.20.4`, the original ResearchOS `httpx2` dependency for loopback requests, and optional `psutil==7.2.2` for memory sampling |

GPUStack publishes this quantized BGE-M3 conversion and documents Ollama inference. The artifact revision and bytes are verified. The BAAI repository revision is recorded as an upstream reference. The converter does not attest its exact original checkpoint revision. The model card and upstream pooling configuration describe 1024 dimensions, CLS pooling, and instruction-free retrieval inputs. [Pinned GPUStack artifact](https://huggingface.co/gpustack/bge-m3-GGUF/tree/2d48f1737679ad900d5c26c5aad5410e9c70fdca) · [BAAI model card](https://huggingface.co/BAAI/bge-m3) · [BAAI pooling configuration](https://huggingface.co/BAAI/bge-m3/blob/5617a9f61b028005a4858fdac845db406aefb181/1_Pooling/config.json)

Gemini uses the original production document and question wrappers. BGE-M3 uses the same title and passage body separated by a newline and the original question with no added instruction. Ollama returns normalized dense values and the adapter verifies dimensions and normalizes them again. The comparison uses a 512-token context and `truncate: false`, so anything longer produces an error. BGE-M3 itself supports sequences up to 8192 tokens. The 512-token runtime setting bounds this experiment to short benchmark inputs. Sparse and ColBERT outputs are outside this comparison. [Ollama embeddings documentation](https://docs.ollama.com/capabilities/embeddings) · [Ollama API truncation contract](https://docs.ollama.com/api/embed)

Both models use the production retrieval query and the same chunker, scope constraints, distance limit, and candidate and result limits. Existing Alembic revisions are applied to a unique, uncommitted schema for each run. The evaluator constrains its own vector column to 768 or 1024 dimensions, seeds synthetic records, checks authorization canaries, then rolls back the transaction. Production connections and settings are used to reach PostgreSQL. Production tables remain outside the evaluation search path.

## Run a fresh local comparison

From `backend`, use the existing ResearchOS Python environment and have the verified Stage 1 `report.json` and `embeddings.json` available. Install Ollama `0.20.4` for the benchmark host. The comparison creates its own loopback-only runtime and separate model cache, verifies the loaded runtime version and GGUF metadata, and stops its process when finished. Under `--device auto`, Ollama selects placement and the report records whether VRAM was used. `--device gpu` fails if the runner reports no VRAM allocation. `--device cpu` verifies zero VRAM allocation. [Ollama release](https://github.com/ollama/ollama/releases/tag/v0.20.4)

```powershell
$root = '../.local/retrieval-evaluation'
$weights = "$root/bge-m3-weights/bge-m3-Q5_K_M.gguf"
New-Item -ItemType Directory -Force (Split-Path $weights) | Out-Null
curl.exe --fail --location --output $weights 'https://huggingface.co/gpustack/bge-m3-GGUF/resolve/2d48f1737679ad900d5c26c5aad5410e9c70fdca/bge-m3-Q5_K_M.gguf'
python -m pip install --target "$root/stage2-runtime" -r evaluation/requirements-bge.txt
$env:PYTHONPATH = (Resolve-Path "$root/stage2-runtime").Path
python -m app.evaluation.compare_embeddings `
  --gemini-baseline "$root/baseline-v1/report.json" `
  --gemini-snapshot "$root/baseline-v1/embeddings.json" `
  --model-file $weights --device cpu --threads 4 --batch-size 8 `
  --output "$root/stage2-comparison"
```

The `psutil` step is optional. The download and `--model-file` mode are explicit. Offline tests do not import weights, start Ollama, or call a model provider. A run fails if the corpus digest or saved Gemini vector checksum differs or if Gemini replay fails to reproduce the saved rankings. BGE-M3 import also checks the file checksum, quantization, CLS pooling, and output width.

## Replay without either model

```powershell
python -m app.evaluation.compare_embeddings `
  --gemini-baseline "$root/baseline-v1/report.json" `
  --gemini-snapshot "$root/baseline-v1/embeddings.json" `
  --bge-snapshot "$root/stage2-comparison/bge-embeddings.json" `
  --output "$root/stage2-comparison-replay"
```

JSON and Markdown contain side-by-side metrics, scope verdicts, latency, failure flags, and ranked passage IDs. The raw Stage 1 files stay in place. Replay measures SQL retrieval and re-scores the saved embeddings. The local live capture is the source for BGE inference and memory statistics.

## Interpret timing and operational costs

- BGE-M3 measures each document batch and each single-query embedding call at the client. The first cold batch and model load are reported separately from warm document batches. Document throughput counts embedded passages per second across the observed batches.
- Query pipeline time sums each query's measured embedding and repository times. The figure excludes API routing, authentication, PDF extraction, and indexing.
- The optional sampler takes the peak of combined Ollama server and runner working sets every 50 ms. Shared pages can be counted in multiple processes, and a sample can miss peaks between intervals.
- Stage 1 captured one aggregate Gemini embedding duration. Its separate document, query, and end-to-end timings and provider memory remain unverified. The comparison does not make new Gemini calls to fill those gaps.
- Gemini depends on provider network availability and quotas. Actual billing remains unverified without authoritative configured rates. Local inference requires disk, RAM, CPU or GPU capacity, runtime deployment, and maintenance.

This is one small synthetic retrieval benchmark of a quantized build, with performance tied to the selected host. It does not measure full-precision BGE-M3, live generation, abstention, citation support, or production concurrency.

## Verify offline

```powershell
python -m pytest -q tests/test_embedding_comparison.py tests/test_retrieval_evaluation.py
python -m pytest -q --postgres --tb=no --show-capture=no tests/test_embedding_comparison.py tests/test_retrieval_evaluation.py
```
