from datetime import datetime
from uuid import UUID, uuid4

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    JSON, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index,
    String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps


class ResearchDocument(Timestamps, Base):
    __tablename__ = "research_documents"
    __table_args__ = (
        UniqueConstraint("project_id", "id", name="uq_research_documents_project_id"),
        UniqueConstraint("project_id", "sha256", name="uq_research_documents_digest"),
        CheckConstraint("status IN ('queued', 'processing', 'ready', 'failed')", name="ck_research_documents_status"),
        Index("ix_research_documents_project_status", "project_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(240))
    title: Mapped[str] = mapped_column(String(240))
    author: Mapped[str | None] = mapped_column(String(240))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int]
    page_count: Mapped[int | None]
    chunk_count: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    error_code: Mapped[str | None] = mapped_column(String(40))
    embedding_model: Mapped[str | None] = mapped_column(String(110))
    embedding_dimensions: Mapped[int | None]
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_token: Mapped[UUID | None]


class ResearchChunk(Base):
    __tablename__ = "research_chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "document_id"],
            ["research_documents.project_id", "research_documents.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("project_id", "document_id", "position", name="uq_research_chunks_position"),
        CheckConstraint("page >= 1 AND position >= 0", name="ck_research_chunks_provenance"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID]
    document_id: Mapped[UUID]
    page: Mapped[int]
    position: Mapped[int]
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(VECTOR().with_variant(JSON(), "sqlite"))
