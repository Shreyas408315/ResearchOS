import re
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class Task(StrEnum):
    GENERAL = "general"
    SUMMARIZE = "summarize"
    ANALYZE = "analyze"


class Tier(StrEnum):
    FAST = "fast"
    REASONING = "reasoning"


MAX_INPUT_CHARS = 120_000
MAX_OUTPUT_TOKENS = 16_384
MAX_OUTPUT_CHARS = 131_072
MODEL_ID = re.compile(r"gemini-[a-z0-9][a-z0-9._-]{0,99}")
Rate = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=8)]
Revision = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._-]{1,60}$")]


class Pricing(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    input_per_million: Rate
    output_per_million: Rate
    cached_input_per_million: Rate | None = None


class ModelOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    tasks: set[Task] | None = Field(default=None, min_length=1)
    max_input_chars: int | None = Field(default=None, ge=1, le=MAX_INPUT_CHARS)
    max_output_tokens: int | None = Field(default=None, ge=1, le=MAX_OUTPUT_TOKENS)
    timeout_seconds: float | None = Field(default=None, gt=0, le=120)
    pricing: Pricing | None = None


@dataclass(frozen=True, slots=True)
class Deployment:
    model_id: str
    tasks: frozenset[Task]
    max_input_chars: int
    max_output_tokens: int
    timeout_seconds: float
    pricing: Pricing | None
