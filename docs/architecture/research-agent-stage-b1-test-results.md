# ResearchOS Stage B1 test results

**PASS.** The final run passed 77 tests in 104.15 seconds with zero failures or skips. The runner confirmed it stopped and removed the disposable cluster.

## Reproduction

Run from `backend` with the PostgreSQL 16 binaries in `$pgBin`. The final run uses a fresh loopback PostgreSQL 16.16 cluster. It creates generated review and publication keys, fixture-only signed SQLite journals, synthetic PDFs and three scopes, with two projects for one owner and a third scope for a different owner. [Local setup and teardown](research-agent-stage-b1-implementation.md#local-verification-and-teardown)

```powershell
$pgBin = 'C:/Tools/postgresql-16/bin'
..\.venv\Scripts\python.exe -B -m stage_b1.lab --pg-bin $pgBin -- --tb=short --show-capture=no
```

## Coverage

| Suite | Cases | Evidence |
| --- | ---: | --- |
| Signed format | 11 | Deterministic Ed25519 envelope, canonical timestamps, strict schema and canonical bytes, duplicate/source/order and purpose checks, denial-only shape. |
| Journal and authority | 20 | Read-only parity with the existing verifier, exact submission and receipt digests, approval absent from evaluation manifest, historical versus current proof, bad keys/namespace or role, tampered event or original, supersession, duplicate identities, head sequence and root checks, expiry, rollback, fork and explicit successor. A signed question vote cannot supply source approval. |
| Projection, suspension and concurrency | 37 | Verified grants and narrow rights, denied invalid signatures and source bindings, concurrent duplicate and conflicting imports, import/suspension races, rollback after a trigger fault, stale pins, revoked permission surviving failed recovery and process restart, grant expiry, role violations and independent scoped results. |
| Isolation | 9 | All nonmatching endpoints rejected before connect, application and Stage A environment excluded, five distinct privilege roles on the disposable database, UTC and seven isolated B1 tables. |
| **Total** | **77** | **All passed.** |

The concurrent duplicate import has one commit and an identical acknowledgement. Concurrent conflicting import has one commit and one epoch conflict. If denial wins the project lock, the competing same-epoch projection loses. If import wins, denial must be reissued for the new expected epoch. Once a denial commits, later imports cannot restore that permission. Fault injection after the first grant insert verified that the enclosing transaction leaves neither the head nor a partial grant set. A restarted worker read the same denial through its isolated login.

Runtime and worker roles can read only the scoped live view. Raw grant and event writes, raw authority history access, and use of the authority lock service were denied. An untrusted signing key could not produce an importable projection or authorize a source review. No test registered an evaluation question.

## Boundary checks

Ordinary test discovery leaves B1 out. Source hashes covered 292 existing application, Stage A, test, evaluation, frontend and documentation files. Stage B1's standalone tests used only their generated journal and PostgreSQL cluster. Production configuration, application data, Stage A, Phase 3, Phase 5, real approvals and provider integrations were outside the run. B2, B3 and B4 were not started.
