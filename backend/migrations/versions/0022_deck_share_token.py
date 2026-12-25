"""Add share_token column to decks for public sharing

Revision ID: 0022
Revises: 0017
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0022"
down_revision: Union[str, Sequence[str], None] = "0021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("decks", sa.Column("share_token", sa.String(36), nullable=True))
    op.create_index("ix_decks_share_token", "decks", ["share_token"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_decks_share_token", table_name="decks")
    op.drop_column("decks", "share_token")
