"""Add pinned column to notes.

Revision ID: 0017
Revises: 0016
"""
from alembic import op
import sqlalchemy as sa

revision = "0017"
down_revision = "0016"


def upgrade():
    op.add_column("notes", sa.Column("pinned", sa.Boolean(), server_default="false", nullable=False))


def downgrade():
    op.drop_column("notes", "pinned")
