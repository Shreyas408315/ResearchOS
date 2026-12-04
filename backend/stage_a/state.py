"""Pure run-state decisions. The caller supplies time observed under a database lock."""

import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum


class State(StrEnum):
    QUEUED = "queued"
    PLANNING = "planning"
    AWAITING_SCOPE_APPROVAL = "awaiting_scope_approval"
    RUNNING = "running"
    CRITIC_REVIEW = "critic_review"
    REVISION_PENDING = "revision_pending"
    AWAITING_CONTINUATION = "awaiting_continuation"
    SYNTHESIZING = "synthesizing"
    RENDERING = "rendering"
    CANCEL_REQUESTED = "cancel_requested"
    COMPLETED = "completed"
    ABSTAINED = "abstained"
    FAILED = "failed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class StepState(StrEnum):
    BLOCKED = "blocked"
    READY = "ready"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    SKIPPED = "skipped"
    FAILED = "failed"
    AMBIGUOUS = "ambiguous"


class AttemptStatus(StrEnum):
    RESERVED = "reserved"
    DISPATCHED = "dispatched"
    SUCCEEDED = "succeeded"
    LOCAL_FAILURE = "local_failure"
    PROVIDER_FAILED = "provider_failed"
    ABANDONED = "abandoned"
    AMBIGUOUS = "ambiguous"


class ResultKind(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    CONFLICTING = "conflicting"


class Actor(StrEnum):
    OWNER = "owner"
    WORKER = "worker"
    TIMER = "timer"


class Trigger(StrEnum):
    START = "RUN_CREATED"
    BEGIN = "PLAN_STARTED"
    PLAN = "PLAN_ACCEPTED"
    SCOPE_REQUIRED = "SCOPE_APPROVAL_REQUIRED"
    SCOPE_APPROVE = "SCOPE_APPROVED"
    SCOPE_REJECT = "SCOPE_REJECTED"
    JOIN = "CRITIC_QUEUED"
    ABSTAIN = "RUN_ABSTAINED"
    SYNTHESIZE = "SYNTHESIS_QUEUED"
    REVISE = "REVISION_REQUESTED"
    INVALIDATE = "EVIDENCE_REVISION_REQUIRED"
    REVISED = "REVISION_ACCEPTED"
    CONTINUATION_REQUIRED = "CONTINUATION_REQUIRED"
    CONTINUE = "CONTINUATION_ACCEPTED"
    RENDER = "RENDER_QUEUED"
    COMPLETE = "RUN_COMPLETED"
    CANCEL = "CANCEL_REQUESTED"
    FINALIZE_CANCEL = "RUN_CANCELLED"
    EXPIRE = "RUN_EXPIRED"
    FAIL = "RUN_FAILED"


class Conflict(ValueError):
    """Rejected command or obsolete work."""


TERMINAL = frozenset({State.COMPLETED, State.ABSTAINED, State.FAILED, State.CANCELLED, State.EXPIRED})
HOLDS = frozenset({State.AWAITING_SCOPE_APPROVAL, State.AWAITING_CONTINUATION})
SCHEDULABLE = frozenset(State) - TERMINAL - HOLDS - {State.CANCEL_REQUESTED}
PROVIDER_PHASES = frozenset({State.PLANNING, State.RUNNING, State.CRITIC_REVIEW, State.SYNTHESIZING})


@dataclass(frozen=True)
class Run:
    state: State | None
    version: int
    expires_at: datetime
    active_limit_ms: int
    active_since: datetime | None = None
    elapsed_ms: int = 0
    phase: int = 1
    hold_until: datetime | None = None
    challenge: str | None = None
    resume_to: State | None = None
    result: ResultKind | None = None
    reason: str | None = None


@dataclass(frozen=True)
class Command:
    trigger: Trigger
    expected: int
    challenge: str | None = None
    hold_ms: int = 0
    result: ResultKind | None = None
    reason: str | None = None


@dataclass(frozen=True)
class Decision:
    run: Run
    event: Trigger
    actor: Actor


# Targets of continuation are interpreted from the persisted hold.
RULES = {
    Trigger.START: ({Actor.OWNER}, {None}, State.QUEUED),
    Trigger.BEGIN: ({Actor.WORKER}, {State.QUEUED}, State.PLANNING),
    Trigger.PLAN: ({Actor.WORKER}, {State.PLANNING}, State.RUNNING),
    Trigger.SCOPE_REQUIRED: ({Actor.WORKER}, {State.PLANNING, State.REVISION_PENDING}, State.AWAITING_SCOPE_APPROVAL),
    Trigger.SCOPE_APPROVE: ({Actor.OWNER}, {State.AWAITING_SCOPE_APPROVAL}, State.RUNNING),
    Trigger.SCOPE_REJECT: ({Actor.OWNER}, {State.AWAITING_SCOPE_APPROVAL}, State.FAILED),
    Trigger.JOIN: ({Actor.WORKER}, {State.RUNNING}, State.CRITIC_REVIEW),
    Trigger.ABSTAIN: ({Actor.WORKER}, {State.RUNNING, State.CRITIC_REVIEW}, State.ABSTAINED),
    Trigger.SYNTHESIZE: ({Actor.WORKER}, {State.CRITIC_REVIEW}, State.SYNTHESIZING),
    Trigger.REVISE: ({Actor.WORKER}, {State.CRITIC_REVIEW}, State.REVISION_PENDING),
    Trigger.INVALIDATE: ({Actor.WORKER}, {State.RUNNING, State.CRITIC_REVIEW, State.SYNTHESIZING, State.RENDERING},
                         State.REVISION_PENDING),
    Trigger.REVISED: ({Actor.WORKER}, {State.REVISION_PENDING}, State.RUNNING),
    Trigger.CONTINUATION_REQUIRED: ({Actor.WORKER}, PROVIDER_PHASES, State.AWAITING_CONTINUATION),
    Trigger.CONTINUE: ({Actor.OWNER}, {State.AWAITING_CONTINUATION}, None),
    Trigger.RENDER: ({Actor.WORKER}, {State.SYNTHESIZING}, State.RENDERING),
    Trigger.COMPLETE: ({Actor.WORKER}, {State.RENDERING}, State.COMPLETED),
    Trigger.CANCEL: ({Actor.OWNER}, SCHEDULABLE | HOLDS, State.CANCEL_REQUESTED),
    Trigger.FINALIZE_CANCEL: ({Actor.TIMER}, {State.CANCEL_REQUESTED}, State.CANCELLED),
    Trigger.EXPIRE: ({Actor.TIMER, Actor.WORKER}, SCHEDULABLE | HOLDS, State.EXPIRED),
    Trigger.FAIL: ({Actor.TIMER, Actor.WORKER}, SCHEDULABLE, State.FAILED),
}


def elapsed(run: Run, now: datetime) -> int:
    if run.active_since is None:
        return run.elapsed_ms
    return run.elapsed_ms + max(0, (now - run.active_since) // timedelta(milliseconds=1))


def deadline_due(run: Run, now: datetime) -> bool:
    return run.state in SCHEDULABLE | HOLDS and (
        now >= run.expires_at or elapsed(run, now) >= run.active_limit_ms
        or (run.hold_until is not None and now >= run.hold_until)
    )


def reduce(run: Run, command: Command, actor: Actor, now: datetime) -> Decision:
    if now.utcoffset() is None:
        raise ValueError("An aware database timestamp is required")
    if run.version != command.expected:
        raise Conflict("stale_version")
    trigger = command.trigger
    actors, origins, target = RULES[trigger]
    if actor not in actors or run.state not in origins:
        raise Conflict("invalid_transition")
    if deadline_due(run, now):
        trigger, target, actor = Trigger.EXPIRE, State.EXPIRED, Actor.TIMER
    elif trigger == Trigger.EXPIRE:
        raise Conflict("deadline_not_due")
    if trigger in {Trigger.SCOPE_APPROVE, Trigger.SCOPE_REJECT, Trigger.CONTINUE}:
        if not command.challenge or command.challenge != run.challenge:
            raise Conflict("challenge_mismatch")
    if trigger == Trigger.CONTINUE:
        target = run.resume_to
        if target not in PROVIDER_PHASES:
            raise Conflict("unsafe_continuation")
    if trigger in {Trigger.REVISE, Trigger.INVALIDATE} and run.phase != 1:
        raise Conflict("revision_limit")
    if trigger == Trigger.COMPLETE and not isinstance(command.result, ResultKind):
        raise Conflict("result_kind_required")
    if target in HOLDS and (not re.fullmatch(r"[a-f0-9]{64}", command.challenge or "")
                            or not 0 < command.hold_ms <= 1_200_000):
        raise Conflict("invalid_hold")
    if trigger == Trigger.START and now >= run.expires_at:
        raise Conflict("invalid_deadline")
    reason = {
        State.ABSTAINED: "insufficient_evidence", State.FAILED: command.reason or "essential_dependency",
        State.CANCELLED: "cancelled", State.EXPIRED: "time_limit",
    }.get(target)
    if trigger == Trigger.SCOPE_REJECT:
        reason = "scope_rejected"
    next_run = replace(
        run, state=target, version=run.version + 1, elapsed_ms=elapsed(run, now),
        active_since=now if target in SCHEDULABLE else None,
        phase=run.phase + (trigger in {Trigger.REVISE, Trigger.INVALIDATE}),
        hold_until=min(run.expires_at, now + timedelta(milliseconds=command.hold_ms)) if target in HOLDS else None,
        challenge=command.challenge if target in HOLDS else None,
        resume_to=(run.state if target == State.AWAITING_CONTINUATION else State.RUNNING) if target in HOLDS else None,
        result=command.result if target == State.COMPLETED else None, reason=reason,
    )
    return Decision(next_run, trigger, actor)
