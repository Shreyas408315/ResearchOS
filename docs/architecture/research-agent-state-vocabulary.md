# Research Agent state vocabulary decision record

**Accepted for architecture documentation.** This record fixes the vocabulary for the proposed runtime. [Transition specification](research-agent-state-machine.md)

## Canonical run-state enum

```text
queued
planning
awaiting_scope_approval
running
critic_review
revision_pending
awaiting_continuation
synthesizing
rendering
cancel_requested
completed
abstained
failed
cancelled
expired
```

| Run state | Classification | Definition |
| --- | --- | --- |
| `queued` | Execution | Accepted and waiting for worker execution. |
| `planning` | Execution | The planner is creating the initial research plan. |
| `awaiting_scope_approval` | Hold | Paused for the owner's explicit decision on an exact proposed scope. |
| `running` | Execution | Approved research steps are executing. |
| `critic_review` | Execution | Findings and evidence are undergoing review. |
| `revision_pending` | Execution | A bounded revision has been requested. |
| `awaiting_continuation` | Hold | Paused for the owner's explicit decision to continue without an ambiguous step. |
| `synthesizing` | Execution | Accepted claims are being assembled into a structured result. |
| `rendering` | Execution | A private report is being validated and prepared. |
| `cancel_requested` | Execution | Cancellation is accepted and awaiting finalization. Only cancellation finalization can advance the run. |
| `completed` | Terminal | A valid private report has been committed. |
| `abstained` | Terminal | Authorized research completed without sufficient supporting evidence. |
| `failed` | Terminal | An operational, authorization, or essential dependency failure ended the run. This includes owner rejection of a required scope. |
| `cancelled` | Terminal | Cancellation has been finalized. |
| `expired` | Terminal | The hard wall-clock deadline or an applicable active-time or hold limit was reached. |

The five terminal and two hold states above are disjoint. The other eight are nonterminal execution states. `start` is the creation trigger and writes `queued` as the first persisted state. A hold pauses active-time accounting while the absolute wall-clock deadline continues. Terminal runs never return to active execution. Export of a completed report and receipt or visibility reconciliation can leave the terminal state in place.

`complete`, `partial`, and `conflicting` are result kinds under `completed`. Denial and retryability are outcomes or attributes of particular operations. Report visibility and reservation accounting have their own states. [Storage checks](research-agent-database-schema.md) · [Wire enums](research-agent-api-contracts.md)

## Step and attempt vocabularies

| Record | Exact values in order | Relationship |
| --- | --- | --- |
| Step state | `blocked`, `ready`, `running`, `succeeded`, `skipped`, `failed`, `ambiguous` | A step is scoped to a run. Dependencies can move it from blocked to ready. Admission allocates a fresh attempt and sets it running. The final four values are terminal for that step. |
| Attempt status | `reserved`, `dispatched`, `succeeded`, `local_failure`, `provider_failed`, `abandoned`, `ambiguous` | An attempt records one admission. It starts reserved, records external dispatch intent when needed, then records a terminal outcome. Terminal attempt statuses cannot reopen. |

Bounded recovery can return a running step to ready after a provably local, pre-intent failure or abandonment of its previous attempt. An ambiguous dispatched attempt stays terminal and its step stays ambiguous. Safe continuation records the owner's decision to omit that step and permits distinct remaining work. Late usage metadata settles or annotates accounting without replay or state change. [Legal step and attempt transitions](research-agent-state-machine.md#step-and-attempt-life-cycle)

## Transition completeness

| Path | Verified contract |
| --- | --- |
| Success | `start` creates `queued`, then a fenced worker advances through `planning`, `running`, `critic_review`, `synthesizing`, `rendering` and `completed`. |
| Scope consent | `planning` or `revision_pending` can enter `awaiting_scope_approval`. The owner approves the exact eligible scope to enter `running` or rejects it to reach `failed`. |
| Ambiguous operation | A provider-capable phase can enter `awaiting_continuation` only when there is a safe skip path. The owner may resume to the stored eligible phase without retrying the ambiguous step. No safe path for an essential step yields `failed`. |
| Semantic abstention and operational failure | `running` or `critic_review` can reach `abstained` on a completed, authorized evidence check. An unrecoverable execution failure yields `failed`. |
| Cancellation | A new authorized cancel from any schedulable execution state or hold enters `cancel_requested`. Finalization moves to `cancelled` before or after dispatch, without waiting for provider reconciliation. |
| Deadlines | A due limit can move a schedulable execution state or hold to `expired`. A committed `cancel_requested` wins over later expiry, and terminal states do not reopen. |
| Evidence invalidation | `running`, `critic_review`, `synthesizing`, or `rendering` can enter `revision_pending` with the shared follow-up allowance. Revised work goes to `running` within consent or waits in `awaiting_scope_approval`. |

Authorization, transaction effects, event keys, and race precedence are specified in the [transition tables](research-agent-state-machine.md). These are design checks rather than execution tests.

## Document audit

| Document | Finding and resolution |
| --- | --- |
| [System design](research-agent-system-design.md) | A shorter terminal list included `partial` and informal step labels. Replaced it with the canonical classifications and distinguished display labels from persisted states. |
| [Implementation blueprint](research-agent-implementation-blueprint.md) | Used result kinds correctly but delegated the state vocabulary implicitly. Linked the canonical decision and separated scope consent, continuation and cancellation. |
| [Database schema](research-agent-database-schema.md) | Step and attempt values were present. Added the exact 15-state run CHECK, typed related state fields, and clarified hold and cancellation constraints. |
| [State machine](research-agent-state-machine.md) | Used `start` as a pseudo-source and used “Active” without a named exclusion for cancellation finalization. Moved `start` to the trigger column. Defined the schedulable subset, all state categories, and explicit step/attempt transitions. |
| [Worker recovery](research-agent-worker-recovery.md) | Described cancellation and ambiguous holds in prose and grouped different provider outcomes together. Named the corresponding run, step and attempt values and preserved the pre-intent recovery boundary. |
| [API contracts](research-agent-api-contracts.md) | Referenced an implicit run enum and called terminal cancel conflicts “other terminal states.” Listed the exact wire enum, typed step state separately, and specified the `cancel_requested` conflict. |
| [Implementation roadmap](research-agent-implementation-roadmap.md) | Expected transitions were described generically. Tied future acceptance cases to the canonical values, hold deadlines, and the ambiguous-step skip. |
| [Conceptual workflow](research-agent-workflow.mmd) | Mixed outcome states and showed scope approval returning to planning. Uses canonical run nodes and the existing legal transitions. |
| [Gateway accounting](research-agent-gateway-accounting.md) | Grouped known provider failure with an ambiguous continuation outcome. Separated attempt status, step state, run hold and reservation status. |
| [Approval and revocation](research-agent-approval-and-revocation.md) | Described a “hold” for source rights and report restriction. Distinguished those controls from run holds and linked invalidation to the bounded run revision. |
| [Threat model](research-agent-threat-model.md) | Implicitly scoped all holds to safe skip or cancel. Named `awaiting_continuation` and its expiry exit separately. |
| [Security model](research-agent-security-model.md) | Ambiguity and cancellation were described without the persistence boundary. Identified the attempt/step statuses and the run cancellation fence. |
| [Evaluation plan](research-agent-evaluation-plan.md) | Mixed ambiguous attempts with run-level failure metrics. Split the metrics by object and distinguished cancellation acknowledgement from completion. |
| [ER diagram](research-agent-implementation-er.mmd) | Generic state columns already distinguish runs from steps and attempts. The database schema supplies their checks. No enum conflict. |

## Decisions before implementation

- Decide whether authority loss during either hold should immediately produce `failed`. The existing transition contract denies approval or continuation when authority is invalid. A held run remains eligible for its normal deadline or an authorized cancellation. This alignment adds no automatic failure edge from a hold.
- Decide whether unstarted steps in a cancelled or expired run should be explicitly recorded as `skipped` or retain their last step state with the parent run determining availability. Both choices preserve the execution fence. This alignment adds no cancellation or expiry step enum.
