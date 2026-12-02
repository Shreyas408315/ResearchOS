from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AIUsage(Base):
    __tablename__ = "ai_usage_events"
    __table_args__ = (Index("ix_ai_usage_user_created", "user_id", "created_at"),)

    request_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    task: Mapped[str] = mapped_column(String(24))
    logical_model: Mapped[str] = mapped_column(String(24))
    outcome: Mapped[str] = mapped_column(String(24))
    provider: Mapped[str | None] = mapped_column(String(24))
    primary_model: Mapped[str | None] = mapped_column(String(110))
    provider_model: Mapped[str | None] = mapped_column(String(110))
    provider_model_version: Mapped[str | None] = mapped_column(String(110))
    fallback_model: Mapped[str | None] = mapped_column(String(110))
    attempt_count: Mapped[int]
    retry_count: Mapped[int]
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    total_tokens: Mapped[int | None]
    cached_input_tokens: Mapped[int | None]
    reasoning_tokens: Mapped[int | None]
    estimated_cost: Mapped[Decimal | None] = mapped_column(Numeric(26, 12))
    currency: Mapped[str] = mapped_column(String(3))
    pricing_revision: Mapped[str | None] = mapped_column(String(60))
    provider_latency_ms: Mapped[int | None]
    latency_ms: Mapped[int | None]
    error_code: Mapped[str | None] = mapped_column(String(48))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AIDailyQuota(Base):
    __tablename__ = "ai_daily_quotas"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    day: Mapped[date] = mapped_column(primary_key=True)
    count: Mapped[int]
