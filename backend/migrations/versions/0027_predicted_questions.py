"""Allow the "predicted" summary kind (predicted exam questions)

Revision ID: 0027
Revises: 0026
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0027"
down_revision: Union[str, Sequence[str], None] = "0026"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD = "'brief','detailed','study_guide','guide','past_paper','mind_map','audio'"


def _set(kinds: str) -> None:
    with op.batch_alter_table("summaries") as b:
        b.drop_constraint("ck_summaries_kind", type_="check")
        b.create_check_constraint("ck_summaries_kind", f"kind IN ({kinds})")


def upgrade() -> None:
    _set(f"{OLD},'predicted'")


def downgrade() -> None:
    op.execute("DELETE FROM summaries WHERE kind = 'predicted'")
    _set(OLD)
