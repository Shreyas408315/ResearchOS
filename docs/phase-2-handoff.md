# Phase 2 handoff

Phase 2 will add an AI Gateway and Model Router. The Phase 1 data models, HTTP contracts, authentication dependencies and configuration are documented in [Phase 1 architecture](architecture.md). Keep that boundary intact when introducing the gateway.

## Recommended integration

| Layer | Proposed location and responsibility |
| --- | --- |
| Route | `backend/app/api/v1/endpoints/ai.py` for a protected `POST /api/v1/ai/generate`. Register alongside the versioned routes. Resolve `CurrentUser` before starting model work. |
| Public contracts | `app/schemas/ai.py` for bounded input, response, usage and sanitized errors. Reuse Pydantic validation and the validation-error format. |
| Gateway | `app/services/ai/gateway.py` for deadlines, policy, adapter calls and outcome measurement. Use one total deadline that includes retries and fallback. |
| Routing | `app/services/ai/routing.py` for a server-owned rule table keyed by task and permitted capabilities. Keep allowlisted logical model names separate from provider identifiers. |
| Providers | `app/services/ai/providers/` for an async protocol, normalized usage and failure types, and adapters. Inject a fake adapter into tests before wiring a provider. |
| Usage | Start with sanitized request events. If durable usage is needed, introduce a dedicated model and migration in Phase 2 with an explicit owner reference. |

## Proposed first contract

- Send `task` from a constrained enum, a bounded `input` string, and optionally `project_id`. Resolve project context through the owner-scoped repository. The authenticated identity comes from `CurrentUser`. Make any context sent to a provider explicit in the UI.
- A successful JSON response includes `request_id`, `output`, a logical `model` identifier, `latency_ms` and normalized `usage` with input and output token counts when supplied. An optional cost estimate should include currency and pricing revision. Leave unsupported values null.
- Reuse 401 and the owner-scoped 404 convention. Use 422 for validation, 429 for product limits, and 502, 503 or 504 for sanitized upstream failure, unavailability or elapsed deadline. Provider payloads and credentials stay inside the adapter.
- Retry transient upstream failures within the same deadline and attempt budget. Consider duplicate charges when the provider may already have accepted a timed-out request. Use fallback when execution state and policy permit it. Record attempts, elapsed time, tokens and estimated cost per request. Define who can see usage events before collecting them.

## Existing conventions to reuse

- The backend uses FastAPI, Pydantic Settings, SQLAlchemy, PostgreSQL, Alembic, PyJWT and Argon2. Add provider secrets through typed settings and environment configuration. Document names with empty placeholders and resolve permitted models server-side.
- The frontend uses a typed fetch wrapper and TanStack Query, plus React Hook Form and Zod. Reuse the shell, Base UI primitives, project reading sheet, workspace state and skeleton components, error parsing and status announcements when a later phase exposes gateway features.
- Logs should include server request ID, sanitized model route, attempt number, outcome, latency and usage. Avoid prompts, model output, tokens, third-party responses and provider credentials. Use the generic authentication event and SQL parameter redaction as the baseline.
- Test routing, retry, timeout, fallback and usage with deterministic fake providers. Add HTTP tests for project ownership, malformed requests and redacted failures. Follow the SQLite and isolated PostgreSQL conventions for future persistence. Verify a complete browser flow once a user interface is approved.

Phase 2 planning introduces no provider dependency, database migration or production route. Deferred areas include retrieval, orchestrators, tool integrations, shared caches and streaming. [Phase 1 release scope](phase-1-release.md).
