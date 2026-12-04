# Stage A verification

The Stage A suite passed on Windows with Python 3.13 and a fresh portable PostgreSQL 16.16 instance. Run the suite from `backend` with `$pgBin` set to the PostgreSQL binary directory. [Local setup and teardown](stage-a-local-setup.md)

```powershell
..\.venv\Scripts\python.exe -B -m stage_a.lab --pg-bin $pgBin -- --tb=short --show-capture=no
```

| Suite | Passed | What was verified |
| --- | ---: | --- |
| Reducer | 963 | All 960 state, trigger and actor combinations, plus deadline precedence, challenge and version checks, and the revision cap. |
| Database isolation | 10 | Five-table schema, UTC, distinct synthetic scopes, rejection of invalid endpoints before connecting, and isolation from application and libpq environment defaults. |
| Worker and persistence | 28 | A separate worker process, competing claims, fenced writes, recovery, command idempotency, cancellation, expiry, accounting and scope permissions. Includes all six process exits below. |
| **Total** | **1,001** | **Zero failures or skips.** |

## Crash recovery

Each case terminates a subprocess with `os._exit(79)`. The test expires the old lease within the disposable cluster, then runs a replacement under a higher fence. Calls before exit include the planner. Replacement calls count the eventual remaining synthetic workflow. For ambiguous cases, replacement makes zero calls before the owner accepts the safe skip.

| Process stopped | Old attempt after recovery | Original calls | Replacement calls | Outcome |
| --- | --- | ---: | ---: | --- |
| Before reservation | No attempt | 1 | 4 | A new attempt runs normally. |
| After reservation, before intent | `abandoned` | 1 | 4 | The reservation is released and a fresh attempt runs once. |
| After intent, before fake invocation | `ambiguous` | 1 | 3 | The old reservation remains `in_doubt`. No replay, even with zero observed calls for that attempt. |
| During fake execution | `ambiguous` | 2 | 3 | The old reservation remains `in_doubt`. The old request ID is never invoked by the replacement. |
| After response, before checkpoint | `ambiguous` | 2 | 3 | The old reservation remains `in_doubt`. The missing checkpoint does not authorize replay. |
| After checkpoint | `succeeded` | 2 | 3 | The replacement reuses the committed checkpoint and makes no call for that step. |

A separate test requests a follow-up after an analyst response is lost. The owner skips the ambiguous step. The run completes as `partial` in its first phase with five calls total, one per distinct request. A local pre-intent failure can be attempted twice. Both reservations were released and the fake was invoked zero times.

## Cancellation, deadlines and accounting

The suite verifies cancellation before and after durable intent, during an in-flight fake, and racing a checkpoint transaction. If the checkpoint wins the run lock, its event precedes cancellation. If cancellation wins, the stale checkpoint is rejected. The suite also verifies absolute and active-time expiry, both kinds of hold, and expiry observed after waiting on a row lock.

During an in-flight cancellation, the run reached `cancelled` before the provider thread returned. The one late response settled seven observed fake tokens with one accounting event and no checkpoint, new invocation or terminal state change. A known response with unknown usage retained a null token count. Estimated cost remained null.

## Boundary checks

The architecture audit passed against the 15 canonical run states. The main application, Alembic, Docker build and Compose have no Stage A entry point. A discovery probe collected zero Stage A tests without lab opt-in. The before-and-after hash of 522 existing application, configuration, evaluation and architecture files matched. No application database verification query was needed. The lab verified and removed its own temporary cluster on completion.

Direct foreign-scope reads returned no rows under PostgreSQL row-level security. Cross-project child references failed, and the worker login could neither edit scope columns nor insert a forged owner event or resume an owner hold directly. The provider-only subprocess ran with socket operations blocked and loaded neither the SQL driver nor Gemini and application modules. No real source approval, review or evaluation record was used. [Implementation boundaries and limits](stage-a-implementation.md)
