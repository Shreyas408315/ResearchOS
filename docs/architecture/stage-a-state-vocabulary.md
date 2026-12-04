# Stage A state vocabulary decision

Stage A adopts the [accepted architecture vocabulary](research-agent-state-vocabulary.md). The implementation blueprint, schema, state machine, recovery protocol, API contract and roadmap already agree on these 15 persisted run states.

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

`start` creates `queued` and records `RUN_CREATED`. `awaiting_scope_approval` and `awaiting_continuation` are separate holds, each bound to its own challenge, run version and expiry. `cancel_requested` is nonterminal and can only advance to `cancelled`. The last five states are terminal. `completed` carries `complete`, `partial` or `conflicting` as its result kind. In Stage A, completion commits a synthetic validation checkpoint. `abstained` records completed synthetic coverage with insufficient support. Operational failure or incomplete coverage without support yields `failed`.

| Vocabulary | Exact values |
| --- | --- |
| Step state | `blocked`, `ready`, `running`, `succeeded`, `skipped`, `failed`, `ambiguous` |
| Attempt status | `reserved`, `dispatched`, `succeeded`, `local_failure`, `provider_failed`, `abandoned`, `ambiguous` |
| Reservation state | `held`, `settled`, `released`, `in_doubt` |

The existing architecture leaves two lifecycle choices open. Stage A does not add automatic hold failure on authority loss. Its roles are fixed, so it can test refusal of an unauthorized command and expiry after a hold. Upon cancellation or expiry, unstarted steps keep their recorded state. A reserved attempt with no dispatch intent is abandoned, its reservation is released, and its step is marked skipped when the run closes. These are prototype decisions. A later integration should resolve the open lifecycle choices against real authority and UI requirements.
