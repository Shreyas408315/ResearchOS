# Research Agent Gateway accounting and uncertainty

**Proposed.** Gemini provider policies remain owned by the Gateway. The public generation endpoint, task routes, provider model configuration and current question-embedding path keep their existing behavior. [Existing Gateway](../../backend/app/services/ai/gateway.py) · [Usage repository](../../backend/app/repositories/ai_usage.py)

## Stage and request mapping

| Runtime step | Call kind | Logical request |
| --- | --- | --- |
| Planner | Generation | `Task.GENERAL` with a versioned structured plan contract. |
| Retrieval | Embedding plus separately scheduled local retrieval | Existing question input and Gemini Embedding 2 at 768 dimensions. A Gateway-owned internal embedding facade owns future worker admission and upstream timeout. Local search uses the existing vector-only retrieval policy. |
| Analyst, critic, synthesis | Generation | `Task.ANALYZE` with role-specific validated input/output envelopes. |
| Discovery, render, deterministic validations | Discovery or local | No model request. Approved scholarly metadata calls have their own bounded allowance. |

If a future bounded transformation uses `Task.SUMMARIZE`, it requires an approved stage contract and the same validation and budget rules. Agents cannot supply raw provider model IDs or arbitrary tool endpoints. The server persists graph/contract version, role, step ID, phase revision, and immutable input digest. The role mapping passes logical tasks through `ModelRouter`. [Router](../../backend/app/services/ai/routing.py)

### Internal integration boundary

Current generation uses `Gateway.generate` for provider control and endpoint-owned `RequestUsage`, `reserve` and `finish` for project admission and usage. The database table is `ai_usage_events`. It has no run or step columns. The source adapter calls embeddings separately and currently returns vectors without usage metadata. A future internal application adapter will share Gateway routing, admission, cancellation, attempt handling and ledger semantics rather than calling the public HTTP route from a worker or manufacturing a FastAPI request. Keep owner, project access and daily quota checks. Release working transactions before provider I/O. [API boundary](../../backend/app/api/v1/endpoints/ai.py) · [Physical ledger schema](../../backend/app/models/ai_usage.py) · [Current embedder](../../backend/app/services/research_embeddings.py)

Allocate a globally unique `gateway_request_id` at attempt reservation. Persist the intent before the provider facade is invoked. Generation admission creates at most one existing ledger row for this ID, using the same authenticated owner and reserving daily quota once. On a duplicate ID, refuse new admission and inspect the existing receipt. Link `ledger_request_id` only after checking equality with the reserved UUID and the usage row's owner. Existing ledger records remain authoritative for generation usage. An embedding step has a gateway correlation ID and stores its nullable observed embedding usage in its reservation, with no invented generation-ledger event. Both paths share the same run deadline envelope.

Today the Gateway derives its deadline from the request audit start and configured timeout. The internal worker adapter will pass the remaining absolute and active budget to a future additive deadline interface. Effective time is the minimum of remaining run time, active allowance, step cap, gateway total cap and provider attempt cap. The Gateway controls per-call timeouts, physical retry backoff and compatible fallback. It keeps post-submission read timeouts and unknown dispatch terminal for that logical generation. The worker can recover a local step or provably unstarted reservation, with no worker-level provider retry policy. Embeddings keep one upstream attempt in the initial worker contract.

## Reservations and settlement

1. Lock the run before checking both the selected step allowance and total run allowance. Sum reservations and receipt charges by dimension, including held and in-doubt amounts. Reserve the conservative request envelope before adding parallel work. Reserve calls, input, output, reasoning and optional monetary ceilings. Account for every potentially billable Gateway attempt allowed by the configured retry/fallback policy. A single logical generation can cost multiple physical calls.
2. Set ceilings from enforceable stage input/response bounds and the configured model envelope. A token estimate alone cannot serve as a guaranteed upper bound. Disallow monetary-capped work if pricing, billable categories, provider attempt count or enforceable token bounds are unknown. For a token-only policy, allow only when the configured token envelope can be bounded. Include a conservative allowance for categories where the provider's documented ceiling is enforceable. Reject dispatch when the required policy cannot bound an exposed dimension.
3. Commit a one-shot reservation and attempt intent. The Gateway validates current admission and uses one unique ledger ID. Internal retries, if permitted, stay inside this request ID and its held envelope. Workspace jobs use separate configured capacity so they do not monopolize the current interactive path.
4. On documented no-dispatch, set `released`. On a known terminal call with usable normalized metadata, settle observed charges or known estimated costs and free verifiably unused headroom. If aggregate costs across physical attempts or token categories are incomplete, expose that fact and keep unresolved exposure conservatively held. The current ledger may record only available response usage for a request. Never multiply its final response tokens or cost by attempt count as a claim about provider bills.
5. On uncertain dispatch, set `in_doubt`. Treat held calls and budget exposure as still consumed for subsequent admission, including after safe skip. Persist sanitized reason and correlation ID. Reconciliation may attach observed usage or release exactly what is proven unused. Optional Decimal estimates require the configured versioned price and adequate usage fields. Unknown price, omitted tokens and unresolved outcome remain null rather than zero. Report known totals with explicit completeness and undispatched allowance separately.

No price values are specified. Use the existing Decimal rounding and cached/reasoning usage safeguards for known generation receipts. Do not interpret provider estimates as invoices. [Usage normalization and estimates](../../backend/app/services/ai/usage.py)

## Ambiguous provider outcomes

| Evidence | Accounting and execution action |
| --- | --- |
| `reserved` attempt with no committed dispatch intent | Prove it never reached the external boundary, release the reservation, and requeue the step within its local cap. |
| Intent recorded without authoritative outcome or gateway 504 with ambiguous submission | Record `ambiguous` on the attempt and step and `in_doubt` on the reservation. If safe remaining work exists, the run enters `awaiting_continuation`. The Gateway request is never replayed by the worker. |
| Ledger definitively records completion but validated step output was lost | Settle observed usage and preserve the unresolved execution outcome. An owner decision can continue without the step using eligible committed output or distinct remaining steps. |
| Dispatched call returns definitively failed after Gateway policy exhausted | Record attempt status `provider_failed`, step state `failed` and usage completeness. A run can continue independent work or end as `failed` if the dependency is essential. |
| Evidence arrives after cancellation, expiry or a higher fence | A dedicated accounting reconciler updates metadata under the same ID. The stale worker never commits claims, modifies run state or publishes a report. |

Future reconciliation is read-only against the existing receipt when possible. If the provider exposes a reliable trusted status/usage lookup for the specifically recorded receipt, an approved reconciliation adapter can use it without making a new generation request. A missing late response or audit row is not proof of no dispatch. In `awaiting_continuation`, the owner authorizes `continue_without_step` and the terminal attempt and step states are preserved. Unknown receipts remain evidence of uncertain cost. Repeated API submissions and worker recovery use stable scoped keys, unique reservations and outcome-event deduplication. These prevent duplicate application dispatch or accounting even when external billing cannot be verified. [Worker recovery cases](research-agent-worker-recovery.md) · [State vocabulary](research-agent-state-vocabulary.md)
