from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from app.services.ai.catalog import MAX_INPUT_CHARS, Task, Tier
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    task: Task
    input: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=MAX_INPUT_CHARS
        ),
    ]
    project_id: UUID | None = None
    include_project_context: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def context_requires_project(self):
        if self.include_project_context and self.project_id is None:
            raise ValueError("Project context requires a project ID.")
        return self


class TokenUsage(BaseModel):
    input_tokens: int | None = Field(default=None, ge=0, le=2_147_483_647)
    output_tokens: int | None = Field(default=None, ge=0, le=2_147_483_647)
    total_tokens: int | None = Field(default=None, ge=0, le=2_147_483_647)
    cached_input_tokens: int | None = Field(default=None, ge=0, le=2_147_483_647)
    reasoning_tokens: int | None = Field(default=None, ge=0, le=2_147_483_647)


class EstimatedCost(BaseModel):
    amount: Decimal | None = None
    currency: str = "USD"
    pricing_revision: str | None = None


class ModelMetadata(BaseModel):
    provider: Literal["gemini"] = "gemini"
    fallback_used: bool


class GenerateResponse(BaseModel):
    request_id: UUID
    output: str
    model: Tier
    model_metadata: ModelMetadata
    latency_ms: int
    usage: TokenUsage
    estimated_cost: EstimatedCost


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    request_id: UUID
    error: ErrorDetail
