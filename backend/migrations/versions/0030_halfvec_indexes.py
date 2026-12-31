"""Vector indexes store half precision: about a third of the size, same recall (the columns keep full precision)

Building an index blocks writes to its table until it finishes; fine at this size. For a big table, build the new
index by hand first with CREATE INDEX CONCURRENTLY.

Revision ID: 0030
Revises: 0029
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0030"
down_revision: Union[str, Sequence[str], None] = "0029"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("chunks", "library_chunks")


def _rebuild(expression: str) -> None:
    for table in TABLES:
        op.execute(f"DROP INDEX IF EXISTS ix_{table}_embedding_hnsw")
        op.execute(f"CREATE INDEX ix_{table}_embedding_hnsw ON {table} USING hnsw ({expression})")


def upgrade() -> None:
    _rebuild("(embedding::halfvec(1024)) halfvec_cosine_ops")


def downgrade() -> None:
    _rebuild("embedding vector_cosine_ops")
