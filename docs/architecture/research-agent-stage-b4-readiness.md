# ResearchOS Stage B4 readiness review

**Design only · 2026-12-06.** Ready for review and approval of a Markdown-first synthetic design. PDF and DOCX exports are blocked by the frozen authority contract. Production integration and external delivery require separate approval.

## What the checkout guarantees

| Existing boundary | Verified behavior and B4 gap |
| --- | --- |
| Stage A completion | The reducer accepts `RUN_COMPLETED` from `rendering` with a typed result kind and preserves terminal history. Neither a run state nor a result kind authorizes disclosure. B4 needs an independent artifact and access lifecycle. [Reducer](../../backend/stage_a/state.py) · [Transition tests](../../backend/stage_a/tests/test_state.py) |
| B3 private handoff | The fenced worker commits a single ready row per scoped run with the checkpoint and receipt digest, typed JSON body and body digest. The handoff effect and completion share a transaction. This proves internal readiness for the exact B3 body. B3 stores no export bytes, renderer identity, export consent, download ticket or external receipt. [Handoff](../../backend/stage_b3/handoff.py) · [Ready schema](../../backend/stage_b3/migrations/006_handoff.sql) · [Completion SQL](../../backend/stage_b3/migrations/003_workflow.sql) |
| B3 preview and receipts | Preview rechecks the current viewer, private artifact bytes, exact proof and live library/preview purposes before returning a transient buffer. Checkpoint receipts bind canonical claim links, B2 run/step and manifest identities, source/PDF identity and observed purposes. Receipt hashes are internal integrity witnesses from an earlier check. B3's purpose set excludes `export_markdown`, and its owner and worker gates have no export operation. [Receipt construction](../../backend/stage_b3/evidence.py) · [Preview verification](../../backend/stage_b3/handoff.py) · [B3 pins](../../backend/stage_b3/migrations/002_authority.sql) · [Gate](../../backend/stage_b3/gate.py) |
| B1 v2 | Scoped live rows attest only current grants. Purpose markers survive uninterrupted renewal and change when the exact interval breaks. B1 defines `export_markdown`, `library_evidence`, `preview` and `gemini_processing`. It has no PDF, DOCX or external delivery purpose. The active view alone does not explain why a row disappeared. [Wire contracts](../../backend/stage_b1/contracts.py) · [Authority SQL](../../backend/stage_b1/migrations/001_authority.sql) · [Continuity tests](../../backend/stage_b1/tests/test_continuity.py) |
| B2 evidence | B2 replays the bounded original and pinned recipe, checks exact PDF/page/chunk identity and requires exact evidence IDs, hashes, spans and typed claim links. Identical text in a replacement index has a different lineage. B3's ready JSON carries citation IDs, document IDs, physical pages and relations. Titles, revisions and source span text must be recovered from verified data before export. Structural validation leaves semantic support unverified. [Lineage](../../backend/stage_b2/lineage.py) · [Evidence contracts](../../backend/stage_b2/contracts.py) · [Integrity tests](../../backend/stage_b2/tests/test_integrity.py) |
| Application and browser | The app checks bearer/session identity and live project ownership. The existing router has no research-agent export endpoint. The request helper expects JSON. The research workspace presents citation links and a scoped source dialog. Future product wiring needs a scoped binary response path and accessible restricted/expired states. [Auth dependencies](../../backend/app/core/dependencies.py) · [Project repository](../../backend/app/repositories/projects.py) · [Router](../../backend/app/api/v1/router.py) · [Frontend request helper](../../frontend/src/lib/api.ts) · [Research workspace](../../frontend/src/components/ResearchWorkspace.tsx) |
| Storage and project lifecycle | The shipped storage service saves original PDFs by project/document UUID on a private local path. The Compose service mounts the document volume. The project delete endpoint commits database deletion before attempting best-effort original cleanup. The project model exposes no archive state. There is no verified export object store, B4 deletion fence, archive integration or at-rest encryption policy here. [Storage helper](../../backend/app/services/research_storage.py) · [Compose](../../docker-compose.yml) · [Project deletion](../../backend/app/api/v1/endpoints/projects.py) · [Project model](../../backend/app/models/project.py) |

The B3 lab results demonstrate private handoff, fresh preview, revocation, stale fencing and failure atomicity. Those results establish the baseline for this design. B4 has no implementation or runtime evidence yet. [B3 acceptance evidence](research-agent-stage-b3-test-results.md#acceptance-evidence)

## Information and ownership boundaries

| Boundary | Owner and authorized effect |
| --- | --- |
| Internal completed result | Stage A/B3 owns result kind, transitions, checkpoints and history. Export and deletion of derivative bytes leave those historical decisions intact where retention permits. |
| Private ready artifact | B3 owns one typed handoff body per scoped run. Its ready row can feed a separately authenticated B4 proof verifier. Its preview authorizes one private response. |
| Exportable artifact | B4 owns one immutable format-specific manifest and sealed byte version. The coordinator checks B3 and source provenance, obtains explicit export consent and publishes only under a fresh gate. The renderer can prepare a bounded private candidate without permission to publish. |
| User-authorized download | The B4 owner API admits one response under a current owner session and a fresh gate. A short-lived ticket binds the exact artifact version and scope. Object storage only serves the coordinator internally. |
| Future external delivery | A separate service would own recipient verification and one explicitly authorized transmission. B4 has no route, connector, public link, credential or queue for this operation. |

~~~mermaid
flowchart LR
    Ready["B3 private ready body and checkpoint"] --> Read["B4 scoped proof verifier"]
    B1["B1 current purposes"] --> Gate["B4 transaction gate"]
    B2["B2 current exact lineage"] --> Read
    Read --> Gate
    Owner["Authenticated owner"] --> Gate
    Gate -->|"Bounded generation admission"| Render["Offline renderer"]
    Render -->|"Sealed bytes"| Store["Private B4 storage"]
    Store -->|"Verified object identity"| Gate
    Gate -->|"Atomic publish or ticket consumption"| Ledger["B4 manifest and audit"]
    Gate -->|"Confirmed download admission"| Response["One authenticated attachment response"]
~~~

Use the existing lock order and current authoritative rows in the same disposable PostgreSQL transaction. B4 needs new scope-bound read and latch interfaces that contend with the existing B1, B2 and B3 writers. The current B3 `Gate`, `Handoff.preview` and helper-owned B1/B2 transactions cannot grant B4 access after they return. Do not grant a B4 worker existing importer or B3 mutation privileges. If an isolated role cannot obtain exact shared checks against the unchanged writers, stop at that gate and bring the contract conflict back for review. [B3 role and transaction contract](research-agent-stage-b3-readiness.md#transaction-isolation-and-lock-order) · [B3 latch SQL](../../backend/stage_b3/migrations/001_gate.sql) · [B4 lock and commit rules](research-agent-stage-b4-export-authorization.md#transaction-and-authorization-boundaries)

## Sequential implementation proposal

All stages below require separate implementation authorization. Use synthetic source, identity and storage fixtures. Preserve the frozen stages and accepted documents.

| Stage | Scope and dependencies | Likely components | Tests and acceptance | Exclusions |
| --- | --- | --- | --- | --- |
| B4.1 · Artifact manifest and verifier | Consume B3 ready metadata with B2/B1 proof identities. Define canonical bytes, version, scopes, renderer policy and digest domain. Depends on approval of the exact proof scope and digest scheme. | New `backend/stage_b4` contracts, proof verifier, isolated fixture harness and tests. | Canonical equivalence and field tamper detection, foreign scope, bad receipt/lineage and exact hash comparisons. Equivalent proof produces the same canonical digest. Changed material proof fails closed. | Renderer dependencies, publication, delivery, app or frozen contracts. |
| B4.2 · Export gates and revocation | Prove scope-limited latches with the frozen writers, then add explicit Markdown consent, fresh grant checks, durable job/version identity and commit ordering. Depends on B4.1 and purpose/API decisions. | B4-only role grants, disposable metadata SQL, consent/gate and concurrency tests. | Direct permission denials and both commit orders under actual PostgreSQL, unknown commit, task fencing and idempotent lookup. A failed gate leaves zero published versions or permissions. | Real source activation, production auth, PDF/DOCX purposes, file disclosure. |
| B4.3 · Private storage and download | Seal and verify artifacts behind storage fixtures. Add one-time scoped ticket issuance/consumption and authenticated response admission. Depends on B4.2 and storage/backups policy. | B4 storage adapter, metadata/cleanup primitives and authenticated lab harness. | Partial file, modified bytes, commit loss, ticket race/replay/expiry, before/after-revocation bytes, safe MIME and filenames. Zero bytes before confirmed admission. | Public URLs, shared links, range resume, frontend or cloud provisioning. |
| B4.4 · Rendering and citation fidelity | Render deterministic Markdown from a canonical projection. Compare visible content and citation mappings with independent readers. Prototype PDF and DOCX renderer conformance with synthetic internal fixtures only when separately approved. Depends on B4.1–B4.3, format rights and renderer policy. | B4 renderer registry, templates and conformance fixtures. Later product adapters require a separate review. | Exact edge set, title/revision/page, excerpts, uncertainty, Unicode and file-policy tests, renderer-version invalidation. No silent citation change or external references. | Actual PDF/DOCX enablement until format rights exist, real artifacts, external connections. |
| B4.5 · Retention, audit and resilience | Verify deletion fences, out-of-band purge, orphan sweep, quota and sanitized receipts and restore behavior. Depends on B4.3–B4.4 and approved operational retention. | B4 recovery/cleanup, audit policy and lab runbook. | Delete/restore races with both outcomes, scratch cleanup, missing/corrupt objects, no data leakage or authorization resurrection. | Production rollout, data migration, sharing, Phase 5. |

## Decisions and readiness

| Decision | Recommendation and impact |
| --- | --- |
| Supported formats | Approve Markdown as the only authenticated B4 format under current B1. Decide whether PDF and DOCX require same-format purposes or a separately approved scoped download purpose. Either policy requires new authority and migration review before those exports can be enabled. |
| Shared database and membership bridge | Approve a B4-only lock/access facade in the disposable lab. Verify competing B1/B2/B3 and synthetic owner/archive/delete writers. Real application membership and deletion integration remain a separate production gate. |
| API shape and consent | Approve separate generation, ticket issue and download admission with owner-only explicit intent and bounded lifetimes. The earlier proposed single-response Markdown endpoint requires a design decision to adapt or wrap the split, and the current router contains neither shape. [Earlier API proposal](research-agent-api-contracts.md#routes) |
| Storage and lifecycle | Approve a separate encrypted private storage namespace, content/temp/audit/backup retention horizons and a project deletion protocol. Agree how archive is modeled in the lab before connecting any real project lifecycle. [Storage and retention design](research-agent-stage-b4-threat-model.md#storage-and-retention) |
| Renderer and signing policy | Approve deterministic renderer/template fingerprints, pinned title fallback and quote visibility, file-size limits and allowlisted output features. Decide whether offline provenance signing has a product requirement. The initial design uses trusted internal digests. [Artifact integrity](research-agent-stage-b4-artifact-integrity.md) |

**Assessment.** Ready for design approval of the synthetic Markdown path. Implementation depends on the decisions above and proof of shared lock privileges. PDF, DOCX, production exports and external delivery remain separately gated. The five documents define expected behavior and planned evidence. [Threat model](research-agent-stage-b4-threat-model.md) · [Acceptance matrix](research-agent-stage-b4-test-matrix.md)
