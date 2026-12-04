# ResearchOS Stage A orchestration prototype

Stage A runs a synthetic research workflow against a disposable PostgreSQL cluster. Its internal Python interface can create, cancel, inspect, approve synthetic scope, or continue a scoped run. The standalone worker can execute within that one synthetic owner and project. The application has no import or entry point for this prototype.

## Components

| Component | Responsibility |
| --- | --- |
| `backend/stage_a/state.py` | Pure reducer for typed commands, actors, versions and post-lock database timestamps. |
| `backend/stage_a/store.py` | Scoped owner commands, reads, claims, heartbeat, attempt admission, durable checkpoints, recovery, deadlines and usage reconciliation. |
| `backend/stage_a/worker.py` | Standalone polling process. It claims with `FOR UPDATE SKIP LOCKED`, uses two execution slots and renews the current lease. |
| `backend/stage_a/fakes.py` | Bounded fixtures and in-memory planner, analyst, critic and synthesis. Responses are typed and deterministic. Delay, known failure, lost response and unknown usage are configurable in tests. |
| `backend/stage_a/isolation.py` and `lab.py` | Validate the disposable endpoint and server identity, provision the cluster and synthetic roles, run the isolated suite and tear down the cluster. |
| `backend/stage_a/migrations/001_orchestration.sql` | Creates `stage_a.runs`, `steps`, `attempts`, `events` and `reservations`. The disposable lab applies it directly. |

`OwnerCommands` exposes `create`, `decide_scope`, `continue_without_step` and `cancel`. `OwnerCommands` and `WorkerStore` both provide `read`, `events` and `inspect`. `WorkerStore.claim` returns a lease tied to a run, a process UUID and a fencing generation. Input is limited to synthetic fixture settings. The renderer writes a `validated` checkpoint to verify completion without producing a research report.

## Persistence and isolation

UUIDs identify runs, steps, attempts and reservations. Child foreign keys carry owner, project and run identifiers. Database-generated UTC timestamps, a monotonic run version and fence, and an ordered event sequence keep transactions traceable across worker exits. The scoped logins are bound to synthetic owner and project identifiers by PostgreSQL row-level security. The schema denies scope-column updates and guards state and event writes that require an owner. The lab's temporary admin is used for provisioning and isolated test setup.

The worker endpoint requires an explicit high-port loopback URL with a synthetic database and login, plus a matching temporary postmaster witness. The connection checks server identity before application SQL. Stage A never discovers a database through the application, Alembic, dotenv, libpq defaults or Compose. [Local setup](stage-a-local-setup.md)

## Worker and recovery

Workers poll at one second plus up to 250 ms of jitter while idle. The default lease is 30 seconds and the heartbeat runs every 10 seconds. The store locks the run before changing attempt or reservation state and checks database time after acquiring the lock. A replacement worker acquires a higher fence. A stale worker cannot change run state or publish a checkpoint.

1. Reserve an attempt and, for fake-provider work, hold tokens. The attempt and deterministic fake request ID are durable before execution.
2. Record dispatch intent in its own transaction before invoking a fake. Work with no committed intent may be reclaimed under a two-attempt cap. A run has a two-takeover recovery cap.
3. Commit the typed checkpoint, attempt outcome, accounting and event atomically. Recovery reads committed checkpoints and proceeds to the next distinct step.
4. If dispatch intent exists and the checkpoint is missing, end the attempt as `ambiguous` and keep its reservation `in_doubt`. Only the owner can resume a run when a meaningful skip is available. The original attempt and step remain ambiguous. A safe skip suppresses a synthetic follow-up that would revisit the same analyst slots.
5. A committed cancellation clears the lease and increments the fence. A timer sweep finalizes cancellation independently of the provider thread. Due deadlines take precedence after row locking. A late response can settle known token usage for an ambiguous attempt while leaving its outcome and checkpoint intact.

The default budgets are 30 minutes wall clock, five minutes active time including queue time, and up to 20 minutes per hold within the wall limit. Both holds pause the active clock. Per-run execution is limited to two concurrent steps, up to six analyst slots and one synthetic follow-up. The prototype uses fake token holds. A known response can carry unknown token usage, which remains null. All monetary costs remain null.

## Stage A limits

The fixture graph supplies all inputs. Authorization uses fixed synthetic role bindings and does not model live authority changes. `blocked` and evidence-driven invalidation are represented in the vocabulary or reducer. The fixture scheduler has no real dependency discovery, source revocation, fairness policy, or owner-wide quota. Tests advance clocks or expire leases inside the disposable database to exercise ordering without waiting for the default durations. Late usage reconciliation is best-effort if a reply arrives before a replacement has classified an expired lease's attempt as ambiguous. [Verification results](stage-a-test-results.md) · [State vocabulary decision](stage-a-state-vocabulary.md)
