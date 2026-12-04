from datetime import datetime, timedelta, timezone
from itertools import product

import pytest

from stage_a.state import (
    Actor, Command, Conflict, ResultKind, Run, State, Trigger, reduce,
)

NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)
HOLD = {State.AWAITING_SCOPE_APPROVAL, State.AWAITING_CONTINUATION}
TERMINAL = {State.COMPLETED, State.ABSTAINED, State.FAILED, State.CANCELLED, State.EXPIRED}
SCHEDULABLE = set(State) - HOLD - TERMINAL - {State.CANCEL_REQUESTED}
PROVIDER = {State.PLANNING, State.RUNNING, State.CRITIC_REVIEW, State.SYNTHESIZING}
KEY = "a" * 64


def snapshot(state, **overrides):
    fields = dict(state=state, version=7 if state else 0, expires_at=NOW + timedelta(seconds=30),
                  active_limit_ms=1000, active_since=NOW if state in SCHEDULABLE else None,
                  hold_until=NOW + timedelta(seconds=10) if state in HOLD else None,
                  challenge=KEY if state in HOLD else None,
                  resume_to=State.RUNNING if state in HOLD else None)
    return Run(**{**fields, **overrides})


# Independent transcription of the normative transition table for Stage A.
LEGAL = {
    Trigger.START: (Actor.OWNER, {None}, State.QUEUED),
    Trigger.BEGIN: (Actor.WORKER, {State.QUEUED}, State.PLANNING),
    Trigger.PLAN: (Actor.WORKER, {State.PLANNING}, State.RUNNING),
    Trigger.SCOPE_REQUIRED: (Actor.WORKER, {State.PLANNING, State.REVISION_PENDING}, State.AWAITING_SCOPE_APPROVAL),
    Trigger.SCOPE_APPROVE: (Actor.OWNER, {State.AWAITING_SCOPE_APPROVAL}, State.RUNNING),
    Trigger.SCOPE_REJECT: (Actor.OWNER, {State.AWAITING_SCOPE_APPROVAL}, State.FAILED),
    Trigger.JOIN: (Actor.WORKER, {State.RUNNING}, State.CRITIC_REVIEW),
    Trigger.ABSTAIN: (Actor.WORKER, {State.RUNNING, State.CRITIC_REVIEW}, State.ABSTAINED),
    Trigger.SYNTHESIZE: (Actor.WORKER, {State.CRITIC_REVIEW}, State.SYNTHESIZING),
    Trigger.REVISE: (Actor.WORKER, {State.CRITIC_REVIEW}, State.REVISION_PENDING),
    Trigger.INVALIDATE: (Actor.WORKER, PROVIDER - {State.PLANNING} | {State.RENDERING}, State.REVISION_PENDING),
    Trigger.REVISED: (Actor.WORKER, {State.REVISION_PENDING}, State.RUNNING),
    Trigger.CONTINUATION_REQUIRED: (Actor.WORKER, PROVIDER, State.AWAITING_CONTINUATION),
    Trigger.CONTINUE: (Actor.OWNER, {State.AWAITING_CONTINUATION}, State.RUNNING),
    Trigger.RENDER: (Actor.WORKER, {State.SYNTHESIZING}, State.RENDERING),
    Trigger.COMPLETE: (Actor.WORKER, {State.RENDERING}, State.COMPLETED),
    Trigger.CANCEL: (Actor.OWNER, SCHEDULABLE | HOLD, State.CANCEL_REQUESTED),
    Trigger.FINALIZE_CANCEL: (Actor.TIMER, {State.CANCEL_REQUESTED}, State.CANCELLED),
    Trigger.EXPIRE: (Actor.TIMER, SCHEDULABLE | HOLD, State.EXPIRED),
    Trigger.FAIL: (Actor.WORKER, SCHEDULABLE, State.FAILED),
}


@pytest.mark.parametrize(("state", "trigger", "actor"), tuple(product([None, *State], Trigger, Actor)))
def test_transition_matrix(state, trigger, actor):
    allowed, origins, target = LEGAL[trigger]
    run = snapshot(state)
    when = NOW + timedelta(seconds=60) if trigger == Trigger.EXPIRE else NOW
    command = Command(trigger, expected=run.version, challenge=KEY, hold_ms=100,
                      result=ResultKind.PARTIAL if trigger == Trigger.COMPLETE else None)
    permitted_actor = actor == allowed or (trigger in {Trigger.EXPIRE, Trigger.FAIL} and actor != Actor.OWNER)
    if state in origins and permitted_actor:
        decision = reduce(run, command, actor, when)
        assert decision.run.state == target
        assert decision.run.version == run.version + 1
        assert reduce(run, command, actor, when) == decision
    else:
        with pytest.raises(Conflict):
            reduce(run, command, actor, when)


def test_deadline_preempts_a_valid_commit_and_cancellation():
    now = NOW + timedelta(seconds=1)
    complete = Command(Trigger.COMPLETE, expected=7, result=ResultKind.COMPLETE)
    assert reduce(snapshot(State.RENDERING), complete, Actor.WORKER, now).run.state == State.EXPIRED
    cancel = Command(Trigger.CANCEL, expected=7)
    assert reduce(snapshot(State.QUEUED), cancel, Actor.OWNER, now).run.state == State.EXPIRED
    finalize = Command(Trigger.FINALIZE_CANCEL, expected=7)
    assert reduce(snapshot(State.CANCEL_REQUESTED), finalize, Actor.TIMER, now).run.state == State.CANCELLED


def test_holds_stop_active_time_but_not_wall_and_check_challenge():
    hold = snapshot(State.AWAITING_CONTINUATION, elapsed_ms=999)
    resume = Command(Trigger.CONTINUE, expected=7, challenge=KEY)
    recovered = reduce(hold, resume, Actor.OWNER, NOW + timedelta(seconds=1)).run
    assert recovered.state == State.RUNNING and recovered.elapsed_ms == 999
    assert reduce(hold, resume, Actor.OWNER, NOW + timedelta(seconds=31)).run.state == State.EXPIRED
    with pytest.raises(Conflict):
        reduce(hold, Command(Trigger.CONTINUE, expected=7, challenge="b" * 64), Actor.OWNER, NOW)


def test_conflicting_version_and_consumed_followup_are_rejected():
    with pytest.raises(Conflict):
        reduce(snapshot(State.QUEUED), Command(Trigger.BEGIN, expected=6), Actor.WORKER, NOW)
    with pytest.raises(Conflict):
        reduce(snapshot(State.CRITIC_REVIEW, phase=2), Command(Trigger.REVISE, expected=7), Actor.WORKER, NOW)
