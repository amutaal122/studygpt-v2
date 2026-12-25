"""Free plan: 1,000,000 tokens a month and 100 requests a day

Startup seeding only adds missing plans, so existing databases are updated here. A limit someone already
changed by hand is left alone.

Revision ID: 0028
Revises: 0027
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0028"
down_revision: Union[str, Sequence[str], None] = "0027"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE plans SET monthly_token_cap = 1000000 WHERE code = 'free' AND monthly_token_cap = 150000")
    op.execute("UPDATE plans SET daily_request_cap = 100 WHERE code = 'free' AND daily_request_cap = 30")


def downgrade() -> None:
    op.execute("UPDATE plans SET monthly_token_cap = 150000 WHERE code = 'free' AND monthly_token_cap = 1000000")
    op.execute("UPDATE plans SET daily_request_cap = 30 WHERE code = 'free' AND daily_request_cap = 100")
