"""Add the AI request ledger and daily quota reservations."""

import sqlalchemy as sa
from alembic import op

revision = "0002_ai_usage"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_usage_events",
        sa.Column("request_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("task", sa.String(24), nullable=False),
        sa.Column("logical_model", sa.String(24), nullable=False),
        sa.Column("outcome", sa.String(24), nullable=False),
        sa.Column("provider", sa.String(24)),
        sa.Column("provider_model", sa.String(110)),
        sa.Column("provider_model_version", sa.String(110)),
        sa.Column("fallback_model", sa.String(110)),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("total_tokens", sa.Integer()),
        sa.Column("cached_input_tokens", sa.Integer()),
        sa.Column("reasoning_tokens", sa.Integer()),
        sa.Column("estimated_cost", sa.Numeric(26, 12)),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("pricing_revision", sa.String(60)),
        sa.Column("provider_latency_ms", sa.Integer()),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("error_code", sa.String(48)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "ix_ai_usage_user_created", "ai_usage_events", ["user_id", "created_at"]
    )
    op.create_table(
        "ai_daily_quotas",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table("ai_daily_quotas")
    op.drop_table("ai_usage_events")
