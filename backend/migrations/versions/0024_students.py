"""Student verification on users. Everyone starts unverified and is checked on their next request.

Revision ID: 0024
Revises: 0023
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0024"
down_revision: Union[str, Sequence[str], None] = "0023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("is_student", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("users", sa.Column("student_email", sa.String(320), nullable=True))
    op.add_column("users", sa.Column("student_verified_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "student_verified_at")
    op.drop_column("users", "student_email")
    op.drop_column("users", "is_student")
