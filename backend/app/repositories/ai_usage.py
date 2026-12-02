from datetime import UTC, datetime

from app.models import AIDailyQuota, AIUsage
from app.services.ai.usage import RequestUsage
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session


def reserve(db: Session, audit: RequestUsage, daily_limit: int) -> bool:
    now = datetime.now(UTC)
    admitted = True
    if daily_limit:
        insert = (
            postgres_insert
            if db.get_bind().dialect.name == "postgresql"
            else sqlite_insert
        )
        statement = insert(AIDailyQuota).values(
            user_id=audit.user_id, day=now.date(), count=1
        )
        admitted = (
            db.scalar(
                statement.on_conflict_do_update(
                    index_elements=[AIDailyQuota.user_id, AIDailyQuota.day],
                    set_={"count": AIDailyQuota.count + 1},
                    where=AIDailyQuota.count < daily_limit,
                ).returning(AIDailyQuota.count)
            )
            is not None
        )
    db.add(
        AIUsage(
            request_id=audit.request_id,
            user_id=audit.user_id,
            task=audit.task,
            logical_model=audit.logical_model,
            primary_model=audit.primary_model,
            created_at=now,
            outcome="running",
            attempt_count=0,
            retry_count=0,
            currency="USD",
        )
    )
    db.commit()
    return admitted


def finish(db: Session, audit: RequestUsage, latency_ms: int) -> None:
    row = db.execute(
        update(AIUsage)
        .where(
            AIUsage.request_id == audit.request_id,
            AIUsage.user_id == audit.user_id,
            AIUsage.outcome == "running",
        )
        .values(
            outcome=audit.outcome,
            completed_at=datetime.now(UTC),
            latency_ms=latency_ms,
            provider="gemini" if audit.attempts else None,
            provider_model=audit.deployment.model_id if audit.deployment else None,
            provider_model_version=audit.provider_model_version,
            fallback_model=audit.fallback_model,
            attempt_count=audit.attempts,
            retry_count=audit.retries,
            provider_latency_ms=audit.provider_latency_ms,
            **audit.tokens.model_dump(),
            estimated_cost=audit.cost.amount,
            pricing_revision=audit.cost.pricing_revision,
            error_code=audit.fault.code if audit.fault else None,
        )
    )
    if row.rowcount != 1:
        db.rollback()
        raise RuntimeError("AI usage event is unavailable.")
    db.commit()
