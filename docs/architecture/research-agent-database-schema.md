# Research Agent PostgreSQL schema

**Proposed schema for a later authorization.** [Blueprint](research-agent-implementation-blueprint.md) · [ER diagram](research-agent-implementation-er.mmd)

## Conventions and existing tables

Target PostgreSQL 16. All timestamps are `timestamptz`, stored and serialized as UTC. Use `uuid` identifiers, `bigint` monotonic versions and milliseconds, `bytea` constrained to 32 bytes for binary SHA-256, and `numeric(26,12)` for nonnegative money. Statuses are bounded `text` with explicit CHECK constraints. All columns below are required unless marked nullable. UUIDs and timestamps come from the server. JSON fields are bounded objects with a versioned application schema. Counts are nonnegative, sequence and revision numbers start at 1 unless stated otherwise. Every FK has a supporting index unless a listed PK or unique index already supports its leading columns. [PostgreSQL constraints](https://www.postgresql.org/docs/16/ddl-constraints.html)

`P` means `(owner_user_id uuid, project_id uuid)`. `S` means `P plus run_id uuid`, in that order. Each run child repeats `S` and has a composite FK to the run. References among run children use the whole `S` plus the referenced identifier. No child row can join to another run through a globally valid UUID. Use `ON DELETE CASCADE` for the scope roots and run-child ownership FKs so existing deletion of a user or project cannot be blocked. Internal graph link FKs cascade with their owning children. Ordinary roles cannot delete runtime rows or change their scope.

Existing `projects.id` and `users.id` are single-column UUID keys. `projects.owner_id` is the current ownership authority. Existing projects lack a composite owner–project key. A checked repository command and a new-table insert trigger validate `projects.owner_id = owner_user_id` while holding a project-row share lock. Worker operations recheck the live owner and active account. If ownership ever changes, prior run and grant scopes are denied. Owner IDs on prior rows do not change. This design assumes no new columns on existing tables. [Existing project model](../../backend/app/models/project.py) · [Access checks](../../backend/app/core/dependencies.py)

`research_documents` has a scoped original PDF hash and indexed readiness. `research_chunks` has a UUID, document ID, project ID, page and chunk position. Save document and chunk IDs as immutable evidence provenance. They are logical references, deliberately free of FKs to mutable live document and chunk rows, so deletion and re-indexing can proceed. Check those live rows on admission and every authorized evidence read. There are no changes to the current vector column or index policy. The existing `ai_usage_events.request_id` is the usage ledger key. Its `user_id` is matched to the attempt's owner before linkage. [Research models](../../backend/app/models/research.py) · [Usage model](../../backend/app/models/ai_usage.py)

## 1. `research_run`

| Fields | Types and meaning |
| --- | --- |
| `run_id`, `P` | `uuid` PK and owner/project FKs, both cascading. `UNIQUE(S)` and `UNIQUE(P, create_key)`. |
| `create_key`, `create_hash`, `origin_session_id` | `varchar(128)`, digest, `uuid`. Session ID is an audit identifier and a live auth lookup, without a FK. It never stores an access or refresh credential. |
| `objective`, `source_selection`, `discovery_requested` | Nullable `varchar(1200)` objective subject to content purge, `jsonb` typed selection in input snapshot, `boolean`. New rows require objective. Selection has bounded document IDs and selection mode. |
| `state`, `state_version`, `event_seq`, `phase_revision` | Required bounded `text` with the run-state CHECK below, version and sequence `bigint` default 0, phase revision `integer` default 1. |
| `result_kind`, `terminal_reason` | Nullable `text`. Completed runs require `complete`, `partial` or `conflicting`. Every terminal result has a finite reason code. |
| `graph_version`, `policy_version`, `limits`, `policy_digest` | `varchar(48)` twice, bounded `jsonb` with validated immutable caps, digest. Limits define tokens and optional estimated cost, provider calls, steps, concurrency, hold duration and scope controls. |
| `plan_revision`, `plan_digest`, `scope_digest`, `projection_epoch` | `integer` default 0, nullable digests twice, nullable positive `bigint`. Accepted plan and effective scope bind the current immutable plan artifact. |
| `pending_kind`, `pending_digest`, `resume_to`, `hold_until` | Nullable `text`, digest, run state and timestamp. `awaiting_scope_approval` binds a scope challenge and `running` as its approved target. `awaiting_continuation` binds a safe-skip challenge and one stored target among `planning`, `running`, `critic_review`, or `synthesizing`. |
| `created_at`, `updated_at`, `expires_at`, `active_limit_ms`, `active_elapsed_ms`, `active_since_at` | Timestamps, positive and nonnegative `bigint`, nullable timestamp. Active work includes ready queue time and recovery. Hold states, `cancel_requested`, and terminal states have no active segment. The absolute run deadline persists through holds. |
| `ready_at`, `lease_owner`, `lease_until`, `fence` | Nullable scheduling timestamp, nullable worker-registration `uuid`, nullable timestamp and `bigint` default 0. Worker UUID represents a process instance assigned by service identity, without a user FK. |
| `cancel_requested_at`, `terminal_at`, `content_purged_at` | Three nullable timestamps. Terminal time is carried by terminal states only. |

The proposed `research_run.state` CHECK follows the [canonical run-state enum](research-agent-state-vocabulary.md#canonical-run-state-enum).

```sql
CHECK (state IN (
    'queued', 'planning', 'awaiting_scope_approval', 'running', 'critic_review',
    'revision_pending', 'awaiting_continuation', 'synthesizing', 'rendering',
    'cancel_requested', 'completed', 'abstained', 'failed', 'cancelled', 'expired'
))
```

CHECKs enforce objective-or-purged, `expires_at > created_at`, paired lease fields, bounded active budget inputs, complete hold fields exclusive to `awaiting_scope_approval` and `awaiting_continuation`, and terminal state/result consistency. `cancel_requested` has a cancellation timestamp and no lease or terminal timestamp. Only `completed` carries a result kind. Mutations use serialized state transitions and fence checks. Index `(P, created_at DESC, run_id DESC)`, partial `(ready_at, lease_until, run_id)` over schedulable execution states, `(expires_at, run_id)` over the same states plus both holds, and `(hold_until, run_id)` when a hold exists. The cancellation sweeper handles `cancel_requested`. A terminal row cannot be reopened. Retain per common policy below. [Transition predicates](research-agent-state-machine.md)

## 2. `research_step`

| Fields | Types and meaning |
| --- | --- |
| `step_id`, `S` | `uuid` PK, run FK and `UNIQUE(S, step_id)`. |
| `phase_revision`, `role`, `subtask_key`, `input_digest`, `contract_version` | Positive `integer`, bounded `text`, `varchar(96)`, digest, `varchar(48)`. Unique `(S, phase_revision, role, subtask_key, input_digest)`. Roles are planner, discovery, retrieval, analyst, critic, synthesis and renderer. |
| `execution_kind`, `prerequisite_ids`, `state` | `text` (local, discovery, embedding or generation), bounded `uuid[]`, and state enum. Validate same-run IDs, distinct prerequisites and acyclicity at graph admission. The array is immutable after admission. |
| `attempt_no`, `local_retry_count`, `next_eligible_at`, `terminal_code` | Two `integer` defaults 0, nullable timestamp, nullable code. A ready step has a next eligible time. |
| `created_at`, `finished_at` | Timestamp and nullable timestamp. |

The required step-state CHECK permits exactly `blocked`, `ready`, `running`, `succeeded`, `skipped`, `failed`, `ambiguous`. The last four are terminal for that step. Status updates serialize through its run and a current attempt. Index `(S, state, next_eligible_at, step_id)`. Persist hashes and references here rather than prompt or completion text. Retain with the run.

## 3. `research_step_attempt`

| Fields | Types and meaning |
| --- | --- |
| `attempt_id`, `S`, `step_id`, `attempt_no` | UUID PK, scoped step FK, positive `integer`. Unique `(S, attempt_id)`, `(S, step_id, attempt_no)`. |
| `worker_instance_id`, `run_fence`, `call_kind`, `status` | UUID, `bigint`, `text` (local, discovery, embedding, generation), and status enum. |
| `gateway_request_id`, `ledger_request_id`, `provider_receipt_ref` | Nullable reserved UUID, nullable UUID FK to `ai_usage_events.request_id ON DELETE SET NULL`, nullable bounded opaque provider correlation string. Unique partial indexes for non-null gateway and ledger IDs. Ledger ID is for generation only and equals its gateway ID. |
| `created_at`, `dispatch_intent_at`, `finished_at`, `last_reconciled_at`, `failure_code` | Timestamp, three nullable timestamps, nullable sanitized code. |

The required attempt-status CHECK permits exactly `reserved`, `dispatched`, `succeeded`, `local_failure`, `provider_failed`, `abandoned`, `ambiguous`. Embedding and generation require a reserved gateway ID. Dispatched, provider-failed and ambiguous attempts require an intent timestamp. Local steps need no provider receipt. One in-progress attempt per step via partial unique `(S, step_id)` for `reserved` and `dispatched`. Protect assigned fence and attempt number from edits. Completion, ledger linkage, and reconciliation metadata may advance under their dedicated authorization. A terminal work outcome is immutable even if accounting is later reconciled. Index `(S, status, dispatch_intent_at)` and unresolved cases by `(status, last_reconciled_at)`. Retain with the ledger linkage and run.

## 4. `research_run_event`

| Fields | Types and meaning |
| --- | --- |
| `S`, `seq` | Composite PK `(S, seq)`, `bigint > 0`; run FK. Allocate under the run lock. |
| `event_type`, `from_state`, `to_state`, `state_version` | Bounded `text`, nullable from-state for creation, required to-state and `bigint`. Both state columns use the run-state CHECK, with NULL allowed for `from_state` only on `RUN_CREATED`. Non-transition events have identical states. |
| `actor_kind`, `actor_id`, `event_key`, `command`, `command_key`, `command_hash` | `text` human, worker, timer or accounting, nullable principal UUID, required unique-per-run `varchar(160)` event key, and nullable command fields `varchar(48)`, `varchar(128)`, digest. Commands require an actor and all three command fields. |
| `response_code`, `response_version`, `metadata`, `created_at` | Nullable `smallint` and `bigint` for a command receipt, bounded sanitized `jsonb`, timestamp. Store IDs and reason codes rather than raw content. |

Unique `(S, event_key)` and partial unique `(S, actor_id, command, command_key)` on commands. CHECK all command/response fields are null together or present together. Append-only outside retention. Cursor index is the PK. State changes and corresponding events share one transaction. Keep event receipts through the run's maximum retry and metadata windows.

## 5. `research_evidence_ref`

| Fields | Types and meaning |
| --- | --- |
| `evidence_id`, `S`, `admitted_by_step_id`, `grant_id` | UUID PK, scoped step FK, `UNIQUE(S, evidence_id)`. Grant UUID and `P` reference historical `research_source_grant(P, grant_id)` with `ON DELETE NO ACTION DEFERRABLE INITIALLY DEFERRED`. This allows a project cascade while preventing independent deletion of grants still referenced at commit. |
| `source_id`, `source_revision`, `document_id`, `document_sha256`, `chunk_id`, `chunk_digest` | `varchar(96)`, positive `integer`, UUID, digest, UUID, digest. Copied from the verified binding and live row, then immutable. |
| `physical_page`, `chunk_position`, `span_start`, `span_end`, `normalizer_version`, `evidence_hash` | Four `integer` values, `varchar(32)`, digest. Page starts at 1. Positions and offsets are zero-based. Span end is exclusive. |
| `observed_epoch`, `approval_event_hash`, `rights_digest`, `admitted_at` | Positive `bigint`, two digests, timestamp. Epoch is audit context and the grant binds the exact version. |
| `invalidated_at`, `invalidation_code` | Nullable timestamp/code pair. |

Unique `(S, evidence_hash)`; the hash covers scope, version, chunk content, page, span, normalizer and rights. CHECK positive page, nonnegative position/offsets, increasing nonempty span, paired invalidation fields. Resolve excerpt from a live authorized chunk at read time. Index `(P, document_id, document_sha256, chunk_id)`, `(P, source_id, source_revision)`, and `(P, grant_id)`. Immutable proof with one-way invalidation metadata. Evidence metadata follows run retention and receives no special right to retain excerpts after revocation.

## 6. `research_claim`

| Fields | Types and meaning |
| --- | --- |
| `claim_id`, `S`, `created_by_step_id`, `claim_key`, `revision` | UUID PK, scoped step FK, `varchar(96)`, positive `integer`. Unique `(S, claim_id)` and `(S, claim_key, revision)`. |
| `claim_text`, `qualifiers`, `claim_digest` | Nullable bounded `text` and nullable bounded `jsonb` for purge, digest. New revision requires both content fields. |
| `verdict`, `verdict_code`, `created_at`, `invalidated_at`, `purged_at` | Bounded `text` (proposed, supported, partial, disputed, unsupported), code, timestamp, nullable timestamp twice. |

Content and verdict freeze at insertion. A critic or revision creates a new claim row with the same stable key and higher revision, with its own complete edges. A run may move older claims out of its report without editing them. Record invalidation once and purge both sensitive fields together. Index `(S, claim_key, revision DESC)` and `(S, verdict)`. Egress uses current eligible revisions only.

## 7. `research_claim_evidence`

| Fields | Types and meaning |
| --- | --- |
| `S`, `claim_id`, `evidence_id`, `relation` | Composite PK over all four, scoped FKs to claim and evidence. Relation is `supports`, `contradicts` or `context`. |
| `created_at` | Timestamp. |

Append once per edge. Index both `(S, evidence_id, claim_id)` and the leading claim index in the PK. Require supported factual claims to have a current supporting edge before publication. Conflicting findings carry opposing qualified claims with their respective support. Preserve dependency metadata for invalidation while the run is retained.

## 8. `research_artifact`

| Fields | Types and meaning |
| --- | --- |
| `artifact_id`, `S`, `produced_by_step_id`, `kind`, `revision` | UUID PK, scoped step FK, `text` (plan, step_result or report), positive `integer`. Unique `(S, artifact_id)` and `(S, produced_by_step_id, kind, revision)`. Partial unique `(S, kind, revision)` for plan and report. A report revision equals its phase revision. |
| `status`, `body_json`, `body_digest`, `schema_version`, `projection_epoch` | `text`, nullable bounded JSON for allowed typed content or purge, digest, `varchar(48)`, nullable positive `bigint`. |
| `created_at`, `ready_at`, `published_at`, `invalidated_at`, `restriction_code`, `content_purged_at` | One required timestamp and five nullable fields, with restriction code a bounded text code. |

`draft`, `ready`, `published`, `stale`, `restricted`. Ready means private project preview after the atomic render commit. Published means explicitly exported to its authorized owner. Maintain monotonic visibility and record provenance restriction even after payload purge. CHECK timestamps for each status, ready and published required for published, and invalidation timestamp and code for stale/restricted. `body_json` can be null only after recorded purge. Index `(S, kind, revision DESC)`. Immutable typed payload/digest after inserting a version except retention purge. Visibility and restriction timestamps can advance. Raw model output is excluded.

## 9. `research_approval_receipt`

| Fields | Types and meaning |
| --- | --- |
| `receipt_id`, `S`, `origin`, `actor_user_id` | UUID PK, run FK plus `UNIQUE(S, receipt_id)`, bounded `text` origin fixed to `authenticated_owner`, actor UUID. Actor equals current run owner at recording. |
| `kind`, `decision`, `challenge_digest`, `approved_scope_digest`, `run_version` | `text` kind `scope` or `safe_continuation`; enum decision; digest; nullable effective-scope digest, `bigint` pre-transition run version. |
| `event_seq`, `policy_version`, `created_at` | FK `(S, event_seq)` to the command event, `varchar(48)`, timestamp. |

Scope receipts allow `approve` or `reject`. Continuation permits only `continue_without_step`. Approved scope requires an effective-scope digest. Unique `(S, kind, challenge_digest, run_version)` and `(S, event_seq)`. Append-only and minimized. Created by authenticated command handling only. It does not store signed authority for approving any source or question. Retain as policy metadata.

## 10. `research_run_reservation`

| Fields | Types and meaning |
| --- | --- |
| `reservation_id`, `S`, `attempt_id`, `status` | UUID PK, scoped attempt FK, `text` state. Unique `(S, attempt_id)`. |
| `held_calls`, `held_input_tokens`, `held_output_tokens`, `held_reasoning_tokens`, `held_cost`, `pricing_revision` | Nonnegative `bigint) call and token ceilings, nullable money and nullable `varchar(60)`. Currency fixed to USD for the initial policy. |
| `observed_calls`, `observed_input_tokens`, `observed_output_tokens`, `observed_reasoning_tokens`, `observed_total_tokens`, `observed_estimated_cost` | Nullable nonnegative `bigint` values and nullable money. Final estimates come from the Gateway ledger or an explicitly supported equivalent receipt. |
| `created_at`, `settled_at`, `settlement_code` | Timestamp, nullable timestamp and nullable bounded code. |

States are `held`, `settled`, `released`, `in_doubt`. `released` is proven no dispatch. `in_doubt` retains its held amounts for admission and exposes unknown observations. `settled` may retain null usage or price fields. Reconcile in place with evidence and append an event. CHECK nonnegative amounts and a pricing revision for a known held or estimated cost. Index `(S, status)` and partial `(status, created_at)` for unsettled reservations. Lock the run before admission, settlement and aggregate calculation. Keep settlement audit until the run metadata expires. [Accounting protocol](research-agent-gateway-accounting.md)

## Supporting relationships

These three tables allow direct database joins for eligibility and invalidation without editing the existing journal or library schema.

| Table | Fields, keys, and integrity | Ownership, mutability, retention and indexes |
| --- | --- | --- |
| `research_projection_head` | PK `P`, FKs to users/projects as for run. `epoch bigint`, `manifest_version varchar(48)`, `manifest_digest digest`, nullable `predecessor_digest` for the initial epoch, `trust_root_digest digest`, `journal_head_digest digest`, `journal_head_seq bigint`, `published_at`, `valid_until`, `status text` (active or suspended). CHECK positive epoch, nonnegative sequence, predecessor required after first epoch, and ordered times. | Restricted governance writer only. Monotonic epoch increases on every publish, including suspension. Worker and user service read only. Index `(valid_until, project_id)` for sweep. Keep while project exists. |
| `research_source_grant` | `grant_id uuid` PK, `P` FK to the projection head with cascade, `UNIQUE(P, grant_id)`. `epoch bigint`, `source_id varchar(96)`, `source_revision integer`, `document_id uuid`, `document_sha256 digest`, nullable `approval_event_hash digest`, `approval_decision text` (approved, rejected, pending or needs_revision), nullable `approval_at`, `is_real boolean`, sorted `permitted_uses text[]`, `rights_digest digest`, `binding_digest digest`, `disposition text` (active, held or revoked), `valid_from`, `valid_until`. Unique `(P, epoch, source_id, source_revision, document_id)` and active binding unique `(P, epoch, document_id)` where active. CHECK positive epoch/revision, ordered validity, and active implies approved real with a decision hash, approval timestamp and nonempty allowlist. | Immutable once installed. Fresh reads join epoch to current head. Restrict writes to the projection importer. Index `(P, epoch, document_id, document_sha256)` and `(P, source_id, source_revision, document_id)`. Purge old grants after dependent run metadata expires. The bound document is a logical reference to live bytes. |
| `research_artifact_claim` | Composite PK `(S, artifact_id, claim_id)`, scoped FKs to the artifact and claim. `created_at timestamptz`. | Append-only on commit with its report. Reverse index `(S, claim_id, artifact_id)` supports invalidation. Keep dependencies with their artifacts. |

## Operations and retention

Database roles separate authenticated command handling, worker execution, governance projection import, and retention. Runtime workers cannot write projection or human command receipts. Enforce run-child scope, state checks and nonnegative values in the database. Enforce clock gates, row ownership, state-dependent predicates spanning tables and permitted transitions through the serialized transaction protocol and integration tests. Put lock order and least-privilege grants in the proposed migration review. [Worker protocol](research-agent-worker-recovery.md)

Proposed pilot retention is 30 days after termination for objectives, claims and report or step payloads, and 90 days for run metadata, events, approval challenge receipts and usage linkage. Purge clocks are never later than shorter rights or account-deletion obligations. Rights revocation denies access immediately. Scrub relevant retained payloads through a privileged purge and leave scoped tombstones, hashes and sanitized event codes where allowed. Unsettled accounting older than the run window remains in the existing Gateway ledger under its own policy. Extending metadata retention requires an approved policy. Legal holds may preserve lawful audit metadata, with export still subject to current rights. Existing source PDFs, embeddings and account records keep their current retention rules.
