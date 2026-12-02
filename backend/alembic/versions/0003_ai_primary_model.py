"""Preserve the requested primary model across fallback."""

import sqlalchemy as sa
from alembic import op

revision = "0003_ai_primary_model"
down_revision = "0002_ai_usage"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ai_usage_events", sa.Column("primary_model", sa.String(110)))
    events = sa.table(
        "ai_usage_events",
        sa.column("primary_model"),
        sa.column("provider_model"),
        sa.column("fallback_model"),
    )
    op.execute(
        events.update()
        .where(events.c.fallback_model.is_(None), events.c.provider_model.is_not(None))
        .values(primary_model=events.c.provider_model)
    )


def downgrade():
    op.drop_column("ai_usage_events", "primary_model")
