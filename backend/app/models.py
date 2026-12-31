import uuid
from datetime import date, datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON, BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy import false as sql_false
from sqlalchemy.ext.associationproxy import association_proxy
from sqlalchemy.ext.orderinglist import ordering_list
from sqlalchemy import text as sql_text  # aliased: Chunk has a column named `text`
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class Plan(Base):
    """Plan limits live in data, not code."""

    __tablename__ = "plans"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)  # free, student, pro, power
    name: Mapped[str] = mapped_column(String(64))
    monthly_token_cap: Mapped[int] = mapped_column(BigInteger)
    daily_request_cap: Mapped[int] = mapped_column(Integer)
    max_file_mb: Mapped[int] = mapped_column(Integer)
    max_documents: Mapped[int] = mapped_column(Integer)
    features: Mapped[list] = mapped_column(JSON, default=list)  # e.g. ["chat","quiz","notes_ai"]


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # JWT `sub`
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    plan_code: Mapped[str] = mapped_column(ForeignKey("plans.code"), default="free")
    level: Mapped[str | None] = mapped_column(String(16), nullable=True)  # default study level
    daily_goal_minutes: Mapped[int] = mapped_column(Integer, default=30, server_default="30")
    # Written by app/students.py from the verified sign-in email. Default: not a student.
    is_student: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sql_false())
    student_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    student_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    plan: Mapped[Plan] = relationship(lazy="joined")


class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    plan_code: Mapped[str] = mapped_column(ForeignKey("plans.code"))
    provider: Mapped[str | None] = mapped_column(String(32), nullable=True)  # paddle, lemonsqueezy, ...
    provider_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="active")
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UsageLedger(Base):
    """One row per metered call. Quota checks read this."""

    __tablename__ = "usage_ledger"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    feature: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(96))
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Numeric(12, 6), default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)

    # Quota checks run on every AI request: "this user's rows since the start of the day/month".
    __table_args__ = (Index("ix_usage_ledger_user_created", "user_id", "created_at"),)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("user_id", "sha256", name="uq_document_user_hash"),
        CheckConstraint("status IN ('pending','processing','ready','failed')", name="ck_documents_status"),
        CheckConstraint("size_bytes >= 0", name="ck_documents_size"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    extension: Mapped[str] = mapped_column(String(8))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_path: Mapped[str] = mapped_column(String(512))
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending, processing, ready, failed
    embedder: Mapped[str | None] = mapped_column(String(96), nullable=True)  # model that produced its vectors
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    subject: Mapped[str | None] = mapped_column(String(40), nullable=True)  # the student's own label, e.g. "Biology"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('user','assistant')", name="ck_messages_role"),
        CheckConstraint("tokens_in >= 0 AND tokens_out >= 0", name="ck_messages_tokens"),
        CheckConstraint("feedback IN ('up','wrong','unclear','off_source','other')", name="ck_messages_feedback"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSON, default=list)  # validated sources the answer cited
    kind: Mapped[str] = mapped_column(String(16), default="answer")  # answer | refusal | greeting | error
    suggestions: Mapped[list | None] = mapped_column(JSON, nullable=True)  # follow-up questions, generated on demand
    verification: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)  # {status, revised, unsupported}
    model: Mapped[str | None] = mapped_column(String(96), nullable=True)
    feedback: Mapped[str | None] = mapped_column(String(16), nullable=True)  # the student's rating: 'up', or what was wrong
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class Note(Base):
    __tablename__ = "notes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text, default="")  # markdown
    pinned: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now, index=True)


class StudyPlan(Base):
    __tablename__ = "study_plans"
    __table_args__ = (
        CheckConstraint("minutes_per_day > 0", name="ck_study_plans_minutes"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    exam_date: Mapped[date] = mapped_column(Date)
    minutes_per_day: Mapped[int] = mapped_column(Integer)
    # The documents it was made from: a real table (see StudyPlanDocument), so a deleted document drops out
    # of it and the database keeps it consistent. `document_ids` reads and assigns plain lists of ids.
    doc_links: Mapped[list["StudyPlanDocument"]] = relationship(
        "StudyPlanDocument", cascade="all, delete-orphan", lazy="selectin", order_by="StudyPlanDocument.position",
        collection_class=ordering_list("position"))
    document_ids = association_proxy("doc_links", "document_id", creator=lambda d: StudyPlanDocument(document_id=d))
    topics: Mapped[list] = mapped_column(JSON, default=list)  # [{name, weight}]
    days: Mapped[list] = mapped_column(JSON, default=list)  # [{date, minutes, tasks: [{id, kind, text, done}]}]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class FocusSession(Base):
    __tablename__ = "focus_sessions"
    __table_args__ = (
        CheckConstraint("minutes > 0", name="ck_focus_minutes"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    plan_id: Mapped[str | None] = mapped_column(ForeignKey("study_plans.id", ondelete="SET NULL"), nullable=True)
    task_id: Mapped[str | None] = mapped_column(String(16), nullable=True)  # plan task id e.g. "3-0"
    label: Mapped[str] = mapped_column(String(200), default="Focus session")
    minutes: Mapped[int] = mapped_column(Integer)  # completed duration
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class UserApiKey(Base):
    """A student's own LLM provider key (bring your own key), Fernet-encrypted. See app/llm/byo.py."""
    __tablename__ = "user_api_keys"
    __table_args__ = (
        UniqueConstraint("user_id", "provider", name="uq_user_api_key_provider"),
        CheckConstraint("provider IN ('groq','gemini','openrouter')", name="ck_user_api_keys_provider"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(16))  # groq | gemini | openrouter
    key_encrypted: Mapped[str] = mapped_column(Text)
    hint: Mapped[str] = mapped_column(String(8))  # last 4 characters, for display
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ShareLink(Base):
    """A read-only public link to a summary, note or flashcard deck. Deleting the row stops sharing."""
    __tablename__ = "share_links"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "item_id", name="uq_share_link_item"),
        CheckConstraint("kind IN ('summary','note','deck')", name="ck_share_links_kind"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    token: Mapped[str] = mapped_column(String(32), unique=True)  # unguessable, from secrets.token_urlsafe
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # summary | note | deck
    item_id: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Summary(Base):
    __tablename__ = "summaries"
    __table_args__ = (
        CheckConstraint("kind IN ('brief','detailed','study_guide','guide','past_paper','mind_map','audio','predicted')", name="ck_summaries_kind"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16))  # brief | detailed | study_guide
    # The documents it was made from: a real table (see SummaryDocument), so a deleted document drops out
    # of it and the database keeps it consistent. `document_ids` reads and assigns plain lists of ids.
    doc_links: Mapped[list["SummaryDocument"]] = relationship(
        "SummaryDocument", cascade="all, delete-orphan", lazy="selectin", order_by="SummaryDocument.position",
        collection_class=ordering_list("position"))
    document_ids = association_proxy("doc_links", "document_id", creator=lambda d: SummaryDocument(document_id=d))
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)  # kind + documents' content hashes: cache key
    content: Mapped[str] = mapped_column(Text)  # markdown with [n] citations
    sources: Mapped[list] = mapped_column(JSON, default=list)  # [{n, document_id, chunk_id, filename, page, heading}]
    sections_used: Mapped[int] = mapped_column(Integer)
    sections_total: Mapped[int] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(String(96), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class Quiz(Base):
    __tablename__ = "quizzes"
    __table_args__ = (
        CheckConstraint("difficulty IN ('easy','medium','hard')", name="ck_quizzes_difficulty"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    difficulty: Mapped[str] = mapped_column(String(16))  # easy | medium | hard
    is_custom: Mapped[bool] = mapped_column(default=False)
    # The documents it was made from: a real table (see QuizDocument), so a deleted document drops out
    # of it and the database keeps it consistent. `document_ids` reads and assigns plain lists of ids.
    doc_links: Mapped[list["QuizDocument"]] = relationship(
        "QuizDocument", cascade="all, delete-orphan", lazy="selectin", order_by="QuizDocument.position",
        collection_class=ordering_list("position"))
    document_ids = association_proxy("doc_links", "document_id", creator=lambda d: QuizDocument(document_id=d))
    requested: Mapped[int] = mapped_column(Integer)  # questions asked for (may exceed those produced)
    model: Mapped[str | None] = mapped_column(String(96), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class QuizQuestion(Base):
    __tablename__ = "quiz_questions"
    __table_args__ = (
        CheckConstraint("type IN ('mcq','tf','short')", name="ck_quiz_questions_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    quiz_id: Mapped[str] = mapped_column(ForeignKey("quizzes.id", ondelete="CASCADE"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(8))  # mcq | tf | short
    question: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON, default=list)  # mcq only (already shuffled)
    answer: Mapped[str] = mapped_column(Text)  # mcq: option index "0".."3"; tf: "true"/"false"; short: expected answer
    key_points: Mapped[list] = mapped_column(JSON, default=list)  # short only
    explanation: Mapped[str] = mapped_column(Text, default="")
    topic: Mapped[str] = mapped_column(String(120), default="")
    is_custom: Mapped[bool] = mapped_column(default=False)
    source: Mapped[dict] = mapped_column(JSON, default=dict)  # document_id, filename, page, heading, quote


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    quiz_id: Mapped[str] = mapped_column(ForeignKey("quizzes.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    score: Mapped[int] = mapped_column(Integer)
    graded: Mapped[int] = mapped_column(Integer)  # questions graded (excludes ungraded short answers)
    total: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class QuizAnswer(Base):
    __tablename__ = "quiz_answers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    attempt_id: Mapped[str] = mapped_column(ForeignKey("quiz_attempts.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("quiz_questions.id", ondelete="CASCADE"), index=True)
    response: Mapped[str] = mapped_column(Text)
    correct: Mapped[bool | None] = mapped_column(nullable=True)  # None = could not be graded yet
    feedback: Mapped[str] = mapped_column(Text, default="")
    graded_by: Mapped[str] = mapped_column(String(8), default="auto")  # auto | llm | pending


class QuizBookmark(Base):
    __tablename__ = "quiz_bookmarks"
    __table_args__ = (UniqueConstraint("user_id", "question_id", name="uq_quiz_bookmark_user_question"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("quiz_questions.id", ondelete="CASCADE"), index=True)
    note: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Deck(Base):
    __tablename__ = "decks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    # The documents it was made from: a real table (see DeckDocument), so a deleted document drops out
    # of it and the database keeps it consistent. `document_ids` reads and assigns plain lists of ids.
    doc_links: Mapped[list["DeckDocument"]] = relationship(
        "DeckDocument", cascade="all, delete-orphan", lazy="selectin", order_by="DeckDocument.position",
        collection_class=ordering_list("position"))
    document_ids = association_proxy("doc_links", "document_id", creator=lambda d: DeckDocument(document_id=d))
    model: Mapped[str | None] = mapped_column(String(96), nullable=True)
    share_token: Mapped[str | None] = mapped_column(String(36), nullable=True, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class Card(Base):
    __tablename__ = "cards"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    deck_id: Mapped[str] = mapped_column(ForeignKey("decks.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)  # denormalised for fast due queries
    ordinal: Mapped[int] = mapped_column(Integer)
    front: Mapped[str] = mapped_column(Text)
    back: Mapped[str] = mapped_column(Text)
    topic: Mapped[str] = mapped_column(String(120), default="")
    source: Mapped[dict] = mapped_column(JSON, default=dict)  # empty for manually added cards
    # Spaced-repetition state (SM-2)
    ease: Mapped[float] = mapped_column(Numeric(4, 2), default=2.5)
    interval_days: Mapped[int] = mapped_column(Integer, default=0)
    repetitions: Mapped[int] = mapped_column(Integer, default=0)
    lapses: Mapped[int] = mapped_column(Integer, default=0)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint("rating IN ('again','hard','good','easy')", name="ck_reviews_rating"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    card_id: Mapped[str] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    rating: Mapped[str] = mapped_column(String(8))  # again | hard | good | easy
    prev_interval_days: Mapped[int] = mapped_column(Integer)
    new_interval_days: Mapped[int] = mapped_column(Integer)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class StudySession(Base):
    __tablename__ = "study_sessions"
    __table_args__ = (
        CheckConstraint("duration_seconds > 0", name="ck_study_sessions_duration"),
        CheckConstraint("activity_type IN ('quiz','flashcards','notes','focus')", name="ck_study_sessions_activity"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    activity_type: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    duration_seconds: Mapped[int] = mapped_column(Integer)
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        # Postgres-only retrieval indexes (kept in sync with migrations 0001 and 0030). Half precision: a third of
        # the size. app/retrieval.py must use the same cast, and it scores the rows found with the full vectors.
        Index("ix_chunks_embedding_hnsw", sql_text("(embedding::halfvec(1024)) halfvec_cosine_ops"),
              postgresql_using="hnsw").ddl_if(dialect="postgresql"),
        Index("ix_chunks_text_fts", sql_text("to_tsvector('simple', text)"),
              postgresql_using="gin").ddl_if(dialect="postgresql"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)  # page or slide number
    heading: Mapped[str | None] = mapped_column(String(255), nullable=True)
    embedding = mapped_column(Vector(1024).with_variant(JSON, "sqlite"), nullable=True)


class StudyPlanDocument(Base):
    __tablename__ = "plan_documents"

    plan_id: Mapped[str] = mapped_column(ForeignKey("study_plans.id", ondelete="CASCADE"), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True, index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)


class SummaryDocument(Base):
    __tablename__ = "summary_documents"

    summary_id: Mapped[str] = mapped_column(ForeignKey("summaries.id", ondelete="CASCADE"), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True, index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)


class QuizDocument(Base):
    __tablename__ = "quiz_documents"

    quiz_id: Mapped[str] = mapped_column(ForeignKey("quizzes.id", ondelete="CASCADE"), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True, index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)


class DeckDocument(Base):
    __tablename__ = "deck_documents"

    deck_id: Mapped[str] = mapped_column(ForeignKey("decks.id", ondelete="CASCADE"), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True, index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)


class Highlight(Base):
    __tablename__ = "highlights"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    color: Mapped[str] = mapped_column(String(20), default="yellow")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_or_chunk: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class LibrarySource(Base):
    """A shared, open-licensed reference text (a Wikipedia article, an MDN page...). Not owned by any student."""
    __tablename__ = "library_sources"
    __table_args__ = (
        CheckConstraint("status IN ('pending','ready','failed')", name="ck_library_sources_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    slug: Mapped[str] = mapped_column(String(120), unique=True)  # stable id from the curated list
    kind: Mapped[str] = mapped_column(String(24))  # wikipedia | markdown
    title: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(40), index=True)
    url: Mapped[str] = mapped_column(String(512))  # where the text came from, shown to students
    license: Mapped[str] = mapped_column(String(40))  # e.g. "CC BY-SA 4.0"
    license_url: Mapped[str] = mapped_column(String(512))
    attribution: Mapped[str] = mapped_column(String(255))
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class LibraryChunk(Base):
    __tablename__ = "library_chunks"
    __table_args__ = (
        Index("ix_library_chunks_embedding_hnsw", sql_text("(embedding::halfvec(1024)) halfvec_cosine_ops"),
              postgresql_using="hnsw").ddl_if(dialect="postgresql"),
        Index("ix_library_chunks_text_fts", sql_text("to_tsvector('simple', text)"),
              postgresql_using="gin").ddl_if(dialect="postgresql"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    source_id: Mapped[str] = mapped_column(ForeignKey("library_sources.id", ondelete="CASCADE"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    heading: Mapped[str | None] = mapped_column(String(255), nullable=True)
    embedding = mapped_column(Vector(1024).with_variant(JSON, "sqlite"), nullable=True)
