"""Add the project research document library and embeddings."""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR

revision = "0004_research_library"
down_revision = "0003_ai_primary_model"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
    op.create_table(
        "research_documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("filename", sa.String(240), nullable=False),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("author", sa.String(240)),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer()),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error_code", sa.String(40)),
        sa.Column("embedding_model", sa.String(110)),
        sa.Column("embedding_dimensions", sa.Integer()),
        sa.Column("processing_started_at", sa.DateTime(timezone=True)),
        sa.Column("processing_token", sa.Uuid()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("project_id", "id", name="uq_research_documents_project_id"),
        sa.UniqueConstraint("project_id", "sha256", name="uq_research_documents_digest"),
        sa.CheckConstraint("status IN ('queued', 'processing', 'ready', 'failed')", name="ck_research_documents_status"),
    )
    op.create_index("ix_research_documents_project_status", "research_documents", ["project_id", "status"])
    embedding = VECTOR().with_variant(sa.JSON(), "sqlite")
    if op.get_bind().dialect.name == "postgresql":
        # Test deployments can put this revision in a private search path.
        class PublicVector(VECTOR):
            def get_col_spec(self, **kwargs):
                return "public.vector"

        embedding = PublicVector()
    op.create_table(
        "research_chunks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", embedding, nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "document_id"],
            ["research_documents.project_id", "research_documents.id"],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("project_id", "document_id", "position", name="uq_research_chunks_position"),
        sa.CheckConstraint("page >= 1 AND position >= 0", name="ck_research_chunks_provenance"),
    )


def downgrade():
    op.drop_table("research_chunks")
    op.drop_index("ix_research_documents_project_status", table_name="research_documents")
    op.drop_table("research_documents")
