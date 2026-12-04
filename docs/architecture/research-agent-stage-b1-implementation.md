# ResearchOS Stage B1 synthetic authority adapter

## Pre-implementation audit

The existing verifier opens SQLite read-only, replays ordered receipts and validates baseline hashes, actor keys and role assignments, signed subjects and packet digests, current source revisions, and original bytes. Its public result contains the final head and an event-digest-to-receipt map. A read at a saved head verifies historical state. The presented tip alone establishes neither its sequence against an independent pin nor that a newer head is absent. B1 will use the existing replay in one read-only snapshot and compare its verified tip and ancestors against a separately administered fixture custody store. It needs no journal schema or workflow changes.

The evaluation manifest starts from eligible approved questions. It can omit a valid source approval. B1 will use the replayed source history directly. Independent reviewer/project-binder identity, project rights, current-head custody, publisher verification, import and denial are outside the existing journal's responsibilities.

The journal accepts PDF and text origins, while B1 exercises only synthetic PDFs under registered fixture roots. The existing real-origin branch is exercised with fabricated material and generated identities. No fixture root, approval, registry entry, or key is trusted outside the disposable lab. Stage A has a separate database witness, credentials and schema. Phase 3 project ownership and composite document-scope patterns inform the synthetic registry without using the application database or library.

[Journal replay](../../backend/app/evaluation/human_review/journal.py) · [Workflow](../../backend/app/evaluation/human_review/workflow.py) · [Records](../../backend/app/evaluation/human_review/records.py) · [Manifest](../../backend/app/evaluation/human_review/reporting.py)

## Implemented paths

| Component | Responsibility |
| --- | --- |
| [Authority adapter](../../backend/stage_b1/authority.py) | Opens only scratch journal paths and checks the pinned root before replay. Uses the existing connection and replay primitives on one read snapshot, then checks observed sequence, exact tip and independently pinned ancestors. Typed source decisions come directly from verified source history. Historical prefix inspection returns a separate result that carries no approval. |
| [Wire contracts](../../backend/stage_b1/contracts.py) | Strict versioned records for scopes, pins, document bindings, grants, projections and denials. Canonical JSON uses sorted keys, compact ASCII and UTC microseconds. Grant and purpose arrays have a specified order. The byte round trip rejects alternate encodings, duplicate keys and whitespace. Ed25519 signs a distinct B1 domain for each envelope type. |
| [Persistence](../../backend/stage_b1/persistence.py) | Reads custody pins from an independently writable control store and validates signed projections against the journal and registered synthetic documents. Imports validate exact source IDs, revisions, file digests/sizes, decision and receipt digests, project owner and reviewer independence, rights validity and permitted purposes. Denials require the separately pinned custodian key. |
| [Runtime view](../../backend/stage_b1/runtime.py) | Gives synthetic runtime and worker accounts a scoped, read-only projection through a short read-committed transaction. The view filters by authenticated database identity, the exact current pin generation, validity and committed denials. |
| [Lab and schema](../../backend/stage_b1/lab.py) | Initializes a temporary PostgreSQL 16 cluster on a random high loopback port with SCRAM. The [sole SQL file](../../backend/stage_b1/migrations/001_authority.sql) creates custody, synthetic registry, event history and grant tables. It lives outside Alembic. |

## Trust and key boundaries

The custodian controls the latest head independently from the file presented for verification and from the publisher envelope. Its separate database login can advance a pre-registered cohort's monotonic pin generation. Import and read roles lack that privilege. Within a root, the current replay must contain the previous accepted points. An explicit successor pin binds the exact predecessor and introduces a fresh root and publisher key. A pin change immediately makes prior projections unavailable until a new import passes, even if the point stayed the same during renewal.

Synthetic reviewer identities and OpenSSH key material live only in the fixture writer's temporary directory. The fixture signs through the existing journal signing function. The publisher and custodian denial keys are independent Ed25519 keys held in fixture memory. The worker process receives one scoped database endpoint over stdin. It receives no signing key or journal path. An arbitrary test key does not confer the pinned publisher identity or the enrolled signer role. The lab assumes a trusted operating-system account and trusted privileged PostgreSQL provisioning. It does not claim filesystem isolation against arbitrary code executing under that same host identity.

The journal verifies all referenced archived originals in the existing replay contract, including historical submissions. Reviewer identity and private journal payloads remain in the verifier boundary. The registry's purpose and rights attestations represent synthetic policy inputs only. B1 imports no real source or rights authority.

## Import, denial and recovery

Replay and cryptographic verification finish before the guarded PostgreSQL transaction. The importer locks the cohort, project and latest project event in that order. It rereads independent pins and database time after lock acquisition, checks scope and rights, and requires the exact next epoch and predecessor digest. Header and grants commit together. A retry of the identical current import returns the same receipt without another event. Malformed, stale, competing or partially failed imports cannot advance authority.

The custodian-signed denial binds cohort, project, current epoch and predecessor, notice digest, effective time and a finite reason. It either suspends the project or removes specific source purposes. The command's expiry bounds its admission window. Once committed, its effect persists. Targeted denials follow the source identifier or identical bytes across a later import, and denial of the base library purpose blocks every use. A later import can publish a narrower grant or an empty projection. It cannot clear committed denial history. A duplicate notice acknowledges the original effect. A changed notice with the same digest or a new notice for a conflicting epoch fails.

## Local verification and teardown

Install the backend and B1 test dependencies into a Python 3.13 virtual environment using the [B1 test requirements](../../backend/stage_b1/requirements-test.txt). OpenSSH must be available on PATH. The Windows lab preserves the OS ProgramData variable for the native signer and strips application/provider and other lab variables. Supply an external PostgreSQL 16 binary directory. From the repository root in PowerShell, run the following.

```powershell
$pgBin = 'C:/Tools/postgresql-16/bin'
Set-Location backend
..\.venv\Scripts\python.exe -B -m stage_b1.lab --pg-bin $pgBin -- --tb=short --show-capture=no
```

The binary directory may be shared with previous local tests. Each invocation creates a new `researchos-stage-b1-<nonce>` cluster and database. It verifies path, PID, start time, port, server identity and major version. On exit it stops and removes only that scratch cluster, including temporary journals and keys. It does not load application dotenv, Compose or Stage A settings. Ordinary pytest discovery omits B1 tests unless the explicit lab runner opts in. [Test results](research-agent-stage-b1-test-results.md)

## Limits

The standalone lab does not establish real reviewer independence, rights policy, key custody, tamper-resistant backup or production failover. Custodian recovery from backup, multi-project coordination, production publication freshness and rotation remain governance decisions. B1 has no grant-restoration operation and no live evidence or egress integration. B2 through B4 are outside this implementation.
