"""Shared open-licensed reference library (sources and searchable chunks)

Revision ID: 0023
Revises: 0022
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

revision: str = "0023"
down_revision: Union[str, Sequence[str], None] = "0022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "library_sources",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("slug", sa.String(120), nullable=False, unique=True),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("subject", sa.String(40), nullable=False),
        sa.Column("url", sa.String(512), nullable=False),
        sa.Column("license", sa.String(40), nullable=False),
        sa.Column("license_url", sa.String(512), nullable=False),
        sa.Column("attribution", sa.String(255), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('pending','ready','failed')", name="ck_library_sources_status"),
    )
    op.create_index("ix_library_sources_subject", "library_sources", ["subject"])
    op.create_table(
        "library_chunks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source_id", sa.String(36), sa.ForeignKey("library_sources.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("heading", sa.String(255), nullable=True),
        sa.Column("embedding", Vector(1024), nullable=True),
    )
    op.create_index("ix_library_chunks_source_id", "library_chunks", ["source_id"])
    op.execute("CREATE INDEX ix_library_chunks_embedding_hnsw ON library_chunks USING hnsw (embedding vector_cosine_ops)")
    op.execute("CREATE INDEX ix_library_chunks_text_fts ON library_chunks USING gin (to_tsvector('simple', text))")


def downgrade() -> None:
    op.drop_table("library_chunks")
    op.drop_table("library_sources")
