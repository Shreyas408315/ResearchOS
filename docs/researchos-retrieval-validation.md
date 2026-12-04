# ResearchOS pre-Phase 5 retrieval validation

**The sprint is incomplete.** The live pilot validated five no-evidence outcomes and four source-grounded answers. A provider rate limit left most of the planned live cases unverified. The review workflow is usable and has zero independently accepted questions. The workload established useful local SQL limits. Production-scale readiness remains unverified.

## Architecture and scope

The active backend's settings and retrieval and embedding source fingerprints matched the Stage 7 deployed snapshot. The retained path is Gemini Embedding 2 at 768 dimensions, exact cosine distance cutoff 0.65, a 20-row scan, same-page overlap suppression at 0.85, and final top five. Indexing stores 1,000-character page-local chunks with 120 characters of overlap.

The live harness calls the existing authenticated research endpoint with four disposable accounts, owner-scoped projects, and a separate temporary PostgreSQL database. It loads the original Stage 1 passage vectors and runs new query embeddings and answer generation through the configured production adapters. Retrieval is measured before prompt construction. Every selected passage is checked against its expected synthetic scope, document, page and exact text before the model receives it. Signup credentials, private JWTs, production credentials, and invalid raw model bodies are excluded from reports. Endpoint response text in the capture comes from synthetic inputs only and is redacted before writing.

The production model routing, timeout, retry, fallback, quotation rules and schema were used as configured. The Gateway analyze task used the reasoning tier. The adapter bounds query embedding at 12 seconds with one SDK attempt. The Gateway's configured total and per-provider limits were 45 and 30 seconds, with existing retry and compatible fallback routing. No case was resubmitted after an ambiguous timeout. One fresh batch resume continued only unsubmitted cases. The provider rate limit then stopped the remaining cases.

## Live evidence

The no-evidence set contains 20 distinct questions authored for the immutable Stage 1 synthetic corpus. It covers false premises, nonexistent values, unsupported names, dates and identifiers, unsupported details on a genuine subject, semantically similar passages, and unavailable sources. A live pass requires a production-validated response with insufficient evidence and zero factual claims or citations. A Gateway error is unverified. The report separates empty retrieval and other retrieval-only abstentions from model abstention.

Seven no-evidence cases were submitted. Five valid model responses all abstained. One timed out ambiguously and one was rate-limited, leaving 13 additional cases unsubmitted. The two observed denominators are **5/5 valid model responses** and **5/7 submitted requests**. The suitability of abstention on the full cohort remains unverified.

The grounded panel contains 14 existing annotated questions across direct, paraphrase, terminology, multi-page, multi-document, partial, and ambiguous groups. Six were submitted. Four direct or terminology cases passed production validation. Two paraphrase cases recorded Gateway success followed by grounding rejection. Invalid model bodies were not retained, so the precise parsing or citation failure is unknown. This corpus has differing scenarios and no adjudicated contradictory pair. There are no live observations for multi-page, multi-document, partial, ambiguous, or contradictory cases in this sprint.

Every accepted atomic claim is presented with its original passage and page for review. The evaluator checked the number, terminology and material qualifiers against immutable Stage 1 fact excerpts. The pilot had 4/4 supported claims, 4/4 covered facts, 4/4 supporting citation links, 4/4 accurate pages and 0/4 missing qualifiers. These are evaluator comparisons with prior synthetic annotations. The pilot has zero independent human reviewers and does not establish broad factual correctness. Quote provenance alone does not establish that a claim follows from a quotation, as the Stage 7 fixture demonstrated.

## Human annotation workflow

The expanded registry is separate from the original benchmark and targets at least 150 independently accepted questions. No separate corpus with documented reuse permission and human judgments was available in the repository. The seeded registry contains zero sources and zero reviewed questions.

1. Register real sources with stable document IDs, a reuse-rights basis and reference, a named rights reviewer and date, source byte checksums, and passage IDs mapped to physical pages. Add the exact text for each registered passage. The workflow checks its checksum.
2. Create candidate questions with stable IDs, original wording, author, origin, category and the registered source set. Add an awaiting-review event to submit them. The Markdown queue expands the actual text and page for inspection.
3. Record a separate human review with a reviewer identifier and timezone-aware timestamp. Rate every passage in the reviewed source set from 0 to 2, supply an exact excerpt for each positive grade, confirm physical pages, and label answerability, category and ambiguity. Record corrections in the decision notes and optional corrected question. Use the rejection workflow when the evidence is inadequate or review fails.
4. To correct a completed decision, record a new awaiting-review event and obtain a fresh independent review. Preserve both events. Count only the latest accepted state.

The workflow records the reviewer's declaration and retains an audit trail. It cannot authenticate a person. Synthetic pilot claims remain in a separate queue and never count toward the expanded cohort.

## Workload and boundaries

The local workload used four synthetic tenants. Each tier increased every project from 32 to 192 to 768 documents, at eight chunks per document. That produced 256, 1,536 and 6,144 chunks per project and up to 24,576 total. Each of the 12 size/concurrency cells measured 100 queries after warm-up. Closed-loop concurrency was 1, 5, 10 and 25. A 75% hot-project share and repeated saved queries approximate a busy workspace. Synthetic vectors and corpus-shaped payloads model storage and query pressure. They are not retrieval judgments.

The database was isolated and limited to four virtual CPUs and 1.5 GiB. The existing pool behavior allowed up to 15 concurrent checkouts. At 6,144 chunks per project, local SQL end-to-end p95 was 64.23 ms under a single request, 96.06 ms at five, 266.34 ms at ten, and 2,750.23 ms at 25. The largest tier's peak cgroup memory was about 501 MiB. All 1,200 queries succeeded, with no errors or timeouts. The first pool connection per tier and warm distributions are separate. Warm timings include pool wait and an ownership check. A container CPU estimate includes collection overhead and serves as an approximation.

The serial live latency sample includes authenticated ASGI request handling, live embedding, SQL and grounded generation. It excludes traffic through a remote browser or proxy. The local concurrent workload exercised SQL and connection pressure. Paid provider concurrency, hosted capacity, production scale latency, and cost remain unverified.

## Reproduce

Run from the backend directory in the normal virtual environment. Use a new capture path for a fresh live evaluation and obtain provider capacity before a larger run.

~~~powershell
$validationRoot = '../.local/retrieval-evaluation'
$validationSnapshot = "$validationRoot/baseline-v1/embeddings.json"
..\.venv\Scripts\python.exe -m app.evaluation.validation_live --live `
  --snapshot $validationSnapshot --output "$validationRoot/validation-sprint-recheck/live-capture.json"
..\.venv\Scripts\python.exe -m app.evaluation.validation_load `
  --snapshot $validationSnapshot --output "$validationRoot/validation-sprint-recheck/load-capture.json"
..\.venv\Scripts\python.exe -m app.evaluation.validation_review `
  --packet evaluation/datasets/validation-review-v1.json `
  --output "$validationRoot/validation-sprint-recheck/review-queue.md"
..\.venv\Scripts\python.exe -m app.evaluation.validation_report `
  --output "$validationRoot/validation-sprint" `
  --review-packet evaluation/datasets/validation-review-v1.json `
  --stage7 "$validationRoot/stage7-final/production-readiness.json"
~~~

To apply a recorded review event, pass its JSON file with `--event`, the stable question ID with `--candidate`, and a new packet destination with `--output`. The evaluation report reads captured live, load, configuration, source audit and regression artifacts. Rendering makes no provider calls.

## Decision and remaining work

Retain the current production retrieval configuration. The sprint supports scoped retrieval correctness and exposes connection-pool tails under a controlled local workload. The live structured-output failures need separate diagnostic codes to distinguish provider transport, malformed output and invalid citation evidence without collecting raw responses. The evidence supports leaving current validation and Gateway settings in place.

Before accepting Phase 5, independently review a real corpus, complete the live no-evidence cohort with available quota, test partial and contradictory evidence, and measure live concurrency on representative staging infrastructure. The current report leaves all five broad acceptance gates open.
