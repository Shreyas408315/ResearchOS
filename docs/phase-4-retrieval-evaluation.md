# Phase 4 Stage 1 · Retrieval evaluation

The standalone evaluator measures the Phase 3 PostgreSQL retrieval function with a synthetic corpus. It uses the production page chunker, Gemini embedding input formats, owner and project checks, pgvector cosine search, distance limit, and overlap filtering. The corpus begins at the extracted-text boundary, so the baseline covers retrieval and does not measure PDF parsing, answer generation, or model abstention.

## Run the evaluator

Start from the `backend` directory. Use the normal ResearchOS Python environment and a PostgreSQL instance that already has `vector` installed in `public`. The database role must be able to create a schema. The evaluator creates a unique private schema inside one transaction, applies the existing Alembic revisions in that schema, and rolls the transaction back on exit. It seeds synthetic users, projects, and evidence only in that transaction.

```powershell
python -m app.evaluation validate
python -m app.evaluation run --live-embeddings --output ../.local/retrieval-evaluation/baseline-v1
```

`--live-embeddings` is explicit opt-in. It uses the local Gemini key, sends only the synthetic dataset, and makes embedding calls through the existing SDK adapter. It issues no generation requests. A missing key or failed capture produces no scores.

Replay the recorded vectors and compare against the live run without making a provider call.

```powershell
python -m app.evaluation run `
  --snapshot ../.local/retrieval-evaluation/baseline-v1/embeddings.json `
  --baseline ../.local/retrieval-evaluation/baseline-v1/report.json `
  --output ../.local/retrieval-evaluation/replay-v1
```

The JSON and Markdown reports record the dataset hash, effective settings, PostgreSQL and pgvector versions, ranking metrics, query-level provenance, isolation verdicts, and failure counts. The saved vectors fix the embedding inputs and outputs for comparable runs. Use the same dataset and metric version for comparison. Query timings vary across runs and environments. Store run artifacts in `.local/`, which Git ignores.

## Dataset and annotations

`backend/evaluation/datasets/retrieval-v1.json` contains 36 synthetic pages in 12 documents across four independent scopes. There are 36 questions, with four cases in each category.

| Category | Judgment focus |
| --- | --- |
| Direct | Explicit facts at an identified location |
| Multi-page | Evidence from separate pages of one document |
| Multi-document | Evidence from different documents |
| Paraphrased | Matching evidence when the question uses different wording |
| Technical terminology | Exact measurements or domain terms |
| No evidence | A related subject with no supporting fact in the scope |
| Partial | Support for only part of the request |
| Ambiguous | Plausible evidence for multiple interpretations |
| Misleading | A confusable entity, period, measurement, or source |

Each case records a stable question ID, an isolated scope, expected answerability, and an explicit grade for every passage in that scope. Grade 2 marks direct support. Grade 1 marks useful contextual evidence or a plausible interpretation. Grade 0 marks irrelevant passages. A manual `confusable` flag identifies deliberately similar distractions. The document ID and page number come from the passage catalog. Optional fact labels map to supporting passage IDs and exact excerpts.

For dataset changes, hand-review each label against the synthetic text and update the version. Validation rejects duplicate identifiers, missing or out-of-scope judgments, incompatible category labels, and fact excerpts absent from their labeled passages. Each labeled page must map to exactly one production chunk. This keeps the passage IDs comparable across runs.

## Metrics and interpretation

- **Recall@K** divides relevant items found by all positively judged passages for the question.
- **Precision@K** divides relevant items found by K. Unfilled ranks and repeated passages do not add credit.
- **MRR** averages the reciprocal rank of the first positive result over the actual returned shortlist.
- **nDCG@K** uses exponential gain `2^grade − 1` and logarithmic position discounts.
- **Hit Rate@K** measures whether each query has a positive hit within K.

The cutoffs are 1, 3, 5, and 10. Ranking scores are macro-averaged over queries with at least one positively judged passage. If the configured shortlist ends before K, higher cutoffs still score the shortlist the application returned. Questions without positive judgments are reported through empty-result and unsupported-passage surface rates. A passage can be related to an unanswerable question. Only a generation evaluation can establish whether the model abstains.

Failure flags can overlap. The report distinguishes missing gold passages, first relevant hits below rank one or recovered evidence below rank three, manually labeled confusable passages, wrong pages in otherwise relevant documents, incomplete multi-document evidence, unexpected scope results, and surfaced passages for no-evidence questions. Query latency covers the production repository call, including pgvector search and overlap filtering. Live embedding capture time is recorded separately.

The evaluator seeds a known, equal-vector canary in a sibling project. A positive control must retrieve it in that sibling project, while the evaluated project must exclude it. A separate owner must be denied access to the project and its retrieval results. Unexpected results export an anonymous sentinel and fail the CLI.

## Citation accuracy

Retrieval-only runs leave citation accuracy unmeasured. To assess citations obtained separately from a generation run over this corpus, supply `--citation-review review.json`. Record each generated citation using benchmark document, page, and passage IDs. A reviewer can mark an associated claim `unsupported`, leave it `unreviewed`, or select `matches_fact` and identify the exact manually labeled fact. Match all claims independently before assigning review labels.

```json
{
  "dataset_sha256": "<copy from the retrieval report>",
  "questions": {
    "alder-direct": [
      {
        "document": "alder-flow",
        "passage": "alder-flow-1",
        "page": 1,
        "claim_review": "matches_fact",
        "fact": "stations"
      }
    ]
  }
}
```

The evaluator reports document validity, page validity, exact passage provenance, and membership in the retrieval ranking. Claim support uses only reviewed observations and the labeled fact-to-passage mapping. The fully supported rate also requires that the cited passage was retrieved. Exports contain identifiers, numerical results, and verdicts. They omit question text, source text, model output, and credentials.

## Tests

```powershell
python -m pytest -q tests/test_retrieval_evaluation.py
python -m pytest -q --postgres --tb=no --show-capture=no tests/test_retrieval_evaluation.py
```

Offline fixtures mock embeddings and exercise ranking, report export and replay, graded judgment validation, authorization, and citation review. The PostgreSQL suite also verifies schema rollback on failure. Both avoid live Gemini calls.
