"""Free plan: 1,500,000 tokens a month, 150 requests a day, 15 documents of up to 30 MB

A limit someone already changed by hand is left alone.

Revision ID: 0029
Revises: 0028
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0029"
down_revision: Union[str, Sequence[str], None] = "0028"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CHANGES = (("monthly_token_cap", 1_000_000, 1_500_000), ("daily_request_cap", 100, 150),
           ("max_documents", 5, 15), ("max_file_mb", 20, 30))


def upgrade() -> None:
    for column, old, new in CHANGES:
        op.execute(f"UPDATE plans SET {column} = {new} WHERE code = 'free' AND {column} = {old}")


def downgrade() -> None:
    for column, old, new in CHANGES:
        op.execute(f"UPDATE plans SET {column} = {old} WHERE code = 'free' AND {column} = {new}")
