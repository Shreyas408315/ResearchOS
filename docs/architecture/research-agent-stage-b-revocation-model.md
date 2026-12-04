# Stage B revocation, invalidation and lifecycle

**Proposed.** The effective authorization check is synchronous at every protected action. A separate, repeatable sweep restricts dependent records and removes sensitive payloads under the applicable retention policy. A delayed or failed sweep never authorizes content.

## Publication and race boundary

The current journal has no revocation event or shared transaction with application PostgreSQL. Use the existing proposed governance projection to suspend or narrow runtime access. A signed source decision remains historical. An authenticated withdrawal of runtime permission, confirmed key or authority compromise, or a verified superseding source revision triggers the denial protocol. Known rights expiry is checked directly against database time. The initial coordinator must control operational latest-head publication so a rights-narrowing transition can never make a new authoritative head current while affected application projects still accept the previous rights.

1. The custodian identifies affected projects and purposes. Before publishing a rights-narrowing head, the coordinator commits denial-only grant changes or suspension for every affected project under the same locks used to admit protected operations. If the affected set cannot be established, suspend the cohort's active projections. Serialize the initial bounded cohort's project activation with this procedure so a new registration cannot miss the suspension.
2. Only after confirmed denial commits may the custodian publish the new authoritative pin. The verifier imports a fresh epoch, retaining confirmed denials and restoring only independently verified permissions. If interrupted, the last committed suspension stands. For unplanned journal artifacts or unavailable feeds, deny when currentness cannot be proved and expire projections by their bounded freshness deadline. Restoration of application state from backup starts suspended until reconciled with the independent pins. No protocol can infer an unknown withdrawal or recall content already delivered. Operating the custodian publication and trusted denial channel is a go/no-go condition for a real source.
3. Acquire locks in the blueprint order for protected operations. Lock project and live account/session, current projection head, run, step/attempt, then exact documents and chunks in stable ID order. Evaluation uses database time after lock waits. Policy publication uses project and head and never waits on a run while holding child locks. Invalidation applies per-run fencing in a subsequent scoped transaction. Same-transaction owner checks, exact dependencies and gate checks protect even before that fence is incremented.
4. Prepare bounded inputs outside the transaction, then recheck live scope, purpose, exact digests and, for workers, lease/fence/phase/deadlines in the final short transaction. Persist intent and the complete minimized input/dependency digest before sending. The Stage B fake admission consumes that intent once. Stage C needs a final admission check for every future physical send, including retries/fallback. No network I/O occurs while holding database locks. The handoff that wins the authorization commit may already be outside application control when revocation commits. A revocation that wins before final handoff results in zero sends. Discard output after revocation. Retain only permitted accounting for a finished or uncertain call.

~~~mermaid
sequenceDiagram
    participant O as Scoped operation
    participant D as Project, head and run gate
    participant G as Governance
    participant F as Fake sink
    O->>D: Final authorization using exact input digest
    alt Denial commits before authorization
        G->>D: Suspend or publish denial
        D-->>O: Denied, no send or emission
    else Authorization commits first
        D-->>O: One committed handoff
        O->>F: Submit once
        G->>D: Suspend or publish denial
        F-->>O: Late response
        O->>D: Fenced checkpoint recheck
        D-->>O: Denied, accounting only
    end
~~~

Preview and export follow the same ordering. Buffer bounded content from a validated dependency set, recheck the exact report digest and its dependencies under delivery locks, and admit response bytes only after the authorization transaction wins. Export additionally commits its receipt once. Retry of an export key reauthorizes before returning any bytes. An existing cache, saved receipt, or prior publication is never a live authorization. Use private, no-store responses. The contract stops new deliveries after effective denial. Bytes in an already authorized delivery cannot be recalled. [Existing delivery contract](research-agent-api-contracts.md#egress-and-ui)

## Impact by lifecycle boundary

| Boundary | Required behavior after denial or invalidation | Audit record |
| --- | --- | --- |
| Before run creation | Check active owner/session and exact eligible requested scope. Missing or unauthorized named resources are undisclosed. If the trusted head is unavailable, fail closed. A verified empty eligible set yields `no_eligible_sources` before queue admission. | Sanitized denied admission, scoped only after ownership verification. |
| While queued | Recheck scope, originating session and binding before first dispatch or exposing material. Confirmed essential loss fails without a provider call. Transient authority failure uses bounded pre-intent backoff within existing deadlines. | Reason, version, current epoch, zero dispatch. |
| During either hold | Validate the exact challenge and its dependencies before accepting a command or returning protected challenge material. Apply the hold decision below. | Challenge digest, source or session reason, state version and outcome. |
| Before evidence retrieval | Exclude ineligible document bindings before cosine ranking. An unavailable authoritative projection blocks the operation. Revalidate exact selected rows and spans before returning evidence. | Scope/eligibility digest, observed epoch, refusal or candidate count. |
| Before embedding or generation | Recheck all evidence inputs and operation/recipient permissions, including prompt and derived dependencies. Reject stale intents, old fences or revoked rights. Release a reservation only with proof of no dispatch. | Request/attempt identity, input digest, decision code and fence. |
| In flight | Invalidate dependent work and reject late outputs, new sends and checkpoint writes. Request cooperative stop if available. Preserve permitted usage metadata. An uncertain outcome stays `ambiguous` and `in_doubt` until resolved. | Original intent and outcome, revocation epoch, allowed receipt or uncertainty. |
| Before checkpoint/report commit | Recheck all dependencies, including uncited content used in the inputs or intermediate claims, under the current fence and locked head. Changed proof rejects the payload atomically. A single lawful changed-input revision can rebuild from surviving authorized evidence within the existing cap and consent. Essential loss with no route fails. | Rejected proof ids/digests, fence/version, bounded revision or failure. |
| Before preview | Recheck authenticated viewer, current owner, exact artifact revision and the whole transitive dependency set for `library_evidence` and `preview`. Stale, restricted or unverifiable content yields authorized status metadata only. | Audit accessible verdict without content. Read has no run transition, receipt or resource write. |
| Before export | Require current report, all preview prerequisites and `export_markdown`. Revoke-first means no report bytes, even for an already used key. Export-only denial preserves a still-lawful preview with `can_export=false`. | Denied emission or one receipt for a successful commit. Prior receipts remain. |

## Lifecycle decision A · authority loss during a hold

- **Temporary verification failure.** Keep `awaiting_scope_approval` or `awaiting_continuation`, suppress protected challenge content and deny approval/resume. Preserve the exact version and challenge, pause active time as before, and keep original wall and hold deadlines. If the same challenge and uninterrupted authority verify before expiry, allow the normal authenticated action. Bounded reads or timer reconciliation may retry verification. No worker or provider work resumes while the check is unavailable.
- **Confirmed authority loss.** Propose a narrow additional transition from either hold to `failed`, with event `RUN_FAILED` and a finite reason, such as `authorization_expired` for a lost originating session/account/project or `hold_scope_invalidated` for certified loss of an exact required binding or meaningful continuation path. An authorized internal timer/authority reconciler requires fresh confirmed evidence under the relevant locks. It invalidates the challenge and fence, closes open accounting as permitted, and records the reason. Owner commands must deny immediately even before reconciliation. No approved narrower scope or replacement session implicitly resumes an existing hold. An unrelated revoked binding leaves the challenge intact when the exact authorized dependencies and purpose markers still match.
- **Ordering.** An already committed terminal or `cancel_requested` wins. Otherwise a due deadline wins after the lock, followed by the first valid transition. A current authorized owner may still cancel using the existing path before a terminal transition. An authority outage never changes a terminal result. An old command/idempotency key cannot revive a lost challenge. Return the stored acknowledgement only where the caller still passes current authorized visibility checks and the requested action requires no new state change.

This proposes an explicit new timer edge to the existing state transition contract. It keeps all canonical Stage A state values and leaves Stage A code and behavior frozen. If this edge is declined, use the existing held-until-expiry or authorized cancellation behavior with the same denial gate until a separately reviewed transition is accepted. [Existing state machine](research-agent-state-machine.md) · [Stage A vocabulary](stage-a-state-vocabulary.md)

## Lifecycle decision B · unstarted steps after cancellation or expiry

Preserve the last persisted `blocked` or `ready` state for steps with no admitted attempt. The parent `cancel_requested`, `cancelled` or `expired` and its fence make them unschedulable. Present terminal parent context and an optional derived `unstarted_run_closed` reason. A reserved attempt with proven no intent is `abandoned`, its reservation is released and its step is `skipped` with the closure reason. A dispatched attempt with unresolved usable completion becomes `ambiguous` and keeps its `in_doubt` reservation. Committed checkpoints and original outcome events remain as historical records, subject to access restriction and purge. Record the terminal parent reason and a bounded summary of remaining work once, without fabricating a transition for each unstarted step.

## History, visibility and failure classes

Evidence and claim proofs, receipt history, transition events and report digests are immutable. Archive actual authorization observations with UUIDs, purpose, epochs, reason code, version, fence, and a bounded operation correlation key. Capture a scoped transitive dependency manifest in a bounded existing step/plan artifact or typed event metadata before handoff. It contains IDs and digests only, including uncited inputs. The content gate must deny when that manifest is missing or incomplete. Reuse claim/evidence/artifact edges for dependency traversal and invalidation, and use the manifest to prevent source text from being reintroduced through a summary, uncited claim or reused checkpoint.

Missing or changed content under otherwise current rights makes citations and dependent report versions `stale`. Confirmed rights or ownership loss makes the affected content `restricted`, which takes precedence. Temporary unavailability produces a projected unavailable/restricted status for the request without irreversibly marking a historical proof revoked. Lost purpose continuity prevents restored grants from reviving an old report. Authorized fallback work creates a new immutable proof/report version through the legal revision path or a new run. A completed run stays `completed` with its original result kind. Keep minimized audit metadata when permitted and purge sensitive content under separately approved retention/deletion obligations. Project/account deletion continues to use existing cascade semantics.

Classify outcomes as authorized semantic `abstained`, confirmed policy denial, retryable verification unavailability before intent, integrity/operational failure, or ambiguous external execution. Use typed internal causes and the existing API error envelope. For known, owned stale dependencies return conflict for mutations and status-only preview. For unavailable authority, return status-only where safe or sanitized `503`. Unauthenticated reads use `401` and foreign resources use `404`. Audit keys deduplicate by scoped operation and immutable authority version. Security logs contain no excerpts, private review details, prompt or completion text, or credentials. [Approval contract](research-agent-stage-b-approval-contract.md) · [Test plan](research-agent-stage-b-test-plan.md)
