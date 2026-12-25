"""Normalize: real document link tables, ON DELETE CASCADE on every user foreign key, CHECK constraints

- summaries, quizzes, decks and study_plans kept the documents they came from as a JSON list of ids, which
  the database could not check. They become summary_documents / quiz_documents / deck_documents /
  plan_documents (parent + document foreign keys, both cascading, plus the order). A deleted document now
  drops out of those lists by itself. Ids that no longer point at a document are not carried over.
- Every user_id foreign key now cascades, so removing a user removes everything they own, in any order.
- Values that were only comments (statuses, roles, kinds, ratings) are now CHECK constraints, and
  minutes / sizes / token counts cannot be negative.

Revision ID: 0016
Revises: 0015
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: Union[str, Sequence[str], None] = "0015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (link table, parent table, parent column in the link table)
LINKS = [
    ("summary_documents", "summaries", "summary_id"),
    ("quiz_documents", "quizzes", "quiz_id"),
    ("deck_documents", "decks", "deck_id"),
    ("plan_documents", "study_plans", "plan_id"),
]
USER_TABLES = ["subscriptions", "usage_ledger", "documents", "conversations", "notes", "study_plans", "focus_sessions",
               "user_api_keys", "share_links", "summaries", "quizzes", "quiz_attempts", "decks", "cards", "reviews"]
CHECKS = [
    ("documents", "ck_documents_status", "status IN ('pending','processing','ready','failed')"),
    ("documents", "ck_documents_size", "size_bytes >= 0"),
    ("messages", "ck_messages_role", "role IN ('user','assistant')"),
    ("messages", "ck_messages_tokens", "tokens_in >= 0 AND tokens_out >= 0"),
    ("summaries", "ck_summaries_kind", "kind IN ('brief','detailed','study_guide','guide','past_paper','mind_map','audio')"),
    ("quizzes", "ck_quizzes_difficulty", "difficulty IN ('easy','medium','hard')"),
    ("quiz_questions", "ck_quiz_questions_type", "type IN ('mcq','tf','short')"),
    ("reviews", "ck_reviews_rating", "rating IN ('again','hard','good','easy')"),
    ("focus_sessions", "ck_focus_minutes", "minutes > 0"),
    ("study_plans", "ck_study_plans_minutes", "minutes_per_day > 0"),
    ("share_links", "ck_share_links_kind", "kind IN ('summary','note','deck')"),
    ("user_api_keys", "ck_user_api_keys_provider", "provider IN ('groq','gemini','openrouter')"),
]


def _user_fk(table: str, cascade: bool) -> None:
    name = f"{table}_user_id_fkey"
    op.drop_constraint(name, table, type_="foreignkey")
    op.create_foreign_key(name, table, "users", ["user_id"], ["id"], ondelete="CASCADE" if cascade else None)


def upgrade() -> None:
    for link, parent, col in LINKS:
        op.create_table(
            link,
            sa.Column(col, sa.String(36), sa.ForeignKey(f"{parent}.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("position", sa.Integer, nullable=False, server_default="0"),
        )
        op.create_index(f"ix_{link}_document_id", link, ["document_id"])
        # Carry the old lists over, in order, keeping only ids that still point at a document.
        op.execute(f"""
            INSERT INTO {link} ({col}, document_id, position)
            SELECT DISTINCT ON (p.id, e.doc) p.id, e.doc, (e.ord - 1)::int
            FROM {parent} p
            CROSS JOIN LATERAL json_array_elements_text(p.document_ids::json) WITH ORDINALITY AS e(doc, ord)
            JOIN documents d ON d.id = e.doc
            WHERE json_typeof(p.document_ids::json) = 'array'
            ORDER BY p.id, e.doc, e.ord
        """)
        op.drop_column(parent, "document_ids")

    for t in USER_TABLES:
        _user_fk(t, cascade=True)
    for table, name, expr in CHECKS:
        op.create_check_constraint(name, table, expr)


def downgrade() -> None:
    for table, name, _ in CHECKS:
        op.drop_constraint(name, table, type_="check")
    for t in USER_TABLES:
        _user_fk(t, cascade=False)
    for link, parent, col in LINKS:
        op.add_column(parent, sa.Column("document_ids", sa.JSON, nullable=True))
        op.execute(f"""
            UPDATE {parent} p SET document_ids = COALESCE(
                (SELECT json_agg(l.document_id ORDER BY l.position) FROM {link} l WHERE l.{col} = p.id), '[]'::json)
        """)
        op.alter_column(parent, "document_ids", nullable=False)
        op.drop_index(f"ix_{link}_document_id", table_name=link)
        op.drop_table(link)
