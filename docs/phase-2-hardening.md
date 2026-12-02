# Phase 2 hardening verification

This review continues the Gemini-only gateway on `feature/phase-2-ai-gateway`. Phase 1 authentication, project management and Signature 5.2 remain the product foundation. No usage-reading API is exposed.

## Changes

| Files | Why |
| --- | --- |
| `backend/app/services/ai/gateway.py` and `providers/gemini.py` | Accept provider output only inside its attempt budget. Preserve observed usage if a response arrives late. Keep an extreme numeric `Retry-After` outside the retry window. |
| `0003_ai_primary_model.py`, usage model and repository | Record the configured primary before provider work so fallback cannot overwrite it. Backfill historical direct attempts where the primary is known. Preserve unknown history for older fallback events. |
| AI endpoint, schemas and typed client | Return safe provider and fallback metadata while retaining server-side model IDs and versions in the owner-scoped ledger. |
| `backend/app/core/access_logging.py`, `main.py` and `frontend/nginx.conf` | Remove the gateway query string from routine access logs and sanitize provider initialization and cleanup failures. |
| `backend/app/services/ai/usage.py` | Return a null cost estimate when reported totals conflict with the measured text and reasoning tokens. Retain exact Decimal arithmetic. |
| `backend/tests/test_ai.py`, `test_ai_migrations.py`, `test_ai_live.py` and fixtures | Verify routing, time budgets, isolation, storage failures, privacy and migration history with deterministic data. The opt-in smoke now covers the authenticated endpoint and its PostgreSQL event. |

The baseline reproduced three defects. The ledger lacked a separate primary model field, a simulated late result was accepted, and a synthetic query marker appeared in both Uvicorn and Nginx access records. The corresponding regression tests and fresh-stack smoke verify the corrections.

## Acceptance evidence

| Requirement | Result | Executed evidence |
| --- | --- | --- |
| General, summarize and analyze route to the configured tiers and models. Configuration changes selection. Unsupported IDs fail safely. | **PASS** | `test_task_routing_uses_configured_provider_model` covers all three paths twice and verifies the public tier, provider metadata and actual model and version in the ledger. `test_sdk_terminal_failures_do_not_retry_or_fall_back` covers provider 404. |
| Primary success, transient retry, fallback success, exhausted attempts, configured fallback cap and terminal failures. | **PASS** | `test_gateway_attempts_and_persistence`, `test_fallback_policy_can_disable_another_attempt` and `test_sdk_terminal_failures_do_not_retry_or_fall_back` verify order, counts, terminal credential and model failures, and recorded primary, final and fallback models. |
| Connection failures, ambiguous submission, exponential jitter and `Retry-After`. | **PASS** | `test_gemini_recognizes_pre_send_and_ambiguous_transport_failures`, `test_retry_policy_honors_backoff_and_deadline`, `test_retry_after_and_sanitized_sdk_errors` and terminal HTTP 408/504 cases. |
| One monotonic deadline and bounded provider calls. Per-process concurrency and slot release. | **PASS** | `test_retry_wait_and_provider_attempts_share_one_monotonic_budget`, `test_deadline_rejects_a_late_provider_result`, `test_timeout_and_incompatible_fallback`, `test_http_saturation_and_slot_recovery` and `test_failed_or_timed_out_attempt_releases_slot`. |
| Authentication, owner association, no usage-reading access, no ownership field supplied by clients. | **PASS** | `test_protected_and_bounded_api`, `test_project_existence_and_ownership_are_checked_even_without_context` and `test_daily_quota_is_atomic_and_isolated` use real sessions and independent owners. |
| Project context opt-in, missing and foreign IDs, and supported fields only. | **PASS** | `test_generation_and_project_context` verifies the exact transmitted metadata and instruction boundary. `test_project_existence_and_ownership_are_checked_even_without_context` checks foreign and missing projects with the flag both ways. `test_protected_and_bounded_api` rejects context without a project ID. |
| PostgreSQL ledger for success, failure and timeout. Reservation and completion failures, repeat requests and account deletion. | **PASS** | PostgreSQL `test_gateway_attempts_and_persistence`, `test_failed_or_timed_out_attempt_releases_slot`, `test_failed_reservation_prevents_generation`, `test_storage_failure_never_repeats_generation`, `test_ledger_request_id_uniqueness` and `test_user_delete_cascades_owned_usage_and_quota_only`. The simulated interrupted completion rolls back and leaves its own row running. |
| Concurrent owner quotas, UTC rollover, and one reservation across attempts. | **PASS** | PostgreSQL `test_daily_quota_is_atomic_and_isolated` and `test_quota_rotates_at_utc_midnight_and_fallback_shares_reservation`. |
| Token normalization and exact cost, including cached input, reasoning, fallback prices, zeros, missing values and conflicting counts. | **PASS** | `test_normalization_and_cost`, `test_priced_reasoning_route_records_decimal_cost`, `test_fallback_pricing_uses_observed_attempt_and_decimal_precision` and `test_cost_preserves_zero_and_rejects_incomplete_or_inconsistent_usage`. |
| Logging, privacy and sanitized API errors. | **PASS** | `test_gateway_errors_and_logs_redact_prompt_output_provider_and_credentials`, `test_provider_lifecycle_exception_logs_exclude_credentials` and `test_gateway_access_scrubs_query_without_changing_other_access_records`. Fresh Compose smoke checked absence of distinct query, prompt and credential markers in actual access and application logs. |
| Model and quota configuration validation. Safe disabled and missing credentials behavior. | **PASS** | `test_invalid_configuration`, `test_environment_model_options_validate_and_enforce_global_bounds`, `test_missing_credentials_and_owner_isolation` and `test_disabled_gateway_never_calls_provider`. |
| Fresh Docker startup, Phase 1 upgrade, migration restart, health, environment routing and image secret checks. | **PASS** | Fresh `docker compose up -d --build --wait`, `alembic current` at `0003_ai_primary_model`, and `alembic check` with no drift. The Compose smoke restarted the backend and reread the existing project and usage event. `test_phase1_upgrade_preserves_projects_and_existing_ai_metadata` seeds the Phase 1 schema and verifies both later migrations and historical fallback handling on both database engines. |
| Live Gemini generation, token metadata, PostgreSQL event and logs. | **NOT RUN** | The targeted `AI_LIVE_TESTS=1` check stopped at its credential gate. This checkout did not have a Gemini API key or fast model configured. No external generation request was made. |

## Test results

| Check | Executed result |
| --- | --- |
| `python -m pytest -q` from `backend/` | 82 passed on SQLite. The opt-in live test was skipped. |
| `python -m pytest -q --postgres` from `backend/` | 82 passed in fresh PostgreSQL test schemas. The opt-in live test was skipped. |
| `npm test` from `frontend/` | 8 passed. |
| `tsc --noEmit` and `npm run build` | Both passed. The existing Zod annotation notices remain visible. |
| `npm run test:e2e -- --reporter=line` in Edge against the fresh Compose stack | 34 passed and 8 existing viewport or fixture cases were skipped. The scheduled capture fixture covered all six release viewports. [Phase 1 skip audit](phase-1-release.md#playwright-skip-audit). |
| Targeted live smoke with `AI_LIVE_TESTS=1` and `--postgres` | **NOT RUN**. The credential check skipped the test before provider execution. |

## Remaining verification

The mocked SDK and API tests establish application behavior and normalized accounting. The live smoke still needs locally configured credentials and a fast model on the enabled gateway. It is opt-in and issues one narrowly bounded generation. Actual provider availability and billed amounts remain outside the verification.

Concurrency is per process. A database interruption can leave an event running, and an ambiguous provider attempt may have incurred a charge. Historical fallback rows cannot reveal a primary they never recorded. The privacy check covered application logs and the supplied local Compose access logs. Additional production ingress or telemetry requires its own log review.
