# Phase 4 Stage 3 · Hybrid lexical and vector retrieval

Stage 3 measures PostgreSQL full-text search and reciprocal rank fusion against the Stage 1 Gemini vector baseline. The benchmark uses the original 36 questions, 12 documents, 36 passages, and four scopes at canonical dataset SHA-256 `055f8a0c01b31e4e7ff5c7fa2fc0b567559d90a9242a481f897f43ac98e44d62`. The Stage 1 snapshot supplies every vector. The evaluator reproduces the Stage 1 ranking and metric scores before accepting a comparison.

## Lexical search

The benchmark creates two tsvector columns over the existing title and passage body. GIN indexes cover the English and simple columns. Queries join the index to the original chunk, document, and project rows and require the matching owner, project, ready index, embedding model, and dimensions. The lexical relation and its indexes live in the same rollback-only schema as the synthetic benchmark rows.

| Configuration | Plain questions | Explicit search syntax |
| --- | --- | --- |
| English websearch | `websearch_to_tsquery` with English stemming and stop words | Native quotes, `OR`, and exclusions |
| English any-term | Native English lexemes joined with `OR` | Native websearch parsing |
| Simple any-term | Native simple lexemes joined with `OR`, preserving unstemmed token forms | Native websearch parsing |

Any-term mode changes only how PostgreSQL combines parsed terms from the original question. The evaluator adds no synonyms, entities, or rewritten questions. Quotes preserve PostgreSQL phrase semantics, including token order and stop-word positions where applicable. Term handling remains language-dictionary dependent. PostgreSQL ranks lexical matches with `ts_rank_cd` and breaks ties by stable chunk UUID. This is cover-density ranking. Classical BM25 is outside this comparison. [PostgreSQL 16 text-search controls](https://www.postgresql.org/docs/16/textsearch-controls.html)

## Fusion and scoring

RRF scores each stable passage ID with the sum of `1 / (k + rank)` across the sources that returned it. Ranks start at one. A source contributes at most once per passage. Missing candidates contribute zero. The first source occurrence keeps its original rank, and ties use ascending stable UUID. The report preserves source ranks, vector distances, lexical scores, fused scores, document IDs, and page numbers. [Cormack, Clarke, and Büttcher, Reciprocal Rank Fusion](https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf)

The default grid includes vector-only, the three lexical modes, twelve English RRF combinations, and a simple-dictionary RRF sensitivity run. The English sweep uses constants 10, 30, and 60, vector limits 3 and 5, and lexical limits 5 and 10. The predeclared primary uses English any-term, k=30, the full configured vector shortlist of five, and a lexical limit of ten. Vector candidates always come from the unchanged production query. The experiment slices its shortlist for smaller candidate windows. Every configuration returns at most the production five results.

The Stage 1 metric definitions and eligibility rules apply at cutoffs 1, 3, 5, and 10. The @10 columns score the returned five-result shortlist. Precision uses the full cutoff as its denominator. The four questions without positive judgments have a separate table. A returned passage on those cases remains irrelevant under the original judgments. Generation abstention is unverified.

The JSON records gains and losses against vector-only at each cutoff, candidate counts, mean Jaccard overlap, category scores, and complete safe per-question rankings. The fixed exact-match slice uses eight original cases with named entities or acronyms. Phrase handling and exact instrument identifiers also have separate PostgreSQL regression fixtures.

## Reproduce

Use the normal backend Python environment and the local PostgreSQL instance with pgvector already installed. From the backend directory:

```powershell
$root = '../.local/retrieval-evaluation'
python -m app.evaluation.compare_hybrid `
  --gemini-baseline "$root/baseline-v1/report.json" `
  --gemini-snapshot "$root/baseline-v1/embeddings.json" `
  --output "$root/stage3-hybrid" --passes 4
```

The command writes `comparison.json` and `comparison.md`. Optional `--rank-constants`, `--vector-limits`, and `--lexical-limits` accept space-separated values. The predeclared primary stays in every grid. A vector limit cannot exceed the production shortlist. Each run verifies the dataset checksum, snapshot hash, retrieval controls, baseline ranks, scope canaries, and repeated ranks. The original Stage 1 and Stage 2 artifacts stay in place.

## Timing and limits

Median, nearest-rank p95, and maximum are reported for the first query sweep after index creation and for subsequent warm sweeps. Each measured hybrid executes both sources sequentially and applies RRF. The component timings and the end-to-end retrieval timing are reported separately. Method order rotates by question and pass. The benchmark avoids database restarts and shared cache resets, so a genuine cold database start remains unverified. It records index build time, heap size, and total index size for the synthetic relation.

Latency excludes HTTP routing, authentication, embedding inference, and PDF processing. The corpus has one passage per page and small per-project candidate pools. Production load, corpus-size scaling, and variability on unseen questions require separate evaluation.

## Test offline

```powershell
python -m pytest -q --postgres --tb=no --show-capture=no tests/test_hybrid_evaluation.py tests/test_retrieval_evaluation.py tests/test_embedding_comparison.py
```
