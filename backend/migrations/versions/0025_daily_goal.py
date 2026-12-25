"""Daily study goal in minutes

Revision ID: 0025
Revises: 0024
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0025"
down_revision: Union[str, Sequence[str], None] = "0024"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("daily_goal_minutes", sa.Integer(), nullable=False, server_default="30"))


def downgrade() -> None:
    op.drop_column("users", "daily_goal_minutes")
