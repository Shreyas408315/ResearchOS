"""Closed, in-memory provider for synthetic fixtures."""

from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from threading import Lock
from time import sleep
from uuid import UUID


class Role(StrEnum):
    PLANNER = "planner"
    ANALYST = "analyst"
    CRITIC = "critic"
    SYNTHESIS = "synthesis"
    RENDERER = "renderer"


@dataclass(frozen=True)
class Fixture:
    subquestions: int = 2
    scope_required: bool = False
    followup: bool = False
    finding: str = "complete"
    token_budget: int = 400
    wall_ms: int = 1_800_000
    active_ms: int = 300_000
    hold_ms: int = 1_200_000

    def __post_init__(self):
        if (type(self.subquestions) is not int or not 1 <= self.subquestions <= 6
                or type(self.scope_required) is not bool or type(self.followup) is not bool
                or self.finding not in {"complete", "conflicting", "abstain"}
                or not 0 <= self.token_budget <= 4000 or not 0 < self.wall_ms <= 1_800_000
                or not 0 < self.active_ms <= self.wall_ms or not 0 < self.hold_ms <= 1_200_000):
            raise ValueError("Invalid bounded synthetic fixture")


@dataclass(frozen=True)
class Request:
    request_id: UUID
    role: Role
    phase: int
    subtask: int
    fixture: Fixture


@dataclass(frozen=True)
class Reply:
    output: dict
    tokens: int | None


class ProviderFailed(Exception):
    pass


class LostResponse(Exception):
    pass


def synthetic_output(role, subtask, phase, fixture):
    if role == Role.PLANNER:
        return {"subquestions": fixture.subquestions, "scope_required": fixture.scope_required}
    if role == Role.ANALYST:
        return {"supported": fixture.finding != "abstain", "subtask": subtask}
    if role == Role.CRITIC:
        return {"followup": fixture.followup and phase == 1, "finding": fixture.finding}
    if role == Role.SYNTHESIS:
        return {"synthetic_summary": "synthetic findings assembled", "phase": phase}
    return {"validated": True}


class FakeProvider:
    def __init__(self, *, behavior=None, delay=0.0):
        if not 0 <= delay <= 10:
            raise ValueError("Invalid fake delay")
        self.behavior = dict(behavior or {})
        if not set(self.behavior.values()) <= {"fail", "lost", "unknown_usage"}:
            raise ValueError("Unsupported fake behavior")
        self.delay = delay
        self.calls = Counter()
        self.roles = Counter()
        self._lock = Lock()

    def invoke(self, request: Request) -> Reply:
        if request.role == Role.RENDERER:
            raise ValueError("The synthetic renderer is local")
        with self._lock:
            self.calls[request.request_id] += 1
            self.roles[request.role] += 1
        if self.delay:
            sleep(self.delay)
        behavior = self.behavior.get((request.role, request.subtask))
        if behavior == "fail":
            raise ProviderFailed
        if behavior == "lost":
            raise LostResponse
        output = synthetic_output(request.role, request.subtask, request.phase, request.fixture)
        return Reply(output, None if behavior == "unknown_usage" else 7 + request.subtask)
