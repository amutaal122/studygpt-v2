"""custom_quiz: add is_custom flag to quizzes and quiz_questions

Revision ID: 0014
Revises: 0013
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0021"
down_revision: Union[str, Sequence[str], None] = "0020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("quizzes", sa.Column("is_custom", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("quiz_questions", sa.Column("is_custom", sa.Boolean(), nullable=False, server_default=sa.text("false")))


def downgrade() -> None:
    op.drop_column("quiz_questions", "is_custom")
    op.drop_column("quizzes", "is_custom")
