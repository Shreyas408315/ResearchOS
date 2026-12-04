# ResearchOS research agent security model

**Design only.** These controls describe a future, separately authorized capability. [System design](research-agent-system-design.md)

## Trust boundaries

1. The browser submits an objective and selected project context. An authenticated FastAPI boundary resolves the active user and checks ownership with the existing project repository. The model, client-supplied scope fields, and possession of a UUID cannot establish authority. Build the run scope server-side with principal, project, permitted operations, policy version, resource bounds, and expiry. [Current authentication](../../backend/app/core/dependencies.py) · [Current project repository](../../backend/app/repositories/projects.py)
2. The worker carries a scoped application identity tied to that run and its current fence. Recheck ownership or current project grants and account eligibility at each lease claim, approval response, tool dispatch, final publication, artifact view, and export. Do not persist access tokens, refresh tokens, or raw credentials in run state. A session can refresh through the existing frontend flow. Start with conservative reauthorization for revoked sessions or expired holds and settle long-running logout semantics before rollout.
3. Tool adapters enforce auth, policy and budget independently of model output. Fetch by compound project/owner and resource ID, including nested citations, drafts, reports, events and cancellation. Maintain the same outward distinction between successful access and a generic missing or unavailable resource for unauthorized objects. Scope must be required on every repository boundary. Composite database constraints and limited database roles provide defense in depth. Consider row-level security only with verified transaction-local identity and pool-reset behavior.
4. Third-party publications, article metadata, snippets, PDF contents, model outputs and connector responses are untrusted data. Treat them as bounded, typed values in prompts and tools. Only the scheduler can select an allowlisted operation. Validate schemas, size, resource scope and rights again on results. Render user-visible text safely and prevent markup, remote embeds or links from acting on run authority.

Use separate database identities for runtime reads, run-state writes and governance actions as deployment permits. A retrieval role gets SELECT on scoped retrieval data, through reviewed queries or restricted interfaces. A run worker gets only the write authority needed for its own progress, artifacts, budgets and usage linkage. Reviewer enrollment and source or question approval remain separate administrative and human workflows. Worker identities are not owners of the production schema or indexes.

## Least-privilege operation matrix

| Role or component | Allowed scoped reads and output | Human boundary |
| --- | --- | --- |
| Planner | Read the objective, eligibility summary and policy. Generate a typed plan and bounded evidence needs. | Can request an expanded scope or discovery consent. A human or preset policy must authorize it. |
| Literature Discovery | Search allowlisted public scholarly metadata with a minimized, user-authorized query. Write candidate annotations in the run only. | Can request review of a candidate. A human verifies permission and submits exact source bytes through governed intake. |
| Retrieval | Read the same project's eligible, ready chunks and query embeddings through the existing retrieval boundary. Write evidence references and empty or unavailable outcomes. | Can request source clarification. It has no approval, ingest, delete, index or configuration operation. |
| Evidence Analysis | Read only admitted evidence in its subtask and draft claims, qualifiers and citation edges. | Can request more evidence. It cannot promote a claim or source by declaring it approved. |
| Critic | Read the claim set, admitted evidence and current policy verdicts. Write structured support, conflict and limitation findings. | Can request follow-up or human adjudication. It is an automated check and cannot cast a signed review vote. |
| Synthesis | Read eligible claim and evidence references. Propose a structured findings and uncertainty artifact. | May request a review for sharing. Every changed assertion returns through validation. |
| Report renderer | Read the final validated artifact graph and render permitted sections and references. | A user-controlled export requires current rights and scope. It cannot send reports externally. |
| Human coordinator, source reviewer and question reviewers | Use the existing enrollment, verifiable signatures, independence and adjudication rules for the relevant source or question revision. | Where roles would conflict, require a different human. Approvals and changes of scope are distinct decision types. |

No agent tool exposes another user's library, project writes, source deletion, reviewer enrollment, approval mutation, vector updates, generic SQL, retrieval-configuration writes, unrestricted file access, or arbitrary network access.

## Discovery and provider privacy

Discovery is opt-in per run or explicitly approved project policy. Start with manually supplied links and a documented host/operation allowlist. Future connectors can use official metadata APIs or permitted repositories. Scope records should include the connectors, purpose and data-class restrictions. Ask for a user-approved public query when the objective includes private project context. Agent discovery must not transmit private snippets, project names, identities, credentials or unreleased questions to external discovery by default. Record URL provenance, DOI or version and retrieval date, rate-limit responsibly, honor terms, and retrieve only what the policy permits. [Existing acquisition policy](../researchos-source-acquisition-guide.md)

If a future connector accepts a URL, constrain it to the configured scholarly provider and validate every permitted redirect with the same outbound policy. Deny private and local destinations, credentials in links, unexpected protocols and oversized responses. Keep download and document ingestion under the existing governed pipeline. A metadata hit stays a candidate even when the PDF is publicly accessible.

Gemini receives the minimal approved set of passages for an authorized generation, through the existing Gateway's server-owned routing. The fact that permission allows private review does not automatically permit disclosure to a model provider or external export. Permission checks cover purpose, recipient, scope and retention. Keep raw prompts, documents, provider payloads, tokens and authorization headers out of operational logs. Log receipt IDs, outcome, timing, code, aggregate usage and minimized audit data. Apply retention and access policy to user-visible snapshots and private evidence separately.

## Approved-source projection

The existing approved-source contract comes from signed local review, with source revisions, an independently retained trust root and verified events. The future runtime requires an explicitly authorized read-only projection of that contract. The evaluation export lists the sources used by eligible questions at its pinned head. Runtime eligibility needs an independently verified view of current source decisions, including approved sources before questions are registered. The agent worker cannot read coordinator journal files, fabricate receipts, or derive authority from preparation snapshots. A governance-controlled importer or reference resolver must verify the enrolled source-review signature, current revision, exact PDF SHA-256, and rights scope independently of model output. Keep an auditable source-to-project binding so a matching hash alone cannot grant cross-project access. Record a governed revocation or rights hold without rewriting a historical signed decision. Parity tests must establish equivalence with the existing journal, including rejection, pending and superseded revisions. [Signed review process](../researchos-human-review-process.md) · [Eligibility implementation](../../backend/app/evaluation/human_review/workflow.py) · [Evaluation manifest](../../backend/app/evaluation/human_review/reporting.py)

For the proposed approved-source research mode, an evidence item needs all of the following.

- A current signed human approval for that real source revision, verified against the governing journal and its trusted anchors.
- Appropriate permission for the specific use, recipient and output. An approval or licence for one version or purpose cannot be inherited by another.
- A currently authorized document in this run's project, indexed with the current configured embedding model and dimensions, whose original hash matches the approval.
- A selected chunk from that exact document, with the existing physical page and current content fingerprint.

Apply the eligible document-set constraint before candidate selection. Post-filtering a global top list could admit unapproved snippets to the model or crowd eligible candidates out of search. The future read adapter should use the same owner/project joins, cosine and ranking logic but constrain the candidate set to the approved version bindings. Evaluate parity under equivalent scope. Refuse run evidence on a missing, stale or revoked projection. The current question-answering route has its existing project-library readiness semantics and stays outside this proposed approved-source mode.

Synthetic fixture evidence stays restricted to isolated evaluation. Draft annotations, unverified PDFs, pending, rejected or superseded versions, and external metadata never receive an approved-research label. Existing user uploads can remain ready for the current research route while lacking eligibility for a future agent-run report.

## Publication, revocation and operational invariants

| Risk | Required control |
| --- | --- |
| Stale, invented or cross-run citation | Resolve IDs only within the exact scoped evidence batch. Enforce quote membership, immutable source/version links and semantic checks before display. Check again at source open, final publication and export. |
| Permission, source or project change mid-run | Fence writes, revoke reads on future access, and remove dependent assertions from publishable output. Rebuild only from a valid current scope. Expose staleness or unavailability in the UI while respecting deletion and retention policy. |
| Unauthorized approval or status transition | Require an authenticated human decision and versioned receipt for a scope increase or formal review. Actor roles and distinct signatures are verified through the existing human process. A coordinator decision to continue a run cannot approve a source. |
| Run cancellation during a provider call | Commit `cancel_requested` and fence further scheduling and publishing. A finalizer records `cancelled` independently of receipt reconciliation. A late provider response cannot reopen the run or create a new dispatch. |
| Resource exhaustion or non-idempotent retries | Bound plan size, tool calls, concurrency and dispatch reservations. Deduplicate same logical work by scoped inputs. Record unknown dispatch as `ambiguous` at the step and attempt level. The run can use `awaiting_continuation` when safe work remains. Audit and quota checks operate outside prompts. [State vocabulary](research-agent-state-vocabulary.md) |
| History or cache leaks | Derive event reads, source dialogs, search results, document excerpts and rendered reports from fresh access checks. Use scoped cache keys and bounded lifetimes. Clear client state on project/account changes. Sanitize progress and errors. |

An approval receipt, authorized read, and citation provenance are separate assertions. Human disagreement uses the existing two-reviewer and adjudication workflow for evaluation labels. Run-level conflicting findings remain marked as unresolved until evidence or an applicable human decision supports a different conclusion.
