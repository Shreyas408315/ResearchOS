from enum import Enum

from app.schemas.ai import TokenUsage


class Fault(Enum):
    SIGN_IN = ("authentication_required", 401, "Please sign in to continue.")
    NOT_FOUND = ("project_not_found", 404, "Project not found.")
    BODY_TOO_LARGE = ("body_too_large", 413, "The request body is too large.")
    INVALID = (
        "invalid_request",
        422,
        "Check the task, input, and any selected project.",
    )
    INPUT_TOO_LARGE = (
        "input_too_large",
        422,
        "Shorten the input or turn off project context.",
    )
    CONTENT = (
        "content_rejected",
        422,
        "The model could not generate a response for this input.",
    )
    RATE_LIMIT = (
        "provider_rate_limited",
        429,
        "Gemini is receiving too many requests. Try again later.",
    )
    BUSY = ("gateway_busy", 429, "The AI gateway is busy. Try again shortly.")
    QUOTA = (
        "daily_quota_exceeded",
        429,
        "Your daily AI request limit has been reached.",
    )
    UPSTREAM = ("upstream_error", 502, "Gemini could not complete the request.")
    UNAVAILABLE = ("provider_unavailable", 503, "Gemini is unavailable for this task.")
    STORAGE = ("usage_unavailable", 503, "The AI request could not be recorded.")
    DEADLINE = ("deadline_exceeded", 504, "The AI request exceeded its time limit.")
    AMBIGUOUS = (
        "ambiguous_timeout",
        504,
        "The result is unknown. Gemini may already have processed the request.",
    )

    @property
    def code(self) -> str:
        return self.value[0]

    @property
    def status(self) -> int:
        return self.value[1]

    @property
    def message(self) -> str:
        return self.value[2]


class AIError(Exception):
    def __init__(
        self,
        fault: Fault,
        *,
        transient: bool = False,
        retry_after: float | None = None,
        usage: TokenUsage | None = None,
    ):
        super().__init__(fault.code)
        self.fault = fault
        self.transient = transient
        self.retry_after = retry_after
        self.usage = usage
