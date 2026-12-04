# ResearchOS Research Agent implementation blueprint

**PASS — design specification complete. Implementation has not started.** This blueprint fixes design defaults and implementation boundaries for later approval. Phase 5 remains on hold.

## Source assessment

Reviewed the existing [system design](research-agent-system-design.md), [conceptual workflow](research-agent-workflow.mmd), [security model](research-agent-security-model.md), and [evaluation plan](research-agent-evaluation-plan.md). This blueprint refines their illustrative storage, run states, and recovery details. Use the blueprint's normative transition and API documents for implementation decisions.

- Existing authentication resolves an active user and session. Project ownership comes from the live project repository. PostgreSQL uses existing user, project and library IDs. The document and chunk models keep exact PDF hashes and physical page identities. [Auth](../../backend/app/core/dependencies.py) · [Projects](../../backend/app/repositories/projects.py) · [Library models](../../backend/app/models/research.py)
- Existing retrieval uses owner-scoped vector-only ranking with Gemini Embedding 2 and 768 dimensions. The quote checker proves references and normalized phrase membership. Human and semantic evaluation address whether the quote supports the claim. [Retrieval](../../backend/app/repositories/research.py) · [Grounding](../../backend/app/services/research_grounding.py)
- The current Gateway owns Gemini model routing, retries, fallback, and sanitized timeout behavior. Existing physical generation ledger is `ai_usage_events`. The internal embedding path returns vectors. Existing storage lacks a run, step or approval projection. [Gateway](../../backend/app/services/ai/gateway.py) · [Usage model](../../backend/app/models/ai_usage.py) · [Embedder](../../backend/app/services/research_embeddings.py)
- The existing acquisition registry and signed review journal are isolated. They justify source approval independently from project-library readiness. Verified research currently has **0 approved sources, 0 enrolled reviewers, 0 registered questions, and 0 of 150 independently approved questions**. [Journal](../../backend/app/evaluation/human_review/journal.py) · [Intake](../../backend/app/evaluation/source_acquisition.py) · [Preparation status](../researchos-pre-phase-5-preparation.md)

## Architectural decisions

| Decision | Implementation boundary |
| --- | --- |
| Bounded Python reducer and PostgreSQL queue | Poll indexed ready work with `SKIP LOCKED`. One active lease and monotonic fence per run. Scoped child transactions and a short lock order protect side effects. Revisit an outbox only if separately measured distribution or wake-up needs justify it. |
| Typed application-owned state | The canonical run enum has five terminal states, two holds and eight nonterminal execution states. `cancel_requested` permits only cancellation finalization. `completed` carries a complete, partial or conflicting result kind. Steps, attempts and receipts use their own vocabulary. [State vocabulary decision](research-agent-state-vocabulary.md) |
| External intent before execution | Persist an attempt ID and scope/budget checks, reserve correlation ID, then commit dispatch intent before model I/O. No network call inside a database transaction. No automatic replay of uncertainty. On a safe hold, the owner can continue **without** the ambiguous step. |
| Read-only approval projection | A governed verifier validates signed source decisions and trusted journal succession, binds exact SHA-256 and current approved use to the live project, and publishes an atomic monotonic grant epoch. Disposition, validity and live source checks gate every evidence operation. The worker cannot mutate source authority. |
| Revocation separate from re-indexing | Revocation removes use immediately through the live gate and restricts dependent artifacts. Reindexing may preserve rights while making affected chunk proofs stale. Reverse edges identify impacted claims and reports. Current permissions govern preview and explicit export. |
| Gateway-owned provider policy | A future internal adapter links a worker attempt to its existing usage ledger request ID without changing public API contracts. Embedding receipts and unknowns stay distinct. Per-run reservations account for possible attempts before fan-out. Unknown pricing stays nullable. |
| Deliberate delivery | `awaiting_scope_approval` and `awaiting_continuation` require distinct authenticated owner decisions bound to exact challenges. Both remain subject to the absolute deadline. A ready private report commits atomically when the run enters `completed`. Export requires an explicit owner request and fresh rights validation. |

## Normative implementation documents

| Area | Reference |
| --- | --- |
| Canonical run, step, and attempt values | [State vocabulary decision](research-agent-state-vocabulary.md) |
| PostgreSQL schema, tenant relationships and retention | [Database schema](research-agent-database-schema.md) |
| ER view, including existing library and ledger keys | [Mermaid ER diagram](research-agent-implementation-er.mmd) |
| State vocabulary, triggers, event rules and race ordering | [State machine](research-agent-state-machine.md) |
| Leasing, dispatch, checkpointing and crash recovery | [Worker protocol](research-agent-worker-recovery.md) |
| Trust anchors, exact bindings and eligibility invalidation | [Approval and revocation](research-agent-approval-and-revocation.md) |
| Provider ownership, usage, reservations and budget examples | [Gateway accounting](research-agent-gateway-accounting.md) |
| Proposed commands, reads, export and failure envelopes | [API contracts](research-agent-api-contracts.md) |
| Threats, preventive checks, detection, recovery and residual risk | [Threat model](research-agent-threat-model.md) |
| Implementation stages, rollback and test acceptance | [Roadmap and test specification](research-agent-implementation-roadmap.md) |

## Execution order for later authorization

Stage A proves the lease and reducer in a disposable lab with fake providers. Stage B binds evidence to verified authority and adds revocation. Stage C adds reservations and existing Gateway accounting. Stage D validates one controlled staging workflow with explicit scope and private reports. Stage E adds the project experience and guarded Markdown export. Each stage requires a separate go decision and retains a rollback boundary. Implementing an earlier stage does not authorize the next. [Stage gates](research-agent-implementation-roadmap.md#stage-gates)

## Resolved risks and remaining approvals

The blueprint resolves the intended authority for ownership, step recovery, stale worker writes, approval freshness, evidence invalidation, scope changes, provider retries and cost correlation. It defines failure behavior for known no-dispatch, known completion with lost output, and uncertain dispatch. These are specified invariants. Their implementation still needs verification.

| Residual risk or authorization | Required decision before use |
| --- | --- |
| Running any implementation stage | Authorize Stage A separately and confirm its disposable database and synthetic fixture boundary. Later staging or shared infrastructure needs its own authorization. |
| Trust, rights and retention administration | Approve a named governance custodian, publisher-key management and rotation policy, maximum projection freshness, revocation response SLO, permitted provider recipients and default purge windows. The proposed design already fails closed when trust, rights or freshness cannot be verified. |
| Provider exposure, outbound discovery and release | Approve deployment budget/concurrency values, trusted connector destinations and allowed corpus data classes. Approve any controlled staging provider calls separately. Verify measured cost and latency budgets and real human quality before considering activation. |
| External billing and delivery | An uncertain upstream call can be billable. Already delivered bytes cannot be recalled. Approve the user-facing disclosure and escalation handling. The proposed default keeps unknown charges visible and stops future exports upon revocation. |
| Real-world research quality | Finish independent review against the 150-question acceptance gate, then apply the paired evaluation protocol. Synthetic passes and the draft preparation corpus do not establish acceptance. [Evaluation plan](research-agent-evaluation-plan.md) |

No launch threshold, real reviewer enrollment, real approval, or production operation is authorized by this document.
