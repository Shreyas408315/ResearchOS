# Phase 4 Stage 6 · Context compression evaluation

Retain the original uncompressed context. Relevance-focused extraction reduced the measured context from **5,296 to 5,233 estimated tokens**, a **1.19%** reduction across the benchmark and **0.22%** across the assembled answer prompts. It shortened 10 of 36 cases. Each of the 75%, 50%, and 25% targets produced the same safe result, and no case reached the requested target. Exact deduplication found no adjacent repetitions in the frozen passages. The Gateway fixture returned the same selections as relevance-focused extraction.

## Frozen baseline

The evaluation uses the original 36 questions, 12 documents, 36 passages, four scopes, and dataset SHA-256 `055f8a0c01b31e4e7ff5c7fa2fc0b567559d90a9242a481f897f43ac98e44d62`. The production repository reproduces the archived Gemini Embedding 2 rankings and distances in a rollback-only PostgreSQL schema using saved vectors. The runner freezes original rank order, source text, passage and document identifiers, page, scope, owner, and project. It verifies each frozen record against the retrieved database row and original benchmark.

The rollback-only schema includes cross-owner and sibling-project canaries. No selection stage changes the original authorized list of passages or its order. Each retained item is represented by start-inclusive, end-exclusive Python character offsets in its source passage. A gap marker separates nonconsecutive retained text. The production citation validator checks the excerpt against the prepared context and against the same reference in the original frozen context.

## Strategies and budgets

| Strategy | Policy |
| --- | --- |
| Original | Use every frozen passage verbatim in retrieval order at the 100% control. |
| Exact deduplication | Drop adjacent, byte-for-byte identical sentences within the same passage. Keep their first occurrence and preserve every passage identity. |
| Relevance-focused extraction | Keep the first sentence of each passage, question-term matches, detected names and quantities, and lexical safeguards for negations and conditions. Preserve an adjacent sentence when a selected sentence begins with a backward reference. Fill remaining budget in descending order of nearby question-term overlap, with original order breaking ties. |
| Gateway fixture | Use the existing `analyze` task with a mocked provider that proposes exact sentence records. Validate every passage ID, document, page, scope, offset, and text against the frozen source and reject lost mandatory evidence. |

All three compression methods run at 75%, 50%, and 25% targets. The budget applies to prepared context text. Whole required sentences take priority over the target. Unsupported abstractions, invented references, altered excerpts, malformed output, gateway timeouts, and mixed-scope inputs are rejected. Invalid or unavailable model selections fall back to the original text. The schema records fallback reasons and provider-attempt counts.

The offline tokenizer proxy counts each Unicode word or single non-whitespace punctuation character. The report separately measures complete assembled prompts, including the question, grounding instructions, and JSON framing. Counts are estimates for comparison within the experiment. Exact Gemini token counts and provider billing remain **NOT VERIFIED**.

## Evidence and answers

Every method retained all **36 baseline-visible fact excerpts**, **49 relevant passage occurrences**, and **42 relevant document occurrences**. The qualifier audit found zero losses in sentences detected by the lexical rules. The manually inspected ambiguous cases retained all **14 contrast excerpts**, including differing locations, schedules, values, and source qualifiers. These excerpt checks preserve alternatives for review. They do not create new gold answers for ambiguous questions.

Original and compressed contexts go through the same production prompt builder, the same mocked Gateway task and settings, and the unmodified production answer validator. The fixture uses existing Stage 1 fact annotations and emits a claim only when it finds the labeled quote in its cited source. It exercised 32 questions per configuration. The four ambiguous questions have no gold answer annotations and were assessed separately for contrast retention. Each no-evidence case produced fixture abstention in every configuration. These checks validate the local pipeline and exact citations. Live factual correctness, citation accuracy, unsupported answer rate, and abstention are **NOT VERIFIED**.

Stage 5 ended with rate limiting and established structured output only with a mocked transport. This did not establish the response contract for grounded answers. Stage 6 made zero live Gateway or embedding requests. The report preserves the configured `analyze` route and separately identifies the fixture route and local latency. It records a traced Python allocation sample outside the timed comparison.

## Reproduce

Run from the backend directory in the normal virtual environment:

~~~powershell
$stage6Root = '../.local/retrieval-evaluation'
..\.venv\Scripts\python.exe -m app.evaluation.compare_context_compression run `
  --gemini-baseline "$stage6Root/baseline-v1/report.json" `
  --gemini-snapshot "$stage6Root/baseline-v1/embeddings.json" `
  --stage5 "$stage6Root/stage5-query-rewriting/comparison.json" `
  --output "$stage6Root/stage6-context-compression"

..\.venv\Scripts\python.exe -m app.evaluation.compare_context_compression replay `
  --comparison "$stage6Root/stage6-context-compression/comparison.json" `
  --output "$stage6Root/stage6-context-compression-replay"
~~~

Offline replay uses the captured passage snapshots, span selections, and fixture decisions. It reconstructs the comparisons and revalidates citations without database access or provider calls. Timings remain the captured values.
