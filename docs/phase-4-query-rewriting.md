# Phase 4 Stage 5 · Query rewriting evaluation

Retain original-query Gemini vector retrieval. All four methods matched the original Stage 1 ranking in the recorded run. Normalization left all 36 questions unchanged. The Gateway received generation responses but none passed the original structured-output check. Gemini then returned a rate-limit fault and the evaluator stopped submitting generation requests. The live capture contains zero changed-query embeddings. The effect of a live rewrite on retrieval quality remains **NOT VERIFIED**.

The benchmark uses the original 36 questions, 12 documents, 36 passages, four scopes, and dataset SHA-256 **055f8a0c01b31e4e7ff5c7fa2fc0b567559d90a9242a481f897f43ac98e44d62**. It verifies the archived question vectors, exact baseline passage identities and distances, and the unchanged manual judgments before each capture. The original Gemini result was nDCG@5 **0.9769**, MRR **0.9688**, and Recall@5 **1.0000**. Each method returned five passages for all four no-evidence questions. Generation abstention remains **NOT VERIFIED**.

## Strategy configuration

| Method | Query handling |
| --- | --- |
| Original | Use the original question and archived Gemini query vector. |
| Normalization | Collapse whitespace and remove narrowly recognized conversational framing. |
| Single-query Gateway | Ask the existing general task for one concise search query with the original intent. |
| Multi-query Gateway | Keep the original first and ask for up to two unique alternates. Retrieve each branch independently and fuse by reciprocal rank. |

Every branch uses the existing PostgreSQL retriever, Gemini Embedding 2 at 768 dimensions, the 0.65 cosine distance cutoff, the 20-row scan cap, overlap filtering, and final top five. Fusion uses a rank constant of 60, weight two for the original branch, and weight one for each alternate. It deduplicates by stable passage ID. Ties prefer the original rank, then the stable passage ID.

The deterministic semantic check compares ordered tokens including names and their casing, identifiers, dates, units, quantities, negations, and clauses. It accepts a narrow list of spelling-preserving grammatical edits and common equivalents such as `usual` for `typical`. This deliberately limits the kinds of paraphrases the experiment can accept. The same audit runs during offline replay. The evaluator requires the exact JSON object shape, a non-empty query no longer than 480 characters, and a provider response no longer than 4,096 characters. An invalid member rejects the entire alternate set. Gateway, validation, and embedding failures fall back to the original and record a reason.

The evaluation adapter now requests a JSON schema on its existing Gemini SDK session while preserving the Gateway's request settings. The parser accepts bare JSON or a single JSON fence around the entire object. It rejects extra prose, duplicate keys, extra fields, and malformed JSON. The recorded live capture used the earlier bare-JSON parser and relied on prompt formatting. It recorded validation outcomes without retaining raw response bodies, so the specific cause of the malformed responses is unknown. The SDK schema and envelope behaviors were verified offline after the rate limit ended the live capture. [Gemini Generate Content reference](https://aistudio.google.com/api-reference/generate-content#GenerationConfig)

## Provider and isolation

The live capture routed the existing Gateway's `general` task to the configured fast tier and `gemini-3.5-flash-lite`. It used the existing timeout, retry, and fallback policy. Live runs reuse all passage embeddings and saved original query embeddings. Only unique validated changes enter the existing research embedding adapter. Mock runs use a fake text provider through the real Gateway and use the original saved vector for each alternate. Mock rankings and processing time serve as control results.

The live capture made 16 logical generation calls across 17 provider attempts. Fifteen responses failed validation and one logical request ended rate-limited. The provider reported 2,703 total tokens across the 15 generation responses. The capture made zero embedding requests. Both Gateway strategies fell back on all 36 cases, including the cases skipped after the rate limit.

In the mock capture, 28 questions exercised a changed query. For example, the original “How many monitoring stations ran in the April Alder Brook restoration study?” became “How many monitoring stations ran in April Alder Brook restoration study?” The multi-query fixture retained both forms, with the original first.

Retrieval runs in a rollback-only PostgreSQL schema. The benchmark probes a different owner and a sibling project, and validates the document, page, and scope of every branch hit before fusion. Reports retain original questions, validated and effective queries, branch rankings, and judgments from the synthetic corpus. Provider usage comes from the Gateway audit counters. Cost estimates require configured pricing and sufficient usage metadata. Embedding billing and production-scale latency remain **NOT VERIFIED**.

## Reproduce

Run from the backend directory in PowerShell with the normal virtual environment:

~~~powershell
$stage5Root = '../.local/retrieval-evaluation'
$stage5Inputs = @(
    '--gemini-snapshot', "$stage5Root/baseline-v1/embeddings.json",
    '--gemini-baseline', "$stage5Root/baseline-v1/report.json"
)
..\.venv\Scripts\python.exe -m app.evaluation.compare_query_rewriting run @stage5Inputs `
    --output "$stage5Root/stage5-query-rewriting-mock"

..\.venv\Scripts\python.exe -m app.evaluation.compare_query_rewriting replay `
    --comparison "$stage5Root/stage5-query-rewriting/comparison.json" `
    --output "$stage5Root/stage5-query-rewriting-replay"
~~~

Offline replay rebuilds rankings, fusion, scope checks, and metrics from captured branch results. It uses neither PostgreSQL nor a provider. The mock command uses isolated PostgreSQL and makes no provider calls. The optional `run --live` flag enables a fresh local capture with the configured Gemini credentials. Each case allows one logical generation request per Gateway strategy, with any retry handled by the existing Gateway. A rate limit, unavailability, ambiguous timeout, or repeated upstream failure stops further evaluation generation. A failed embedding request also stops submissions that cannot be evaluated.

The timing report distinguishes first-case measurements, warm distributions, embedding API request timing, memoized processing, and fixture execution. Its end-to-end values sum measured stages and include fallback queries.
