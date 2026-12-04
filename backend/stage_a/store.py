"""Scoped PostgreSQL commands, leases and durable work checkpoints for Stage A."""

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import timedelta
from uuid import UUID, uuid4, uuid5

from psycopg.types.json import Jsonb

from .fakes import Fixture, Reply, Role, synthetic_output
from .isolation import Endpoint, IsolationError
from .state import (
    HOLDS, SCHEDULABLE, TERMINAL, Actor, AttemptStatus, Command, Conflict, ResultKind, Run,
    State, StepState, Trigger, deadline_due, reduce,
)

SCOPE = "owner_id=%s AND project_id=%s AND run_id=%s"
LIVE_ATTEMPTS = ("reserved", "dispatched")
HELD_TOKENS = 20


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def clock(conn):
    # Separate statement after locking the run row to avoid a pre-wait timestamp.
    return conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]


def snapshot(row):
    return Run(State(row["state"]), row["version"], row["expires_at"], row["active_limit_ms"],
               row["active_since"], row["elapsed_ms"], row["phase"], row["hold_until"], row["challenge"],
               State(row["resume_to"]) if row["resume_to"] else None,
               ResultKind(row["result_kind"]) if row["result_kind"] else None, row["reason"])


@dataclass(frozen=True)
class Lease:
    run_id: UUID
    worker_id: UUID
    fence: int


@dataclass(frozen=True)
class Work:
    run_id: UUID
    step_id: UUID
    attempt_id: UUID
    gateway_id: UUID | None
    role: Role
    subtask: int
    phase: int
    fixture: Fixture


class ScopedStore:
    def __init__(self, endpoint: Endpoint):
        self.endpoint = endpoint
        self.scope = endpoint.scope

    def _keys(self, run_id):
        return (*self.scope.keys, run_id)

    def _get(self, conn, run_id, *, lock=False):
        row = conn.execute("SELECT * FROM stage_a.runs WHERE " + SCOPE + (" FOR UPDATE" if lock else ""),
                           self._keys(run_id)).fetchone()
        if row is None:
            raise Conflict("run_not_found")
        return row

    def read(self, run_id):
        with self.endpoint.connect() as conn:
            return self._get(conn, run_id)

    def inspect(self, run_id):
        with self.endpoint.connect() as conn:
            self._get(conn, run_id, lock=True)
            items = {}
            for table, ordering in (("steps", "phase, role, subtask"), ("attempts", "reserved_at, attempt_id"),
                                    ("reservations", "reservation_id"), ("events", "seq")):
                items[table] = conn.execute(f"SELECT * FROM stage_a.{table} WHERE {SCOPE} ORDER BY {ordering}",
                                            self._keys(run_id)).fetchall()
            return items

    def events(self, run_id):
        with self.endpoint.connect() as conn:
            self._get(conn, run_id)
            return conn.execute("SELECT * FROM stage_a.events WHERE " + SCOPE + " ORDER BY seq",
                                self._keys(run_id)).fetchall()

    def _event(self, conn, run_id, actor, event, key, now, detail=None, command_hash=None):
        row = conn.execute("UPDATE stage_a.runs SET event_seq=event_seq+1 WHERE " + SCOPE +
                           " RETURNING event_seq, version, state", self._keys(run_id)).fetchone()
        conn.execute("""INSERT INTO stage_a.events
                        (owner_id, project_id, run_id, seq, version, actor, event, event_key,
                         command_hash, state, recorded_at, detail)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                     (*self._keys(run_id), row["event_seq"], row["version"], actor, event, key,
                      command_hash, row["state"], now, Jsonb(detail or {})))
        return dict(run_id=run_id, state=row["state"], version=row["version"], seq=row["event_seq"])

    def _apply(self, conn, row, command, actor, now, *, key=None, command_hash=None):
        decision = reduce(snapshot(row), command, actor, now)
        run = decision.run
        release = run.state in TERMINAL | HOLDS | {State.CANCEL_REQUESTED}
        conn.execute("""UPDATE stage_a.runs SET state=%s, version=%s, phase=%s, result_kind=%s, reason=%s,
                        active_since=%s, elapsed_ms=%s, hold_until=%s, challenge=%s, resume_to=%s,
                        lease_owner=CASE WHEN %s THEN NULL ELSE lease_owner END,
                        lease_until=CASE WHEN %s THEN NULL ELSE lease_until END, fence=fence+%s,
                        cancel_requested_at=COALESCE(cancel_requested_at,%s)
                        WHERE """ + SCOPE,
                     (run.state, run.version, run.phase, run.result, run.reason, run.active_since,
                      run.elapsed_ms, run.hold_until, run.challenge, run.resume_to, release, release,
                      int(release), now if run.state == State.CANCEL_REQUESTED else None,
                      *self._keys(row["run_id"])))
        return self._event(conn, row["run_id"], decision.actor, decision.event, key or f"state:{run.version}",
                           now, {"reason": run.reason} if run.reason else None, command_hash)


class OwnerCommands(ScopedStore):
    def __init__(self, endpoint):
        super().__init__(endpoint)
        if endpoint.role != "owner":
            raise IsolationError("Owner commands require a synthetic owner login")

    def create(self, key: str, fixture: Fixture) -> UUID:
        if type(fixture) is not Fixture or not 1 <= len(key) <= 128:
            raise ValueError("Invalid synthetic create command")
        body = asdict(fixture)
        fingerprint = digest(body)
        run_id = uuid4()
        with self.endpoint.connect() as conn:
            now = clock(conn)
            new = reduce(Run(None, 0, now + timedelta(milliseconds=fixture.wall_ms), fixture.active_ms),
                         Command(Trigger.START, 0), Actor.OWNER, now).run
            inserted = conn.execute("""
                INSERT INTO stage_a.runs
                  (owner_id, project_id, run_id, create_key, create_hash, fixture, state, version,
                   created_at, expires_at, active_since, active_limit_ms, token_budget)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (owner_id, project_id, create_key) DO NOTHING RETURNING run_id
            """, (*self._keys(run_id), key, fingerprint, Jsonb(body), new.state, new.version, now,
                  new.expires_at, now, new.active_limit_ms, fixture.token_budget)).fetchone()
            if inserted:
                self._event(conn, run_id, Actor.OWNER, Trigger.START, "create", now)
                return run_id
            old = conn.execute("""SELECT run_id, create_hash FROM stage_a.runs
                                  WHERE owner_id=%s AND project_id=%s AND create_key=%s""",
                               (*self.scope.keys, key)).fetchone()
            if old["create_hash"] != fingerprint:
                raise Conflict("create_key_conflict")
            return old["run_id"]

    def _command(self, run_id, key, command):
        if not 1 <= len(key) <= 128:
            raise ValueError("Invalid command key")
        with self.endpoint.connect() as conn:
            row = self._get(conn, run_id, lock=True)
            event_key = f"command:{command.trigger}:{key}"
            fingerprint = digest([command.trigger, command.challenge])
            prior = conn.execute("SELECT * FROM stage_a.events WHERE " + SCOPE + " AND event_key=%s",
                                 (*self._keys(run_id), event_key)).fetchone()
            if prior:
                if prior["command_hash"] != fingerprint:
                    raise Conflict("command_key_conflict")
                return dict(run_id=run_id, state=prior["state"], version=prior["version"], seq=prior["seq"])
            now = clock(conn)
            ack = self._apply(conn, row, command, Actor.OWNER, now, key=event_key, command_hash=fingerprint)
            if command.trigger == Trigger.CONTINUE and ack["state"] != State.EXPIRED:
                conn.execute("""UPDATE stage_a.runs SET skip_ids=skip_ids || ARRAY(
                    SELECT step_id FROM stage_a.steps WHERE """ + SCOPE + """ AND state='ambiguous'
                    AND phase=%s AND NOT step_id=ANY(skip_ids))
                    WHERE """ + SCOPE, (*self._keys(run_id), row["phase"], *self._keys(run_id)))
            return ack

    def cancel(self, run_id, *, expected, key):
        return self._command(run_id, key, Command(Trigger.CANCEL, expected))

    def decide_scope(self, run_id, *, expected, key, challenge, approve: bool):
        if type(approve) is not bool:
            raise ValueError("Expected a scope decision")
        trigger = Trigger.SCOPE_APPROVE if approve else Trigger.SCOPE_REJECT
        return self._command(run_id, key, Command(trigger, expected, challenge=challenge))

    def continue_without_step(self, run_id, *, expected, key, challenge):
        return self._command(run_id, key, Command(Trigger.CONTINUE, expected, challenge=challenge))


class WorkerStore(ScopedStore):
    def __init__(self, endpoint, *, lease_ms=30_000):
        super().__init__(endpoint)
        if endpoint.role != "worker" or not 0 < lease_ms <= 30_000:
            raise IsolationError("A scoped worker login and bounded lease are required")
        self.lease_ms = lease_ms

    def claim(self, worker_id: UUID):
        with self.endpoint.connect() as conn:
            row = conn.execute("""
                SELECT * FROM stage_a.runs
                WHERE owner_id=%s AND project_id=%s AND state=ANY(%s)
                  AND (lease_until IS NULL OR lease_until <= clock_timestamp())
                ORDER BY created_at, run_id LIMIT 1 FOR UPDATE SKIP LOCKED
            """, (*self.scope.keys, list(sorted(SCHEDULABLE)))).fetchone()
            if row is None:
                return None
            now = clock(conn)
            if row["lease_until"] and row["lease_until"] > now:
                return None
            if deadline_due(snapshot(row), now):
                self._close(conn, row, now, Trigger.EXPIRE)
                return None
            reclaim = row["lease_owner"] is not None
            if reclaim and row["recoveries"] >= 2:
                self._close(conn, row, now, Trigger.FAIL, "recovery_limit")
                return None
            fence = row["fence"] + 1
            conn.execute("""UPDATE stage_a.runs SET lease_owner=%s, lease_until=%s, fence=%s,
                           recoveries=recoveries+%s WHERE """ + SCOPE,
                         (worker_id, now + timedelta(milliseconds=self.lease_ms), fence, int(reclaim),
                          *self._keys(row["run_id"])))
            self._event(conn, row["run_id"], Actor.WORKER, "LEASE_CLAIMED", f"lease:{fence}", now,
                        {"fence": fence, "recovered": reclaim})
            return Lease(row["run_id"], worker_id, fence)

    def _locked_lease(self, conn, lease):
        row = self._get(conn, lease.run_id, lock=True)
        now = clock(conn)
        if (row["lease_owner"] != lease.worker_id or row["fence"] != lease.fence or row["lease_until"] is None
                or row["lease_until"] <= now or State(row["state"]) not in SCHEDULABLE):
            raise Conflict("stale_lease")
        if deadline_due(snapshot(row), now):
            raise Conflict("deadline_due")
        return row, now

    def heartbeat(self, lease):
        with self.endpoint.connect() as conn:
            _, now = self._locked_lease(conn, lease)
            conn.execute("UPDATE stage_a.runs SET lease_until=%s WHERE " + SCOPE,
                         (now + timedelta(milliseconds=self.lease_ms), *self._keys(lease.run_id)))

    def _close(self, conn, row, now, trigger, reason=None):
        self._recover_attempts(conn, row, now, closing=True)
        return self._apply(conn, row, Command(trigger, row["version"], reason=reason), Actor.TIMER, now)

    def sweep(self):
        """Finalize cancellation and due deadlines without waiting for provider threads."""
        count = 0
        with self.endpoint.connect() as conn:
            rows = conn.execute("""
                SELECT * FROM stage_a.runs WHERE owner_id=%s AND project_id=%s AND
                (state='cancel_requested' OR state='expired' OR
                 (state=ANY(%s) AND (expires_at <= clock_timestamp() OR hold_until <= clock_timestamp()
                  OR elapsed_ms + extract(epoch FROM (clock_timestamp() - active_since))*1000 >= active_limit_ms)))
                FOR UPDATE SKIP LOCKED
            """, (*self.scope.keys, list(sorted(SCHEDULABLE | HOLDS)))).fetchall()
            for row in rows:
                now = clock(conn)
                if row["state"] == State.CANCEL_REQUESTED:
                    self._close(conn, row, now, Trigger.FINALIZE_CANCEL)
                    count += 1
                elif deadline_due(snapshot(row), now):
                    self._close(conn, row, now, Trigger.EXPIRE)
                    count += 1
                elif row["state"] == State.EXPIRED:
                    self._recover_attempts(conn, row, now, closing=True)
        return count

    def recover(self, lease):
        with self.endpoint.connect() as conn:
            row, now = self._locked_lease(conn, lease)
            return self._recover_attempts(conn, row, now, closing=False)

    def _recover_attempts(self, conn, row, now, *, closing):
        pending = conn.execute("SELECT * FROM stage_a.attempts WHERE " + SCOPE +
                               " AND status=ANY(%s) AND (fence < %s OR %s) ORDER BY ordinal, attempt_id",
                               (*self._keys(row["run_id"]), list(LIVE_ATTEMPTS), row["fence"], closing)).fetchall()
        for attempt in pending:
            sent = attempt["status"] == AttemptStatus.DISPATCHED
            status = AttemptStatus.AMBIGUOUS if sent else AttemptStatus.ABANDONED
            if sent:
                step_state = StepState.AMBIGUOUS
            elif closing:
                step_state = StepState.SKIPPED
            else:
                step_state = StepState.READY if attempt["ordinal"] < 2 else StepState.FAILED
            self._end_attempt(conn, row["run_id"], attempt, status, step_state, now)
        return len(pending)

    def _end_attempt(self, conn, run_id, attempt, status, step_state, now, reply=None):
        attempt_id = attempt["attempt_id"]
        conn.execute("UPDATE stage_a.attempts SET status=%s, finished_at=%s WHERE " + SCOPE + " AND attempt_id=%s",
                     (status, now, *self._keys(run_id), attempt_id))
        conn.execute("UPDATE stage_a.steps SET state=%s, checkpoint=%s WHERE " + SCOPE + " AND step_id=%s",
                     (step_state, Jsonb(reply.output) if reply else None, *self._keys(run_id), attempt["step_id"]))
        if status == AttemptStatus.AMBIGUOUS:
            budget = "in_doubt"
        elif attempt["intent_at"] is None:
            budget = "released"
        else:
            budget = "settled"
        conn.execute("UPDATE stage_a.reservations SET status=%s, observed_tokens=%s WHERE " + SCOPE +
                     " AND attempt_id=%s", (budget, reply.tokens if reply else None, *self._keys(run_id), attempt_id))
        self._event(conn, run_id, Actor.WORKER, "ATTEMPT_FINISHED", f"finish:{attempt_id}", now,
                    {"attempt_id": str(attempt_id), "status": status, "step_state": step_state})

    def available(self, lease):
        with self.endpoint.connect() as conn:
            row, _ = self._locked_lease(conn, lease)
            return [r["step_id"] for r in conn.execute(
                "SELECT step_id FROM stage_a.steps WHERE " + SCOPE +
                " AND phase=%s AND state='ready' ORDER BY subtask, step_id",
                (*self._keys(lease.run_id), row["phase"])).fetchall()]

    def reserve(self, lease, step_id):
        with self.endpoint.connect() as conn:
            row, now = self._locked_lease(conn, lease)
            step = conn.execute("SELECT * FROM stage_a.steps WHERE " + SCOPE + " AND step_id=%s",
                                (*self._keys(lease.run_id), step_id)).fetchone()
            if not step or step["phase"] != row["phase"] or step["state"] != StepState.READY:
                raise Conflict("step_not_ready")
            live_count = conn.execute("SELECT count(*) AS count FROM stage_a.attempts WHERE " + SCOPE +
                                      " AND status=ANY(%s)", (*self._keys(lease.run_id), list(LIVE_ATTEMPTS))
                                      ).fetchone()["count"]
            if live_count >= 2:
                raise Conflict("parallel_limit")
            role = Role(step["role"])
            attempt_id = uuid4()
            gateway_id = None if role == Role.RENDERER else uuid5(attempt_id, "stage-a-fake-call")
            if gateway_id:
                used = conn.execute("""SELECT COALESCE(sum(CASE
                    WHEN status='released' THEN 0
                    WHEN status='settled' THEN COALESCE(observed_tokens, held_tokens)
                    ELSE held_tokens END),0) AS used FROM stage_a.reservations WHERE """ + SCOPE,
                                    self._keys(lease.run_id)).fetchone()["used"]
                if used + HELD_TOKENS > row["token_budget"]:
                    conn.execute("UPDATE stage_a.steps SET state='failed' WHERE " + SCOPE + " AND step_id=%s",
                                 (*self._keys(lease.run_id), step_id))
                    self._event(conn, lease.run_id, Actor.WORKER, "BUDGET_DENIED", f"budget:{step_id}", now)
                    return None
            ordinal = step["attempt_no"] + 1
            conn.execute("""INSERT INTO stage_a.attempts
                            (owner_id,project_id,run_id,attempt_id,step_id,ordinal,fence,gateway_id,status,reserved_at)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'reserved',%s)""",
                         (*self._keys(lease.run_id), attempt_id, step_id, ordinal, lease.fence, gateway_id, now))
            conn.execute("UPDATE stage_a.steps SET state='running', attempt_no=%s WHERE " + SCOPE + " AND step_id=%s",
                         (ordinal, *self._keys(lease.run_id), step_id))
            if gateway_id:
                conn.execute("""INSERT INTO stage_a.reservations
                                (owner_id,project_id,run_id,reservation_id,attempt_id,status,held_tokens)
                                VALUES (%s,%s,%s,%s,%s,'held',%s)""",
                             (*self._keys(lease.run_id), uuid4(), attempt_id, HELD_TOKENS))
            self._event(conn, lease.run_id, Actor.WORKER, "ATTEMPT_RESERVED", f"reserve:{attempt_id}", now,
                        {"attempt_id": str(attempt_id), "step_id": str(step_id)})
            return Work(lease.run_id, step_id, attempt_id, gateway_id, role, step["subtask"],
                        step["phase"], Fixture(**row["fixture"]))

    def _attempt(self, conn, work):
        row = conn.execute("SELECT * FROM stage_a.attempts WHERE " + SCOPE + " AND attempt_id=%s",
                           (*self._keys(work.run_id), work.attempt_id)).fetchone()
        if not row or row["step_id"] != work.step_id or row["gateway_id"] != work.gateway_id:
            raise Conflict("attempt_not_found")
        step = conn.execute("SELECT role, subtask, phase FROM stage_a.steps WHERE " + SCOPE + " AND step_id=%s",
                            (*self._keys(work.run_id), work.step_id)).fetchone()
        if step != {"role": work.role, "subtask": work.subtask, "phase": work.phase}:
            raise Conflict("stale_work")
        return row

    def intent(self, lease, work):
        with self.endpoint.connect() as conn:
            row, now = self._locked_lease(conn, lease)
            attempt = self._attempt(conn, work)
            if (lease.run_id != work.run_id or work.phase != row["phase"] or not work.gateway_id
                    or attempt["fence"] != lease.fence or attempt["status"] != AttemptStatus.RESERVED):
                raise Conflict("dispatch_not_admitted")
            conn.execute("UPDATE stage_a.attempts SET status='dispatched', intent_at=%s WHERE " + SCOPE +
                         " AND attempt_id=%s", (now, *self._keys(work.run_id), work.attempt_id))
            self._event(conn, work.run_id, Actor.WORKER, "DISPATCH_INTENT", f"dispatch:{work.attempt_id}", now)

    def finish(self, lease, work, *, reply: Reply | None = None, failure: AttemptStatus | None = None):
        if (reply is None) == (failure is None):
            raise ValueError("Supply either a typed result or a failure")
        if reply is not None and (
            reply.output != synthetic_output(work.role, work.subtask, work.phase, work.fixture)
            or (reply.tokens is not None and (type(reply.tokens) is not int or not 0 <= reply.tokens <= HELD_TOKENS))
            or (work.role == Role.RENDERER and reply.tokens is not None)
        ):
            raise ValueError("Invalid synthetic checkpoint")
        with self.endpoint.connect() as conn:
            run = self._get(conn, lease.run_id, lock=True)
            if work.run_id != lease.run_id or asdict(work.fixture) != run["fixture"]:
                raise Conflict("stale_work")
            attempt = self._attempt(conn, work)
            if attempt["status"] == AttemptStatus.SUCCEEDED and reply is not None:
                step = conn.execute("SELECT checkpoint FROM stage_a.steps WHERE " + SCOPE + " AND step_id=%s",
                                    (*self._keys(work.run_id), work.step_id)).fetchone()
                if step["checkpoint"] == reply.output:
                    return False
                raise Conflict("checkpoint_conflict")
            _, now = self._locked_lease(conn, lease)
            if work.phase != run["phase"] or attempt["fence"] != lease.fence:
                raise Conflict("stale_work")
            current = attempt["status"]
            status = AttemptStatus.SUCCEEDED if reply is not None else failure
            if status == AttemptStatus.SUCCEEDED:
                expected = AttemptStatus.DISPATCHED if work.gateway_id else AttemptStatus.RESERVED
                step_state = StepState.SUCCEEDED
            elif status == AttemptStatus.LOCAL_FAILURE:
                expected = AttemptStatus.RESERVED
                step_state = StepState.READY if attempt["ordinal"] < 2 else StepState.FAILED
            elif status in {AttemptStatus.AMBIGUOUS, AttemptStatus.PROVIDER_FAILED}:
                expected = AttemptStatus.DISPATCHED
                step_state = StepState.AMBIGUOUS if status == AttemptStatus.AMBIGUOUS else StepState.FAILED
            else:
                raise ValueError("Invalid completion status")
            if current != expected:
                raise Conflict("attempt_closed")
            self._end_attempt(conn, work.run_id, attempt, status, step_state, now, reply)
            return True

    def reconcile(self, work, observed_tokens):
        """Accept only known late fake usage. No checkpoint or attempt status is reopened."""
        if observed_tokens is None:
            return False
        if type(observed_tokens) is not int or not 0 <= observed_tokens <= HELD_TOKENS:
            raise ValueError("Invalid observed Stage A token count")
        with self.endpoint.connect() as conn:
            self._get(conn, work.run_id, lock=True)
            attempt = self._attempt(conn, work)
            if attempt["status"] != AttemptStatus.AMBIGUOUS:
                return False
            updated = conn.execute("UPDATE stage_a.reservations SET status='settled', observed_tokens=%s WHERE " +
                                   SCOPE + " AND attempt_id=%s AND status='in_doubt'",
                                   (observed_tokens, *self._keys(work.run_id), work.attempt_id))
            if not updated.rowcount:
                return False
            self._event(conn, work.run_id, Actor.WORKER, "USAGE_RECONCILED", f"usage:{work.attempt_id}", clock(conn),
                        {"attempt_id": str(work.attempt_id), "observed_tokens": observed_tokens})
            return True

    def _schedule(self, conn, row, role, count=1):
        for subtask in range(count):
            fingerprint = digest([row["fixture"], row["phase"], role, subtask])
            step_id = uuid5(row["run_id"], fingerprint)
            conn.execute("""INSERT INTO stage_a.steps
                            (owner_id,project_id,run_id,step_id,phase,role,subtask,input_digest,state)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'ready') ON CONFLICT DO NOTHING""",
                         (*self._keys(row["run_id"]), step_id, row["phase"], role, subtask, fingerprint))

    def _move(self, conn, row, now, trigger, *, challenge=None, result=None, reason=None):
        fixture = Fixture(**row["fixture"])
        command = Command(trigger, row["version"], challenge, fixture.hold_ms, result, reason)
        self._apply(conn, row, command, Actor.WORKER, now)

    def _unresolved(self, conn, row, steps, now):
        skipped = set(row["skip_ids"])
        ambiguous = [step for step in steps if step["state"] == StepState.AMBIGUOUS and step["step_id"] not in skipped]
        if not ambiguous:
            return False
        safe = row["state"] == State.RUNNING and any(
            step["state"] == StepState.READY or (step["checkpoint"] and step["checkpoint"].get("supported"))
            for step in steps
        )
        if safe:
            challenge = digest([row["version"], sorted(str(step["step_id"]) for step in ambiguous)])
            self._move(conn, row, now, Trigger.CONTINUATION_REQUIRED, challenge=challenge)
        else:
            self._move(conn, row, now, Trigger.FAIL, reason="ambiguous_essential_step")
        return True

    def advance(self, lease):
        """Advance one phase from durable step records, or leave ready work for execution."""
        with self.endpoint.connect() as conn:
            row, now = self._locked_lease(conn, lease)
            state = State(row["state"])
            if state in {State.QUEUED, State.REVISION_PENDING}:
                self._move(conn, row, now, Trigger.BEGIN if state == State.QUEUED else Trigger.REVISED)
                return True
            role = {
                State.PLANNING: Role.PLANNER, State.RUNNING: Role.ANALYST, State.CRITIC_REVIEW: Role.CRITIC,
                State.SYNTHESIZING: Role.SYNTHESIS, State.RENDERING: Role.RENDERER,
            }[state]
            fixture = Fixture(**row["fixture"])
            steps = conn.execute("SELECT * FROM stage_a.steps WHERE " + SCOPE + " AND phase=%s AND role=%s",
                                 (*self._keys(lease.run_id), row["phase"], role)).fetchall()
            if not steps:
                self._schedule(conn, row, role, fixture.subquestions if role == Role.ANALYST else 1)
                return True
            if any(step["state"] == StepState.RUNNING for step in steps):
                return False
            if self._unresolved(conn, row, steps, now):
                return True
            if any(step["state"] in {StepState.READY, StepState.BLOCKED} for step in steps):
                return False
            completed = [step["checkpoint"] for step in steps if step["state"] == StepState.SUCCEEDED]
            if not completed:
                self._move(conn, row, now, Trigger.FAIL)
            elif state == State.PLANNING:
                if completed[0]["scope_required"]:
                    challenge = digest([row["version"], row["phase"], completed[0], str(lease.run_id)])
                    self._move(conn, row, now, Trigger.SCOPE_REQUIRED, challenge=challenge)
                else:
                    self._move(conn, row, now, Trigger.PLAN)
            elif state == State.RUNNING:
                if any(item["supported"] for item in completed):
                    self._move(conn, row, now, Trigger.JOIN)
                elif len(completed) == len(steps):
                    self._move(conn, row, now, Trigger.ABSTAIN)
                else:
                    self._move(conn, row, now, Trigger.FAIL, reason="incomplete_coverage")
            elif state == State.CRITIC_REVIEW:
                # The synthetic follow-up revisits analyst slots. A safe skip never authorizes that repeat.
                can_revise = completed[0]["followup"] and not row["skip_ids"]
                self._move(conn, row, now, Trigger.REVISE if can_revise else Trigger.SYNTHESIZE)
            elif state == State.SYNTHESIZING:
                self._move(conn, row, now, Trigger.RENDER)
            else:
                incomplete = conn.execute("""SELECT EXISTS (SELECT 1 FROM stage_a.steps WHERE """ + SCOPE +
                    " AND phase=%s AND role='analyst' AND state<>'succeeded') AS value",
                    (*self._keys(lease.run_id), row["phase"])).fetchone()["value"]
                result = ResultKind.PARTIAL if incomplete else ResultKind(fixture.finding)
                self._move(conn, row, now, Trigger.COMPLETE, result=result)
            return True
