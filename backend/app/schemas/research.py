from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    filename: str
    title: str
    author: str | None
    size_bytes: int
    page_count: int | None
    chunk_count: int
    status: Literal["queued", "processing", "ready", "failed"]
    error_code: str | None
    created_at: datetime
    updated_at: datetime
    can_retry: bool


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1200)]


class Source(BaseModel):
    document_id: UUID
    title: str
    chunk_id: UUID
    page: int
    excerpt: str


class Citation(Source):
    reference: int


AnswerStatus = Literal["answered", "partially_answered", "insufficient_evidence", "conflicting_evidence"]
AbstentionReason = Literal[
    "no_indexed_documents", "no_relevant_passages", "not_supported_by_passages", "evidence_changed"
]


class Answer(BaseModel):
    status: AnswerStatus
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    missing: str | None = None
    reason: AbstentionReason | None = None
