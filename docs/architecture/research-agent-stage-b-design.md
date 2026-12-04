# ResearchOS Stage B readiness and design

**Proposed · 4 December 2026.** The design is ready for review. Synthetic Stage B implementation requires separate authorization. Real-source activation also requires the governance decisions below. Stage A remains the frozen disposable prototype verified by its 1,001 tests.

## What the checkout supports

| Area | Verified by source inspection | Stage B gap |
| --- | --- | --- |
| Stage A | The reducer uses typed triggers, versions and database-observed time. The scoped store provides leases, fences, durable intent and checkpoints, and fake usage. Both holds and terminal states are exercised. | Synthetic logins and fixtures represent neither application sessions nor human approvals. The renderer emits a validation marker. The disposable tables are excluded from app Alembic. |
| Signed review | Read-only SQLite replay verifies the pinned baseline and roster data, hash chain, enrolled Ed25519 signer, role, exact decision subject and packet, revision, and archived original bytes. Manifest verification accepts independently supplied root/head pins and can replay a historical prefix. | There is no authenticated latest-head service, source-revocation event, project binding, or per-purpose runtime clearance. The existing manifest lists sources referenced by eligible questions, so an approved source with no such question can be absent. |
| Project and session | `CurrentUser` verifies the access token, active user and unexpired session. The project repository scopes by current owner. The proposed agent architecture additionally binds background execution to the initiating session ID. | Stage A cannot supply that identity. App-session rotation within an active originating session may proceed. A replacement session can inspect or cancel as current owner, and new execution needs a new run. |
| Phase 3 library | PDF upload hashes original bytes and deduplicates by project/hash. Indexing uses a processing token and publishes a complete replacement chunk set atomically, including fresh chunk UUIDs. Phase 3 stores PDF hash, physical page, chunk position and text. | The document row is the closest existing revision identity. There is no immutable index generation or persisted proof tying extracted chunks to the uploaded hash. Indexing does not rehash the file in the processing path. |
| Phase 3 retrieval | The owner-and-project scoped query ranks ready documents with the configured model and dimension. The one-shot route validates normalized quote membership and rechecks current cited IDs after completion. | Retrieval has no source-approval allowlist. Citations have no approval version, content digest or exact span. Quote membership does not establish support for a claim. The existing source-passage endpoint follows the library contract and cannot serve Stage B proof or preview. |

[Stage A implementation](stage-a-implementation.md) · [State decision](stage-a-state-vocabulary.md) · [Local setup](stage-a-local-setup.md) · [Test results](stage-a-test-results.md) · [Journal](../../backend/app/evaluation/human_review/journal.py) · [Manifest](../../backend/app/evaluation/human_review/reporting.py) · [Auth](../../backend/app/core/dependencies.py) · [Projects](../../backend/app/repositories/projects.py) · [Ingestion](../../backend/app/services/research_processing.py) · [Retrieval](../../backend/app/repositories/research.py) · [One-shot route](../../backend/app/api/v1/endpoints/research.py) · [Grounding](../../backend/app/services/research_grounding.py)

## Components and trust boundaries

~~~mermaid
flowchart LR
    subgraph G["Governance boundary"]
        J["Signed journal and original files"] -->|Read-only replay| V["Verifier"]
        H["Independent root and current-head custodian"] --> V
        R["Project-purpose rights record"] --> V
        V -->|Signed narrow projection| I["Restricted importer"]
    end
    subgraph A["Application boundary"]
        I -->|Atomic scoped epoch| P["Projection head and grants"]
        L["Existing project library and pgvector"] --> E["Evidence resolver"]
        P --> E
        U["Authenticated owner command"] --> S["Run and scope gate"]
        S --> W["Fenced worker"]
        W --> E
        E -->|Scoped typed references| C["Checkpoints and dependency graph"]
        C --> O["Live preview and export gate"]
        P --> O
        S --> O
    end
    E -->|Authorized typed request| F["Stage B fake sink"]
~~~

The verifier reads signed source decisions and original bytes. A separate custodian pins the trusted latest head. An importer may narrow eligible uses and suspend access. The worker reads the projection through typed operations and can write scoped execution records only. Owner commands authorize the exact run scope or safe skip. The journal supplies source approval in both cases. [Approval contract](research-agent-stage-b-approval-contract.md) · [Evidence contract](research-agent-stage-b-evidence-contract.md)

## Proposed application interfaces

Stage B adds internal services first. Later routes continue to use the existing agent API shapes and idempotency rules. Stage B authorization applies only to the agent flow. The Phase 3 library and one-shot endpoints keep their existing behavior and cannot substitute for a Stage B evidence, preview or export gate.

| Existing proposed interface | Stage B service requirement |
| --- | --- |
| `CreateRun` | Authenticate and scope first, then resolve explicit selection or the bounded implicit eligible set. Missing or foreign IDs use `404`, a verified empty eligible set uses `409 no_eligible_sources`, and unavailable verification uses a sanitized `503`. Pin the normalized selection digest in the creation receipt. |
| `scope-decision` and `resume` | Resolve the authenticated caller, originating session, exact run version and challenge, and fresh dependency/continuity checks before accepting the action. A repeated key rechecks current visibility and can acknowledge an old success without advancing state. Stale state or verified invalid dependencies use the existing conflict rules. |
| `EvidencePage` and `ReportPreview` | Check the current viewer and live rights before returning each permitted excerpt or full report dependency set. Return only authorized status metadata for invalid or temporarily unverifiable content. Preview remains read-only. |
| `report/export` | Check explicit authenticated owner intent, body digest, artifact revision and all live purposes. Emit after a successful delivery authorization commit with one receipt per key. Previously exported bytes cannot be replayed from stored receipts. |

[API shapes and error envelope](research-agent-api-contracts.md) · [Protected operation ordering](research-agent-stage-b-revocation-model.md)

## Reuse, persistence and migration

| Area | Proposed boundary |
| --- | --- |
| Existing storage and services | Reuse users, sessions, projects, `research_documents`, `research_chunks`, the original-file reader, journal verifier and workflow checks. Preserve Phase 3 upload, indexing, source endpoints, and one-shot retrieval. Reuse Stage A patterns in an authorized app-side implementation while leaving its disposable schema and tests intact. |
| Derived authority | Add the blueprint's `research_projection_head` and immutable `research_source_grant` in the future runtime schema. Store digests, ids, purpose restrictions and continuity markers. The future migration review adds those per-purpose markers and the chain receipt digest to the grant and index/excerpt proof digests to the evidence reference. Governance alone can import. Workers have no permission to write review data or publish projection rows. |
| Run binding | Use the run selection and immutable accepted scope/plan artifact plus scope digest. Store a bounded canonical binding list and phase revision there, with a foreign key or checked relationship to historical grants. Lookup of queued or held candidates can scan the bounded project/run set and validate the exact digest. Defer a membership table until an indexed reverse lookup is demonstrably needed. |
| Evidence and audit | Reuse the proposed `research_evidence_ref`, claim and claim-evidence links, artifact and artifact-claim links, and run events. Proofs refer to live library IDs and immutable digests. They survive deletion as metadata subject to retention. The proposed owner-command receipt carries scope or continuation consent only. |
| Future migrations | Add runtime tables and grants through a separately reviewed Alembic change. Enforce composite ownership on new tables, checked project ownership and immutable bindings, scoped unique keys, and indexes for reverse dependencies. Preserve existing document/chunk schemas and vectors. Import no candidate, Stage A fixture, historical index, or approval by default. Deploy deny-by-default, suspend the new projection to roll back, and preserve audit and prior epochs. |

[Database schema](research-agent-database-schema.md) · [Worker recovery](research-agent-worker-recovery.md) · [Gateway accounting](research-agent-gateway-accounting.md) · [API contract](research-agent-api-contracts.md)

## Implementation order and sign-off

1. **B1 · Authority adapter.** Prove replay parity, independent head continuity, provenance and purpose narrowing using synthetic journals. A historical prefix or incomplete trust path grants zero eligibility.
2. **B2 · Evidence mapping.** Prove exact bytes, page and chunk lineage and approved-set filtering before ranking. Require unchanged one-shot rankings and behavior on the baseline fixtures.
3. **B3 · Runtime checks.** Prove revocation, expiry, owner holds, leases, checkpoints and fake dispatch under both race orders. Existing phase and retry caps still apply.
4. **B4 · Egress checks.** Use synthetic private artifacts and a test delivery sink. Prove live citation and authorization gates, auditable restriction and idempotency, including fail-closed recovery. Stage C Gateway calls, Stage D staging and Stage E product/export endpoints retain independent authorization.

[Implementation roadmap](research-agent-implementation-roadmap.md) · [Test gates](research-agent-stage-b-test-plan.md) · [Threat model](research-agent-stage-b-threat-model.md) · [Revocation and lifecycle decisions](research-agent-stage-b-revocation-model.md)

Approval is still needed for the governance custodian, independent latest-head channel, publisher key and rotation policy, confirmed hold-loss transition, purpose/recipient rights policy, maximum projection freshness, revocation response target, and retention/purge limits. Index lineage replay must meet a measured latency and resource budget. A journal-level withdrawal of a signed decision without a new source revision is unsupported today. The proposed suspension disables runtime use without changing the historical decision. A native journal withdrawal would require separate governance and schema review.
