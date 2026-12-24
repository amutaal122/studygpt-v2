"""usage_ledger (user_id, created_at) index: quota checks run on every AI request

Revision ID: 0014
Revises: 0013
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0014"
down_revision: Union[str, Sequence[str], None] = "0013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("ix_usage_ledger_user_created", "usage_ledger", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_usage_ledger_user_created", table_name="usage_ledger")
