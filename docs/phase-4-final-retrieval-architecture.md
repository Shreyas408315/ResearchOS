# Phase 4 Stage 7 · Final retrieval architecture

Retain the current Gemini Embedding 2 vector-only configuration. The checkout and running backend each reproduced the original 36-question rankings, distances, passage order and citation identities with the saved vectors. The check is technically validated on this corpus. Benchmark performance is provisional, and production-scale performance and live grounded answer quality remain **NOT VERIFIED**.

## Production path

The authenticated research endpoint verifies project ownership before reading an index. Its existing Gemini adapter formats the original question for question answering and requests 768-dimensional vectors. The PostgreSQL repository limits search to ready documents with the configured model and dimension in that owner and project. It uses exact cosine distance, a 0.65 cutoff, and a 20-row scan cap, then suppresses overlapping same-page candidates at 0.85 and returns the top five. Equal distances are ordered by chunk ID. PostgreSQL holds source text, page and document identity together with the vector.

PDF ingestion extracts page text in a bounded subprocess. The chunker preserves page boundaries and uses 1,000 characters with 120 characters of overlap. Embedding batches contain at most eight inputs. A processing lease guards the replacement transaction. A normal read keeps the chunk ID stable. A re-index issues fresh chunk IDs to prevent stale answers from citing a replaced index.

The grounded answer pipeline sends the original question and full retrieved passages through the existing analyze route. Citation validation checks each quote against the supplied source and assigns page and document metadata from that source. Before returning an answer, the endpoint verifies that cited chunks still belong to the current authorized index.

The running backend uses the established scan and overlap values in-line. The checkout exposes them as repository constants and shares the query text formatter. Source fingerprints differ for retrieval, embeddings and the research endpoint. The deployed probe confirms exact behavior for archived retrieval on this corpus. The grounded validator fingerprint also matches. Whole-deployment parity remains unverified.

## Evidence from Stages 1–6

| Stage | Result | Decision |
| --- | --- | --- |
| 1 | Gemini nDCG@5 0.9769, MRR 0.9688, Recall@5 1.0000 | Freeze the archived baseline and original judgments. |
| 2 | Tested quantized BGE-M3 nDCG@5 0.9243 | Retain Gemini Embedding 2. |
| 3 | Best tested hybrid nDCG@5 0.9531 | Reject hybrid retrieval. |
| 4 | Best reranker nDCG@5 0.9576 with 3.73 s median retrieval | Reject the tested reranker. |
| 5 | Seventeen live attempts and zero changed-query vectors | Defer query rewriting. |
| 6 | Focused compression saved 1.19% of context and 0.22% of the full prompt | Keep full context. |

## Parameter findings

The archived corpus has 36 questions and nine passages per scope. Each judged page has one indexed chunk. Experiments measured 13 single-parameter alternatives before two planned combinations. The checkout experiment kept scan and top-k independent. It verified that the evaluation-only query matched the production repository for the control and used two warm repetitions per question. All configurations retain Stage 1 metrics and eligibility.

- A 0.30 cutoff preserved all aggregate rank metrics and reduced confusable passage occurrences from 28 to 26. It returned 158 passages across the 36 questions, compared with 180 at 0.65. All four no-evidence cases still received five passages. The result makes 0.30 an experimental holdout candidate.
- A 0.25 cutoff reduced Recall@5 to 0.9167, nDCG@5 to 0.9116, and multi-document evidence coverage to 0.7500. It also produced two empty results.
- Scan caps of 5, 10 and 40 and overlap thresholds of 0.70 and 0.95 reproduced the original rankings. The original corpus cannot estimate the effect of competing chunks on the same page. The focused suite exercises that case separately.
- Top three reduced Recall@5 to 0.9792. Top eight and ten surfaced more distractors while preserving the baseline’s Recall@5. The tighter threshold and smaller scan combination matched the 0.30 cutoff alone. The tighter threshold and top-eight combination added passages with no improvement to the measured ranking metrics.
- Supported chunk size and overlap alternatives produced identical chunks on these short pages. The 160-character structural diagnostic created 50 chunks and changed eight documents. That diagnostic is outside the supported production size range. Its ranking impact requires newly indexed vectors and judgments for the new passage boundaries.

## Expanded benchmark intake

The repository contains the original synthetic evaluation corpus and no separate collection with documented reuse rights and independently reviewed labels. The expanded manifest has **zero approved documents and zero reviewed questions** against a target of at least 150. The original corpus remains separate.

Register each approved source with its rights evidence, recorded review, source checksum, and stable passage IDs linked to physical pages. In the manifest, each question records the source document set, expected relevant passages, pages, grades, answerability, category, and review status. An independent human reviewer with a recorded review date is required to count a label as reviewed. Record adjudication notes where reviewers disagree. A source registration asserts documented permission and should be checked against its evidence before inclusion.

Cover terminology, exact identifiers, paraphrases, multi-document and multi-page evidence, comparisons, numbers and qualifications, confusable passages, unanswerable questions, and ambiguous or conflicting evidence. Keep a reviewed holdout split by source collection or project when documents become available. Choose and freeze parameter changes on the development set, then score the holdout and inspect regressions by category.

## Answerability and citation evidence

The archived retrieval results contained sufficient labeled facts for 24 questions, partial evidence for four, ambiguous evidence for four, and irrelevant passages for four. An empty retrieval and irrelevant retrieval are distinct. The four no-evidence questions each returned five irrelevant passages. The original reports also flagged 24 cases with an irrelevant page from a correct document and 22 cases with confusable distractors.

The existing grounded builder and validator passed 32 annotated answer fixtures and 36 fixture page citations. Four no-evidence fixtures abstained. The other four questions have ambiguous source material and lack gold answers. Their 14 manually checked contrast excerpts stayed available. A regression test runs the real authenticated ask endpoint with a mocked provider and replaces a cited index during generation. The backend returns evidence-changed abstention, the old source returns 404, and the replacement reports its correct page.

The citation validator rejected a fabricated quote and a reference outside the prompt. A fixture paired an unrelated factual claim with an authentic quote, and the validator accepted it. Quote provenance establishes the source and page. Stage 7 also ran one live grounded no-evidence question through the existing Gateway's analyze task. Gemini 3.6 Flash correctly returned insufficient evidence with zero citations despite receiving five irrelevant passages. It took one attempt and 10.90 seconds. Live semantic support, contradiction resolution, and general abstention remain unverified.

## Operational evidence

The 72 warm checkout SQL measurements produced 4.53 ms median, 7.28 ms p95 and 9.23 ms maximum. A separate deployed probe used six synthetic live query embeddings in a rollback-only schema. All six succeeded, with five warm observations. Warm embedding p50 was 486.63 ms, and warm combined embedding plus SQL p50 was 489.18 ms. These are local samples. They establish neither provider billing nor a production latency SLO.

The synthetic PostgreSQL plan used scoped B-tree joins and an exact distance sort with a 29 KiB sort. The active index catalog contains B-tree keys and no approximate vector index on the research tables. Those observations apply to the tested data size. [PostgreSQL 16 EXPLAIN guide](https://www.postgresql.org/docs/16/using-explain.html)

The application uses request-scoped SQLAlchemy sessions with connection pre-ping. Every request embeds the original query. The existing adapter has a 12-second deadline and one SDK attempt. The gateway uses its existing model configuration, bounded attempts and sanitized error outcomes. Existing audit logs track Gateway attempts and usage without raw prompts. The retrieval path does not currently export separate embedding and SQL timings.

Monitor embedding and SQL p50/p95 separately, provider failure codes, result counts, empty-result rates, citation rejections and stale-source outcomes. Use independent judged cases to track abstention and semantic support. Measure production-scale query plans and throughput before considering an index or embedding cache.

## Readiness decisions

| Area | Classification |
| --- | --- |
| Exact cosine ranking, scope isolation and source identity | Validated on the checked corpus and fixtures |
| Gemini Embedding 2, 768 dimensions, cutoff 0.65, scan 20, overlap 0.85, top five | Provisionally validated |
| Page-local 1,000/120 chunking, original queries and full context | Provisionally validated |
| Exact quote, page and stale-source validation | Validated locally |
| Cutoff 0.30 and smaller scan limits | Experimental |
| Semantic claim support, live abstention, production capacity and cost | Not verified |

## Reproduce

Run from the backend directory in the normal virtual environment:

~~~powershell
$stage7Root = '../.local/retrieval-evaluation'
..\.venv\Scripts\python.exe -m app.evaluation.compare_retrieval_readiness run \`
  --history-root "$stage7Root" --output "$stage7Root/stage7-checkout-recheck"

..\.venv\Scripts\python.exe -m app.evaluation.compare_retrieval_readiness replay \`
  --capture "$stage7Root/stage7-final/production-readiness.json" \`
  --output "$stage7Root/stage7-final-replay"

..\.venv\Scripts\python.exe -m app.evaluation.deployed_retrieval_probe \`
  --container researchos-pgvector-backend-1 \`
  --snapshot "$stage7Root/baseline-v1/embeddings.json" \`
  --output "$stage7Root/stage7-deployed-recheck.json"
~~~

The checkout and deployment capture commands use disposable schemas and the benchmark’s saved vectors. Replay needs the captured file and the original dataset, and revalidates retained ranks, citations, and metrics offline. The optional deployed `--live-embedding-probe` flag adds up to six live timing requests and stops on the first embedding error. Live query vectors are discarded after timing and are excluded from scored rankings.
