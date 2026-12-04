# Phase 4 Stage 4 · Cross-encoder reranking

This evaluation measures BGE reranking of Gemini vector candidates on the original Stage 1 benchmark. It uses 36 questions, 12 documents, 36 passages, four scopes, and dataset SHA-256 `055f8a0c01b31e4e7ff5c7fa2fc0b567559d90a9242a481f897f43ac98e44d62`. The runner verifies that the saved vectors reproduce the Stage 1 ranks and metrics before inference. Candidate generation uses only the Gemini vectors.

## Benchmark result

Retain Gemini vector-only retrieval. All methods had 100% evidence recall before reranking. Reranking the five-candidate pool reduced nDCG@5 by 0.0193 and MRR by 0.0052. Both deeper pools contained the same nine passages per question. They produced identical rankings and lost one supporting passage from the final five.

| Method | Actual candidates | nDCG@5 | MRR | Final Recall@5 | Warm median / p95 total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemini vector-only | 5 | 0.9769 | 0.9688 | 1.0000 | 44 / 202 ms |
| Rerank top 5 | 5 | 0.9576 | 0.9635 | 1.0000 | 3.73 / 17.15 s |
| Rerank top 10 | 9 | 0.9482 | 0.9609 | 0.9896 | 4.95 / 24.74 s |
| Rerank top 20 | 9 | 0.9482 | 0.9609 | 0.9896 | 6.92 / 27.79 s |

All 828 warm pairs produced valid scores. The 509 repeated scores matched exactly, with zero vector fallbacks and zero passage truncations in the measured run. Process and model startup took 17.77 seconds, the first scoring request took 17.13 seconds, and peak sampled memory was 408 MiB. The cold measurement records process startup with the local model available on disk. Timing variability between identical deep pools was observed on this host.

The first diagnostic run rejected signed logits because the adapter expected scores between zero and one. A two-pair probe verified the pinned binary's response. The results above come from a complete rerun with finite signed scores accepted and the model and candidate settings held fixed.

## Pinned runtime and model

| Component | Pin |
| --- | --- |
| Candidate family | `BAAI/bge-reranker-v2-m3`, BAAI upstream reference `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` |
| Inference asset | `gpustack/bge-reranker-v2-m3-GGUF`, revision `3093af03b1a635e67b084b1d8c03c5f5e020fd05`, `bge-reranker-v2-m3-Q5_K_M.gguf` |
| Model size and SHA-256 | 468,392,352 bytes, `1a212007526c7083627eed92b39dd4472e90ff1374a03fb068733378220813ef` |
| CPU runtime | llama.cpp `b12774`, commit `171527522610996f5f0acf12334e185156ca8f44` |
| Windows CPU archive | `llama-b12774-bin-win-cpu-x64.zip`, SHA-256 `44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836` |

The GGUF conversion is the pinned artifact actually evaluated. The BAAI revision identifies the upstream reference. The model card does not pin the conversion to a specific upstream commit. The isolated runner starts a local CPU-only llama.cpp process and checks its build. [BAAI model card](https://huggingface.co/BAAI/bge-reranker-v2-m3) · [Pinned GPUStack revision](https://huggingface.co/gpustack/bge-reranker-v2-m3-GGUF/tree/3093af03b1a635e67b084b1d8c03c5f5e020fd05) · [llama.cpp CPU release](https://github.com/ggml-org/llama.cpp/releases/tag/b12774)

Each query is the original benchmark question. Each candidate uses the original document title, a newline, and the unchanged passage. llama.cpp uses the GGUF XLM-R tokenizer and native cross-encoder pair formatting. The evaluator checks each input with that tokenizer in a 512-token context and reserves eight tokens for pair framing. When needed, it clips the passage tail, detokenizes and rechecks the prefix, preserves the full question, and records the truncation. A question with no room for a passage fails the request. A probe of the pinned build and artifact returned signed relevance logits from the TEI endpoint. The evaluator requires one indexed finite logit per pair and sorts higher scores first. [Pinned server API](https://github.com/ggml-org/llama.cpp/blob/171527522610996f5f0acf12334e185156ca8f44/tools/server/README.md#post-reranking-rerank-documents-according-to-a-given-query)

## Candidate pools and controls

- Pool 5 uses the production shortlist. Pools 10 and 20 inspect the same scanned candidate window before its final top-five cap. The evaluation-only SQL uses the existing pgvector cosine operator, 0.65 distance cutoff, 20-row scan cap, owner and project joins, and overlap pruning. Its top five must exactly match the production repository call for every question.
- The corpus contains nine labeled passages per scope. A requested pool of 10 or 20 can therefore return fewer candidates. Pool recall measures the evidence available before scoring. All methods return at most five final passages, with an unreranked same-pool control at each depth.
- Every candidate is checked against its benchmark chunk, owner, project, scope, original text, document, and page before inference. The benchmark includes cross-owner and positive sibling-project canaries. The transaction rolls back before local model scoring starts.
- Scores sort descending, with original vector rank and stable chunk ID as tie-breakers. Missing, duplicate, nonfinite, or invalid scores discard the entire reranker response and return the original vector shortlist with an explicit failure status. Empty pools bypass inference. Rank metrics keep the Stage 1 eligibility rules. The four no-evidence cases are reported separately.

## Reproduce the local evaluation

Use the normal backend Python environment and the verified Stage 1 files. From `backend` in PowerShell:

```powershell
$root = '../.local/retrieval-evaluation'
$assets = "$root/stage4-assets"
New-Item -ItemType Directory -Force $assets | Out-Null
curl.exe --fail --location --output "$assets/bge-reranker-v2-m3-Q5_K_M.gguf" 'https://huggingface.co/gpustack/bge-reranker-v2-m3-GGUF/resolve/3093af03b1a635e67b084b1d8c03c5f5e020fd05/bge-reranker-v2-m3-Q5_K_M.gguf'
curl.exe --fail --location --output "$assets/llama-b12774-bin-win-cpu-x64.zip" 'https://github.com/ggml-org/llama.cpp/releases/download/b12774/llama-b12774-bin-win-cpu-x64.zip'
Get-FileHash -Algorithm SHA256 "$assets/llama-b12774-bin-win-cpu-x64.zip"
# Verify the archive checksum above before extraction.
Expand-Archive -LiteralPath "$assets/llama-b12774-bin-win-cpu-x64.zip" -DestinationPath "$assets/llama-b12774"
python -m pip install --target "$root/stage2-runtime" -r evaluation/requirements-bge.txt
$env:PYTHONPATH = (Resolve-Path "$root/stage2-runtime").Path
python -m app.evaluation.compare_reranking run `
  --gemini-baseline "$root/baseline-v1/report.json" `
  --gemini-snapshot "$root/baseline-v1/embeddings.json" `
  --model "$assets/bge-reranker-v2-m3-Q5_K_M.gguf" `
  --server "$assets/llama-b12774/llama-server.exe" --threads 4 `
  --output "$root/stage4-reranking"
```

The optional `psutil` sampler records process-tree memory and CPU time. Inference runs with one slot and zero GPU layers. Normal offline tests load no model and make no external calls.

```powershell
python -m app.evaluation.compare_reranking replay `
  --capture "$root/stage4-reranking/comparison.json" `
  --output "$root/stage4-reranking-replay"
```

Replay recomputes rankings and metrics from the saved candidate IDs and raw scores, with no database or model required. The export keeps candidate metadata and supplied scores. It omits prompts and passages. Timings in replay come from the original capture.

## Interpret performance

The cold model-load measurement covers process startup through the first healthy model response. Runtime warm-up is disabled, and first inference is recorded separately. The warm runs independently submit each pool size and rotate their order by question. Model scoring time measures the local scoring request. Full reranking also includes tokenization, input preparation, validation, and sorting. Query total adds the corresponding measured vector stage. It excludes HTTP application routing and Gemini embedding inference.

The comparison tests independent score agreement for shared pairs. Equal actual pools submitted under different limits provide repeat calls for the full candidate set. Peak memory is sampled every 50 ms. CPU time covers the local server during the warm capture. GPU allocation is zero in the pinned CPU build. Billing and hosting costs, abstention accuracy, full-precision reranking, and production-scale latency remain unverified.
