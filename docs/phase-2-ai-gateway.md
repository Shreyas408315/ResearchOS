# Phase 2 · Gemini AI Gateway

ResearchOS has one authenticated text-generation endpoint. The FastAPI gateway selects a configured Gemini deployment, enforces one deadline, normalizes the response, and writes a usage event for the signed-in owner. Signature 5.2 continues to use its existing routes and workspace. The React integration is a typed client and mutation hook for later product surfaces.

## Runtime architecture

1. The versioned API bounds the request stream before JSON parsing. It then validates the request, resolves the caller through `CurrentUser`, and creates an owner-scoped usage event.
2. If a project ID is supplied, the API reads it through the existing owner-scoped repository. Project context is opt-in. When supplied, only the name and description join the user's input. The system instruction describes them as untrusted metadata rather than research evidence. Database work finishes before any provider call.
3. The router maps the task to `fast` or `reasoning`. The gateway owns concurrency, the deadline, retries and fallback. The Google Gen AI adapter uses the Gemini Developer API's stable `v1` async `models.generate_content` call with a server-defined system instruction and maximum output tokens. SDK retry attempts are set to one, and FastAPI lifespan closes the clients. [Google Gen AI Python SDK](https://googleapis.github.io/python-genai/) · [Gemini generateContent](https://ai.google.dev/api/generate-content) · [Gemini API versions](https://ai.google.dev/gemini-api/docs/api-versions).
4. The response returns the logical tier, Gemini provider metadata, fallback status, token counts, latency and optional cost. The ledger preserves the configured primary model, the final model attempted, the provider-reported model version where available, the fallback model attempted, and the outcome.

## Setup and configuration

Create a key in Google AI Studio and put it in the backend environment or the ignored local `.env` file. Set the models you have enabled for the stable API. The app starts with empty credentials and empty model IDs. An authenticated AI request for an unavailable route returns `503 provider_unavailable`. Restart the backend after configuration changes. The Compose configuration forwards these settings to the backend only.

| Setting | Default and purpose |
| --- | --- |
| `AI_GATEWAY_ENABLED` | `true`. Set false to disable generation. |
| `GEMINI_API_KEY` | Empty. A Gemini Developer API key. |
| `GEMINI_MODEL_FAST`, `GEMINI_MODEL_REASONING` | Empty. Primary deployment per logical tier. |
| `GEMINI_MODEL_FAST_FALLBACK`, `GEMINI_MODEL_REASONING_FALLBACK` | Empty. Optional distinct Gemini deployment in the same tier. |
| `AI_TASK_GENERAL_MODEL`, `AI_TASK_SUMMARIZE_MODEL`, `AI_TASK_ANALYZE_MODEL` | `fast`, `fast`, `reasoning`. Values are logical tiers. |
| `GEMINI_MODEL_OPTIONS` | Empty JSON object. Key each entry by the configured canonical model ID. Optional keys are `tasks`, `max_input_chars`, `max_output_tokens`, `timeout_seconds`, and `pricing`. Missing task lists inherit the tier's assigned tasks. Model limits can lower the application-wide ceilings. |
| `AI_TOTAL_TIMEOUT_SECONDS`, `AI_PROVIDER_TIMEOUT_SECONDS` | `45`, `30`. Total request budget for reaching a provider result and maximum time per attempt. |
| `AI_MAX_RETRIES`, `AI_MAX_FALLBACKS` | `1`, `1`. Retries are counted across the request. Set fallback to zero to disable it. |
| `AI_RETRY_BASE_DELAY_MS` | `500`. Base delay for exponential backoff. |
| `AI_MAX_INPUT_CHARS`, `AI_MAX_OUTPUT_TOKENS`, `AI_MAX_BODY_BYTES` | `12000`, `1024`, `163840`. Character ceiling includes serialized project context. The body byte ceiling applies to the HTTP request. |
| `AI_MAX_CONCURRENT_REQUESTS` | `4` active generations per backend process. Saturated requests return 429. |
| `AI_DAILY_REQUEST_LIMIT_PER_USER` | `0` disables the quota. When enabled, a PostgreSQL atomic reservation counts authenticated, schema-valid submissions per owner and UTC day, including admitted failures. Retries and fallback share the original reservation. |
| `AI_PRICING_REVISION` | Empty. Required when configuring any model's pricing. |

The catalog accepts canonical Gemini IDs or a `models/` prefix. Option keys use the canonical ID. The primary must support all tasks routed to its tier. A fallback must support the selected task and the same input and output budget. Invalid bounds, unusable mappings, duplicate primary/fallback IDs in a tier, and prices without a revision fail configuration validation.

Pricing entries specify `input_per_million` and `output_per_million` in USD. Set `cached_input_per_million` if the model reports cache use and you want a cost estimate for those requests. Decimal values can be supplied as quoted strings. Reasoning tokens, when measured, use the output rate. Missing pricing or insufficient token data yields a null estimate. The decimal string in the API estimates the measured attempt at the configured flat rates. Provider billing can include other attempts and pricing tiers. [Gemini Developer API pricing](https://ai.google.dev/gemini-api/docs/pricing).

## Retry, fallback and failure behavior

- Retry explicit rate limits, selected 5xx responses and pre-send connection failures. Use exponential backoff with jitter and honor `Retry-After` within the original budget. The optional fallback runs after the primary retry budget is exhausted. There is no return to the primary.
- Credential, unsupported-model, request and content failures are terminal. In-flight timeouts, HTTP 408/504 and transport failures after possible submission are recorded as ambiguous. The gateway does not retry or fall back on those outcomes because the original request may have run and been billed.
- If the retry delay cannot fit, the gateway returns a deadline error or preserves a rate-limit response with its retry guidance. Provider connection, generation and waits share the same monotonic budget. Final ledger writes are separate database work.
- A pre-call ledger failure prevents model execution. A failed completion write returns a sanitized storage error and does not repeat the generation. A process interruption may leave a `running` record.

## HTTP contract

`POST /api/v1/ai/generate` uses the existing bearer session and accepts `task` (`general`, `summarize`, `analyze`), nonblank `input`, optional UUID `project_id`, and optional boolean `include_project_context` (default false). A context request requires a project ID. A project supplied without the flag is still owner-checked. Unknown request fields are rejected.

On success, the response includes `request_id`, `output`, logical `model`, `model_metadata` (`provider` and `fallback_used`), `latency_ms`, `usage` (input, output, total, cached input and reasoning token counts), and `estimated_cost` (amount, currency and pricing revision). Unavailable token counts are null. Model IDs, provider request payloads, and keys stay on the server.

Errors use `{"request_id":"…","error":{"code":"…","message":"…"}}`. Statuses are 401 for authentication, 404 for an inaccessible project, 413 for a large body, 422 for invalid input or content rejection, 429 for limits, 502 for provider failures, 503 for unavailability or storage, and 504 for deadline or ambiguous timeout. HTTP 429 from the provider may include `Retry-After`.

## Data and observability

Migration `0002_ai_usage` adds `ai_usage_events` and `ai_daily_quotas`. Migration `0003_ai_primary_model` preserves the primary model across fallback. Historical fallback events retain their known final model and leave the previously unrecorded primary null. An event stores the request identifier, user, task, tier, provider metadata, attempts, usage, timestamps, latency and a sanitized outcome. Owner foreign keys cascade on account deletion. Usage is internal to the backend.

Operational `ai_attempt` and `ai_request` events contain metadata only. Prompts, project descriptions, output, keys, raw provider errors and bearer tokens are excluded. Uvicorn strips query strings from generation access records. Nginx skips its duplicate access record for the gateway. Keep request data in the JSON body and credentials in headers or deployment secrets. An enabled generation forwards the input and any explicitly selected project metadata to Google.

The optional daily quota is cross-process on the shared PostgreSQL database. The concurrency cap is per process. Rate-limit and timeout behavior can still vary by provider account and configured model. Phase 2 does not provide retention automation, invoices, a global concurrent semaphore, or an AI chat screen.

## Verification and extension

From `backend/`, run `python -m pytest -q` for SQLite or `python -m pytest -q --postgres` for fresh PostgreSQL test schemas. Default tests use fakes or an in-process SDK mock transport. For one small billable request, set `AI_LIVE_TESTS=1` with an enabled gateway, a local key and a configured fast model, then run `python -m pytest -q --postgres --show-capture=no tests/test_ai_live.py`. The smoke authenticates a disposable user, calls the API, checks the PostgreSQL event and scans captured operational logs. Docker Compose runs the migrations during backend startup. Frontend verification uses the existing build and test commands.

[Phase 2 hardening verification and acceptance evidence](phase-2-hardening.md).

For a future provider, implement `TextProvider.generate` and normalize its response and failure categories. Register its client in app lifespan and extend the server-owned catalog and configuration with eligible deployments. Retain gateway ownership of deadlines, attempt counts and usage persistence. There is one registered implementation in this release, `GeminiProvider`.
