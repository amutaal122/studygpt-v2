import logging
from collections import defaultdict
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import studytime
from app.auth import get_current_user
from app.chat import study_gate
from app.config import Settings, get_settings
from app.db import get_session
from app.entitlements import record_usage, require_feature
from app.llm.base import AllProvidersUnavailable, ProviderError
from app.llm.byo import user_router
from app.llm.factory import get_router
from app.llm.router import LLMRouter
from app.models import Card, Deck, Quiz, QuizAnswer, QuizAttempt, QuizBookmark, QuizQuestion, User
from app.levels import Level
from app.quiz.generate import NoContent, QuizGenerationFailed, generate_quiz
from app.quiz.grade import Grade, correct_answer_text, grade_auto, grade_short_batch
from app.ratelimit import get_limiter
from app.routers.chat import get_llm_router

log = logging.getLogger("studygpt.quiz")
router = APIRouter(prefix="/quizzes", tags=["quizzes"])

WEAK_BELOW = 0.6  # accuracy under this marks a topic as weak


class QuizRequest(BaseModel):
    document_ids: list[str] | None = Field(default=None, max_length=20)
    n_questions: int = Field(default=5, ge=1, le=20)
    types: list[Literal["mcq", "tf", "short"]] = Field(default_factory=lambda: ["mcq", "tf"], min_length=1, max_length=3)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    level: Level | None = None


class AnswerIn(BaseModel):
    question_id: str
    response: str = Field(default="", max_length=2000)  # mcq: option index "0".."3"; tf: "true"/"false"; short: text


class SubmitRequest(BaseModel):
    answers: list[AnswerIn] = Field(max_length=50)
    # Retake: grade only these questions (for example the ones missed last time). Default: the whole quiz.
    only: list[str] | None = Field(default=None, min_length=1, max_length=50)


def _public_question(q: QuizQuestion) -> dict:
    """What the student sees BEFORE submitting: no answer, explanation or source quote."""
    return {"id": q.id, "ordinal": q.ordinal, "type": q.type, "question": q.question,
            "options": q.options, "topic": q.topic}


def _quiz_out(quiz: Quiz, questions: list[QuizQuestion]) -> dict:
    return {"id": quiz.id, "title": quiz.title, "difficulty": quiz.difficulty, "requested": quiz.requested,
            "count": len(questions), "created_at": quiz.created_at,
            "questions": [_public_question(q) for q in sorted(questions, key=lambda x: x.ordinal)]}


async def _owned_quiz(session: AsyncSession, user: User, quiz_id: str) -> Quiz:
    quiz = await session.get(Quiz, quiz_id)
    if quiz is None or quiz.user_id != user.id:  # same 404 for missing and foreign
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quiz not found")
    return quiz


async def _questions(session: AsyncSession, quiz_id: str) -> list[QuizQuestion]:
    rows = await session.execute(select(QuizQuestion).where(QuizQuestion.quiz_id == quiz_id)
                                 .order_by(QuizQuestion.ordinal))
    return list(rows.scalars().all())


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_quiz(req: QuizRequest, user: User = Depends(require_feature("quiz")),
                      session: AsyncSession = Depends(get_session), llm: LLMRouter = Depends(get_llm_router)):
    """Generate a quiz from the student's processed documents. Answers are not returned here."""
    try:
        quiz, questions = await generate_quiz(session, user.id, llm, document_ids=req.document_ids,
                                              n_questions=req.n_questions, types=list(dict.fromkeys(req.types)),
                                              difficulty=req.difficulty, level=req.level or user.level)
    except NoContent:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "No processed document content to build a quiz from. Upload a document and wait "
                            "until it is ready.")
    except AllProvidersUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The AI service is busy. Please try again in a minute.")
    except QuizGenerationFailed as e:
        log.warning("quiz generation failed: %s", e)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not generate reliable questions from this content. "
                                                         "Try again or choose a different document.")
    return _quiz_out(quiz, questions)


@router.get("")
async def list_quizzes(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    rows = await session.execute(select(Quiz).where(Quiz.user_id == user.id).order_by(Quiz.created_at.desc()).limit(100))
    return [{"id": q.id, "title": q.title, "difficulty": q.difficulty, "created_at": q.created_at}
            for q in rows.scalars().all()]


class DifficultyStats(BaseModel):
    attempts: int
    avg_score: float
    trend: Literal["up", "down", "stable"] | None


class DifficultyRecommendation(BaseModel):
    recommended: Literal["easy", "medium", "hard"]
    reason: str
    by_difficulty: dict[str, DifficultyStats]


_LEVELS: list[Literal["easy", "medium", "hard"]] = ["easy", "medium", "hard"]


def _trend(scores: list[float]) -> Literal["up", "down", "stable"] | None:
    if len(scores) < 2:
        return None
    mid = len(scores) // 2
    first_half = sum(scores[:mid]) / mid
    second_half = sum(scores[mid:]) / (len(scores) - mid)
    diff = second_half - first_half
    if diff > 5:
        return "up"
    if diff < -5:
        return "down"
    return "stable"


@router.get("/difficulty-recommendation")
async def difficulty_recommendation(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> DifficultyRecommendation:
    by_diff: dict[str, list[float]] = {"easy": [], "medium": [], "hard": []}
    for diff in _LEVELS:
        rows = (await session.execute(
            select(QuizAttempt.score, QuizAttempt.graded)
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .where(Quiz.user_id == user.id, Quiz.difficulty == diff, QuizAttempt.graded > 0)
            .order_by(QuizAttempt.created_at.desc())
            .limit(10)
        )).all()
        by_diff[diff] = [round(100 * s / g, 1) for s, g in reversed(rows)]  # oldest first, so "up" means improving

    stats: dict[str, DifficultyStats] = {}
    for diff in _LEVELS:
        scores = by_diff[diff]
        stats[diff] = DifficultyStats(
            attempts=len(scores),
            avg_score=round(sum(scores) / len(scores), 1) if scores else 0,
            trend=_trend(scores),
        )

    total_attempts = sum(s.attempts for s in stats.values())
    if total_attempts == 0:
        return DifficultyRecommendation(recommended="easy", reason="No quiz history yet — start with easy!", by_difficulty=stats)

    current: Literal["easy", "medium", "hard"] = "easy"
    for diff in _LEVELS:
        if stats[diff].attempts > 0:
            current = diff

    avg = stats[current].avg_score
    idx = _LEVELS.index(current)

    if avg >= 85 and idx < 2:
        rec = _LEVELS[idx + 1]
        reason = f"You're scoring {avg}% on {current} — try {rec}!"
    elif avg < 50 and idx > 0:
        rec = _LEVELS[idx - 1]
        reason = f"You're scoring {avg}% on {current} — build confidence with {rec} first."
    else:
        rec = current
        reason = f"You're scoring {avg}% on {current} — keep practicing at this level."

    return DifficultyRecommendation(recommended=rec, reason=reason, by_difficulty=stats)


@router.get("/weak-topics")
async def weak_topics(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """Topics the student keeps getting wrong, across all their graded answers (weakest first)."""
    rows = (await session.execute(
        select(QuizQuestion.topic, QuizAnswer.correct)
        .join(QuizQuestion, QuizQuestion.id == QuizAnswer.question_id)
        .join(QuizAttempt, QuizAttempt.id == QuizAnswer.attempt_id)
        .where(QuizAttempt.user_id == user.id, QuizAnswer.correct.is_not(None)).limit(10000)
    )).all()
    agg: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for topic, correct in rows:
        agg[topic][1] += 1
        agg[topic][0] += int(bool(correct))
    out = [{"topic": t, "correct": c, "total": n, "accuracy": round(c / n, 3), "weak": c / n < WEAK_BELOW}
           for t, (c, n) in agg.items()]
    return sorted(out, key=lambda x: (x["accuracy"], -x["total"]))


class _TopicAnalytics(BaseModel):
    topic: str
    correct: int
    total: int
    accuracy: float
    trend: str  # improving | declining | stable


class _DifficultyBucket(BaseModel):
    attempts: int
    avg_score: float


class _ScorePoint(BaseModel):
    date: str
    score: float
    quiz_title: str


class AnalyticsOut(BaseModel):
    attempts_total: int
    average_score: float
    best_score: float
    scores_over_time: list[_ScorePoint]
    by_difficulty: dict[str, _DifficultyBucket]
    by_topic: list[_TopicAnalytics]
    recent_streaks: dict[str, int]


@router.get("/analytics")
async def quiz_analytics(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """Detailed quiz performance analytics across all attempts."""
    attempts = list((await session.execute(
        select(QuizAttempt).where(QuizAttempt.user_id == user.id).order_by(QuizAttempt.created_at)
    )).scalars().all())

    if not attempts:
        return AnalyticsOut(
            attempts_total=0, average_score=0, best_score=0, scores_over_time=[],
            by_difficulty={}, by_topic=[], recent_streaks={"current_correct": 0, "best_correct": 0},
        )

    quiz_ids = list({a.quiz_id for a in attempts})
    quizzes_rows = (await session.execute(select(Quiz).where(Quiz.id.in_(quiz_ids)))).scalars().all()
    quiz_map = {q.id: q for q in quizzes_rows}

    percentages = []
    scores_over_time: list[dict] = []
    for a in attempts:
        pct = round(100 * a.score / a.graded, 1) if a.graded else 0.0
        percentages.append(pct)
        q = quiz_map.get(a.quiz_id)
        scores_over_time.append({
            "date": studytime.local_date(a.created_at).isoformat(),
            "score": pct,
            "quiz_title": q.title if q else "Unknown",
        })

    by_diff: dict[str, list[float]] = defaultdict(list)
    for a in attempts:
        q = quiz_map.get(a.quiz_id)
        if q:
            pct = round(100 * a.score / a.graded, 1) if a.graded else 0.0
            by_diff[q.difficulty].append(pct)
    by_difficulty = {
        d: {"attempts": len(scores), "avg_score": round(sum(scores) / len(scores), 1)}
        for d, scores in by_diff.items()
    }

    attempt_ids = [a.id for a in attempts]
    answer_rows = (await session.execute(
        select(QuizAnswer.question_id, QuizAnswer.correct, QuizAnswer.attempt_id)
        .where(QuizAnswer.attempt_id.in_(attempt_ids), QuizAnswer.correct.is_not(None))
    )).all()

    question_ids = list({r[0] for r in answer_rows})
    if question_ids:
        q_rows = (await session.execute(
            select(QuizQuestion.id, QuizQuestion.topic).where(QuizQuestion.id.in_(question_ids))
        )).all()
        q_topic = {qid: topic for qid, topic in q_rows}
    else:
        q_topic = {}

    attempt_order = {a.id: i for i, a in enumerate(attempts)}
    topic_answers: dict[str, list[bool]] = defaultdict(list)
    sorted_answers = sorted(answer_rows, key=lambda r: attempt_order.get(r[2], 0))
    for qid, correct, _aid in sorted_answers:
        topic = q_topic.get(qid, "")
        topic_answers[topic].append(bool(correct))

    by_topic: list[dict] = []
    for topic, answers in topic_answers.items():
        total = len(answers)
        correct_count = sum(answers)
        accuracy = round(correct_count / total, 3) if total else 0
        if len(answers) >= 10:
            recent = answers[-5:]
            prior = answers[-10:-5]
            recent_acc = sum(recent) / 5
            prior_acc = sum(prior) / 5
            trend = "improving" if recent_acc > prior_acc else ("declining" if recent_acc < prior_acc else "stable")
        else:
            trend = "stable"
        by_topic.append({"topic": topic, "correct": correct_count, "total": total, "accuracy": accuracy, "trend": trend})
    by_topic.sort(key=lambda x: (-x["accuracy"], -x["total"]))

    all_correct = [bool(c) for _, c, _ in sorted_answers]
    current = 0
    for v in reversed(all_correct):
        if v:
            current += 1
        else:
            break
    best = run = 0
    for v in all_correct:
        if v:
            run += 1
            best = max(best, run)
        else:
            run = 0

    return AnalyticsOut(
        attempts_total=len(attempts),
        average_score=round(sum(percentages) / len(percentages), 1),
        best_score=max(percentages),
        scores_over_time=scores_over_time,
        by_difficulty=by_difficulty,
        by_topic=by_topic,
        recent_streaks={"current_correct": current, "best_correct": best},
    )


# --- Bookmarks ---


class BookmarkBody(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


@router.post("/bookmarks/{question_id}", status_code=status.HTTP_201_CREATED)
async def bookmark_question(question_id: str, body: BookmarkBody | None = None,
                            user: User = Depends(get_current_user),
                            session: AsyncSession = Depends(get_session)):
    q = (await session.execute(select(QuizQuestion.id).join(Quiz, Quiz.id == QuizQuestion.quiz_id).where(
        QuizQuestion.id == question_id, Quiz.user_id == user.id))).scalar_one_or_none()
    if q is None:  # same 404 for missing and foreign: the bookmark list shows answers
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    existing = (await session.execute(
        select(QuizBookmark).where(QuizBookmark.user_id == user.id, QuizBookmark.question_id == question_id)
    )).scalar_one_or_none()
    note = body.note if body else None
    if existing:
        existing.note = note
        await session.commit()
        return {"id": existing.id, "question_id": question_id, "note": existing.note, "created_at": existing.created_at}
    bm = QuizBookmark(user_id=user.id, question_id=question_id, note=note)
    session.add(bm)
    await session.commit()
    return {"id": bm.id, "question_id": question_id, "note": bm.note, "created_at": bm.created_at}


@router.delete("/bookmarks/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unbookmark_question(question_id: str, user: User = Depends(get_current_user),
                              session: AsyncSession = Depends(get_session)):
    bm = (await session.execute(
        select(QuizBookmark).where(QuizBookmark.user_id == user.id, QuizBookmark.question_id == question_id)
    )).scalar_one_or_none()
    if bm:
        await session.delete(bm)
        await session.commit()


@router.get("/bookmarks")
async def list_bookmarks(user: User = Depends(get_current_user),
                         session: AsyncSession = Depends(get_session),
                         limit: int = 50, offset: int = 0):
    rows = (await session.execute(
        select(QuizBookmark, QuizQuestion, Quiz.title)
        .join(QuizQuestion, QuizQuestion.id == QuizBookmark.question_id)
        .join(Quiz, Quiz.id == QuizQuestion.quiz_id)
        .where(QuizBookmark.user_id == user.id)
        .order_by(QuizBookmark.created_at.desc())
        .limit(min(limit, 100)).offset(offset)
    )).all()
    return [
        {
            "id": bm.id, "note": bm.note, "created_at": bm.created_at,
            "question": {
                "id": q.id, "type": q.type, "question": q.question,
                "options": q.options, "answer": q.answer, "topic": q.topic,
                "explanation": q.explanation,
            },
            "quiz_title": quiz_title,
        }
        for bm, q, quiz_title in rows
    ]


# --- Custom quiz schemas ---

class CustomQuestionIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    type: Literal["mcq", "true_false", "short_answer"]
    choices: list[str] | None = None
    correct_answer: str = Field(min_length=1, max_length=2000)
    topic: str | None = None

    @model_validator(mode="after")
    def _validate_mcq(self):
        if self.type == "mcq":
            if not self.choices or len(self.choices) < 2:
                raise ValueError("MCQ questions need at least 2 choices")
            if len(self.choices) > 6:
                raise ValueError("MCQ questions allow at most 6 choices")
            if self.correct_answer not in self.choices:
                raise ValueError("correct_answer must be one of the choices")
        return self


class CustomQuizCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    questions: list[CustomQuestionIn] = Field(min_length=1, max_length=50)


class CustomQuizUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    questions: list[CustomQuestionIn] = Field(min_length=1, max_length=50)


def _map_type(t: str) -> str:
    return {"mcq": "mcq", "true_false": "tf", "short_answer": "short"}[t]


def _custom_quiz_out(quiz: Quiz, questions: list[QuizQuestion]) -> dict:
    return {
        "id": quiz.id, "title": quiz.title, "is_custom": True,
        "count": len(questions), "created_at": quiz.created_at,
        "questions": [
            {"id": q.id, "ordinal": q.ordinal, "type": q.type, "question": q.question,
             "options": q.options, "topic": q.topic, "answer": q.answer}
            for q in sorted(questions, key=lambda x: x.ordinal)
        ],
    }


def _custom_fields(q: CustomQuestionIn) -> dict:
    """The stored form of a student's own question."""
    db_type = _map_type(q.type)
    if db_type == "mcq":
        answer = str(q.choices.index(q.correct_answer))  # type: ignore[union-attr]
    elif db_type == "tf":
        answer = q.correct_answer.lower()
    else:
        answer = q.correct_answer
    return {"type": db_type, "question": q.text, "options": (q.choices or []) if db_type == "mcq" else [],
            "answer": answer, "topic": q.topic or ""}


async def get_gate_router(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session),
                          settings: Settings = Depends(get_settings)) -> LLMRouter:
    """get_llm_router without its "no provider" error: writing a quiz needs a model only when it is checked."""
    return await user_router(session, user.id, settings) or get_router(settings)


GATE_CHARS = 4000  # questions are checked together, about one chat message's worth per call
GATE_ITEMS = 8  # and only a few at a time: one off-topic question is easy to miss among many


async def _require_study(session: AsyncSession, user: User, llm: LLMRouter, settings: Settings, limiter,
                         questions: list[CustomQuestionIn]) -> None:
    """The study-only check on a student's own question text and expected answers."""
    if not settings.study_only or not questions:
        return
    await require_feature("quiz")(user, session, settings, limiter)  # the check is an AI call
    batches: list[list[str]] = []
    for q in questions:
        item = f"Question: {q.text}\nAnswer: {q.correct_answer}"
        if batches and len(batches[-1]) < GATE_ITEMS and sum(map(len, batches[-1])) + len(item) < GATE_CHARS:
            batches[-1].append(item)
        else:
            batches.append([item])
    for batch in ("\n\n".join(items) for items in batches):
        calls: list = []
        try:
            label = await study_gate.classify(llm, "Quiz questions I wrote to revise:\n" + batch, [], calls)
        except study_gate.GateUnavailable:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, study_gate.UNAVAILABLE)
        finally:
            for c in calls:
                await record_usage(session, user.id, "gate", c.model, c.usage.tokens_in, c.usage.tokens_out)
        if label != "study":
            texts = study_gate.NEEDS_HELP if label == "needs_help" else study_gate.OFF_TOPIC
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, study_gate.in_language(texts, batch))


@router.post("/custom", status_code=status.HTTP_201_CREATED)
async def create_custom_quiz(req: CustomQuizCreate, user: User = Depends(get_current_user),
                             session: AsyncSession = Depends(get_session), llm: LLMRouter = Depends(get_gate_router),
                             settings: Settings = Depends(get_settings), limiter=Depends(get_limiter)):
    await _require_study(session, user, llm, settings, limiter, req.questions)
    quiz = Quiz(user_id=user.id, title=req.title, difficulty="medium", requested=len(req.questions), is_custom=True)
    session.add(quiz)
    await session.flush()
    questions = [QuizQuestion(quiz_id=quiz.id, ordinal=i, is_custom=True, **_custom_fields(q))
                 for i, q in enumerate(req.questions)]
    session.add_all(questions)
    await session.commit()
    return _custom_quiz_out(quiz, questions)


@router.get("/custom")
async def list_custom_quizzes(user: User = Depends(get_current_user),
                              session: AsyncSession = Depends(get_session)):
    rows = await session.execute(
        select(Quiz).where(Quiz.user_id == user.id, Quiz.is_custom.is_(True))
        .order_by(Quiz.created_at.desc()).limit(100)
    )
    return [{"id": q.id, "title": q.title, "is_custom": True, "created_at": q.created_at}
            for q in rows.scalars().all()]


@router.put("/custom/{quiz_id}")
async def update_custom_quiz(quiz_id: str, req: CustomQuizUpdate,
                             user: User = Depends(get_current_user),
                             session: AsyncSession = Depends(get_session), llm: LLMRouter = Depends(get_gate_router),
                             settings: Settings = Depends(get_settings), limiter=Depends(get_limiter)):
    """Questions whose wording, choices and answer are unchanged keep their row, and with it the student's past
    answers and bookmarks. Only new or changed ones are replaced (and checked)."""
    quiz = await _owned_quiz(session, user, quiz_id)
    if not quiz.is_custom:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only custom quizzes can be edited")
    old: dict[tuple, list[QuizQuestion]] = defaultdict(list)
    for q in await _questions(session, quiz.id):
        old[(q.type, q.question, tuple(q.options), q.answer)].append(q)
    matched = []
    for item in req.questions:
        fields = _custom_fields(item)
        same = old.get((fields["type"], fields["question"], tuple(fields["options"]), fields["answer"]))
        matched.append((item, fields, same.pop(0) if same else None))
    await _require_study(session, user, llm, settings, limiter, [item for item, _, kept in matched if kept is None])

    quiz.title = req.title
    quiz.requested = len(req.questions)
    removed = [q.id for rest in old.values() for q in rest]
    if removed:
        await session.execute(delete(QuizQuestion).where(QuizQuestion.id.in_(removed)))
    questions = []
    for i, (_, fields, q) in enumerate(matched):
        if q is None:
            q = QuizQuestion(quiz_id=quiz.id, ordinal=i, is_custom=True, **fields)
            session.add(q)
        else:
            q.ordinal, q.topic = i, fields["topic"]
        questions.append(q)
    await session.commit()
    return _custom_quiz_out(quiz, questions)


@router.get("/{quiz_id}")
async def get_quiz(quiz_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    quiz = await _owned_quiz(session, user, quiz_id)
    return _quiz_out(quiz, await _questions(session, quiz.id))


@router.get("/{quiz_id}/attempts")
async def list_attempts(quiz_id: str, user: User = Depends(get_current_user),
                        session: AsyncSession = Depends(get_session)):
    quiz = await _owned_quiz(session, user, quiz_id)
    rows = await session.execute(select(QuizAttempt).where(QuizAttempt.quiz_id == quiz.id)
                                 .order_by(QuizAttempt.created_at.desc()))
    return [{"id": a.id, "score": a.score, "graded": a.graded, "total": a.total, "created_at": a.created_at}
            for a in rows.scalars().all()]


@router.post("/{quiz_id}/submit")
async def submit(quiz_id: str, req: SubmitRequest, user: User = Depends(get_current_user),
                 session: AsyncSession = Depends(get_session), llm: LLMRouter = Depends(get_llm_router),
                 settings: Settings = Depends(get_settings), limiter=Depends(get_limiter)):
    """Grade a full attempt. Unanswered questions count as wrong. Short answers need the LLM; if it is
    unavailable they are returned as ungraded ('pending') and excluded from the score."""
    quiz = await _owned_quiz(session, user, quiz_id)
    questions = await _questions(session, quiz.id)
    if req.only is not None:
        wanted = set(req.only)
        if not wanted <= {q.id for q in questions}:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Question that is not in this quiz")
        questions = [q for q in questions if q.id in wanted]
    by_id = {q.id: q for q in questions}
    given: dict[str, str] = {}
    for a in req.answers:
        if a.question_id not in by_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Answer for a question that is not in this quiz")
        if a.question_id in given:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Duplicate answer for the same question")
        given[a.question_id] = a.response

    grades: dict[str, Grade] = {}
    short_items = []
    for q in questions:
        resp = given.get(q.id, "")
        if q.type == "short":
            if resp.strip():
                short_items.append((q, resp))
            else:
                grades[q.id] = Grade(False, "No answer given.", "auto")
        else:
            grades[q.id] = grade_auto(q, resp)

    if short_items:
        # Only LLM grading needs quota; MCQ/TF submits never fail on it.
        await require_feature("quiz")(user, session, settings, limiter)
        try:
            llm_grades, comp = await grade_short_batch(llm, short_items)
            if comp is not None:
                await record_usage(session, user.id, "quiz", comp.model, comp.usage.tokens_in, comp.usage.tokens_out)
        except (AllProvidersUnavailable, ProviderError):
            llm_grades = {}
        for q, _ in short_items:
            grades[q.id] = llm_grades.get(q.id) or Grade(None, "Could not be graded right now. Try again later.", "pending")

    graded = [g for g in grades.values() if g.correct is not None]
    attempt = QuizAttempt(quiz_id=quiz.id, user_id=user.id, score=sum(1 for g in graded if g.correct),
                          graded=len(graded), total=len(questions))
    session.add(attempt)
    await session.flush()
    session.add_all(QuizAnswer(attempt_id=attempt.id, question_id=q.id, response=given.get(q.id, ""),
                               correct=grades[q.id].correct, feedback=grades[q.id].feedback,
                               graded_by=grades[q.id].graded_by) for q in questions)
    await session.commit()

    return _report(attempt, questions, {q.id: (given.get(q.id, ""), grades[q.id]) for q in questions})


def _report(attempt: QuizAttempt, questions: list[QuizQuestion], answers: dict[str, tuple[str, Grade]]) -> dict:
    """The graded view of an attempt: per-question results, per-topic accuracy and weak topics."""
    topics: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    results = []
    for q in questions:
        resp, g = answers[q.id]
        if g.correct is not None:
            topics[q.topic][1] += 1
            topics[q.topic][0] += int(g.correct)
        results.append({"question_id": q.id, "ordinal": q.ordinal, "type": q.type, "question": q.question,
                        "options": q.options, "your_response": resp, "correct": g.correct,
                        "correct_answer": correct_answer_text(q), "explanation": q.explanation,
                        "feedback": g.feedback, "graded_by": g.graded_by, "topic": q.topic, "source": q.source})
    by_topic = [{"topic": t, "correct": c, "total": n, "accuracy": round(c / n, 3)} for t, (c, n) in topics.items()]
    return {"attempt_id": attempt.id, "quiz_id": attempt.quiz_id, "score": attempt.score, "graded": attempt.graded,
            "total": attempt.total, "pending": attempt.total - attempt.graded,
            "percentage": round(100 * attempt.score / attempt.graded, 1) if attempt.graded else None,
            "results": results, "by_topic": sorted(by_topic, key=lambda x: x["accuracy"]),
            "weak_topics": [t["topic"] for t in by_topic if t["accuracy"] < WEAK_BELOW]}


async def _owned_attempt(session: AsyncSession, user: User, quiz: Quiz, attempt_id: str):
    attempt = await session.get(QuizAttempt, attempt_id)
    if attempt is None or attempt.quiz_id != quiz.id or attempt.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attempt not found")
    rows = (await session.execute(select(QuizAnswer).where(QuizAnswer.attempt_id == attempt.id))).scalars().all()
    return attempt, {a.question_id: a for a in rows}


def _attempt_view(attempt: QuizAttempt, questions: list[QuizQuestion], answers: dict[str, QuizAnswer]) -> dict:
    qs = [q for q in questions if q.id in answers]  # a retake covers only some of the quiz's questions
    return _report(attempt, qs, {q.id: (answers[q.id].response,
                                        Grade(answers[q.id].correct, answers[q.id].feedback, answers[q.id].graded_by))
                                 for q in qs})


@router.get("/{quiz_id}/attempts/{attempt_id}")
async def get_attempt(quiz_id: str, attempt_id: str, user: User = Depends(get_current_user),
                      session: AsyncSession = Depends(get_session)):
    quiz = await _owned_quiz(session, user, quiz_id)
    attempt, answers = await _owned_attempt(session, user, quiz, attempt_id)
    return _attempt_view(attempt, await _questions(session, quiz.id), answers)


@router.get("/{quiz_id}/attempts/{attempt_id}/missed")
async def missed_questions(quiz_id: str, attempt_id: str, user: User = Depends(get_current_user),
                           session: AsyncSession = Depends(get_session)):
    """The questions answered wrongly or not graded in an attempt, without answers: a retake set.
    Send their ids as `only` to POST /quizzes/{id}/submit."""
    quiz = await _owned_quiz(session, user, quiz_id)
    attempt, answers = await _owned_attempt(session, user, quiz, attempt_id)
    qs = [q for q in await _questions(session, quiz.id) if q.id in answers and answers[q.id].correct is not True]
    return {"attempt_id": attempt.id, "count": len(qs), "questions": [_public_question(q) for q in qs]}


@router.post("/{quiz_id}/attempts/{attempt_id}/regrade")
async def regrade(quiz_id: str, attempt_id: str, user: User = Depends(get_current_user),
                  session: AsyncSession = Depends(get_session), llm: LLMRouter = Depends(get_llm_router),
                  settings: Settings = Depends(get_settings), limiter=Depends(get_limiter)):
    """Grade the short answers that were left 'pending' because the AI was busy. Nothing pending: no change."""
    quiz = await _owned_quiz(session, user, quiz_id)
    attempt, answers = await _owned_attempt(session, user, quiz, attempt_id)
    questions = await _questions(session, quiz.id)
    pending = [(q, answers[q.id]) for q in questions if q.id in answers and answers[q.id].correct is None]
    if pending:
        await require_feature("quiz")(user, session, settings, limiter)
        try:
            llm_grades, comp = await grade_short_batch(llm, [(q, a.response) for q, a in pending])
        except (AllProvidersUnavailable, ProviderError):
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                                "The AI service is busy. Please try again in a minute.")
        if comp is not None:
            await record_usage(session, user.id, "quiz", comp.model, comp.usage.tokens_in, comp.usage.tokens_out)
        for q, a in pending:
            if g := llm_grades.get(q.id):
                a.correct, a.feedback, a.graded_by = g.correct, g.feedback, g.graded_by
        done = [a for a in answers.values() if a.correct is not None]
        attempt.graded, attempt.score = len(done), sum(1 for a in done if a.correct)
        await session.commit()
    return _attempt_view(attempt, questions, answers)


MISSED_DECK_PREFIX = "Missed: "


@router.post("/{quiz_id}/attempts/{attempt_id}/flashcards", status_code=status.HTTP_201_CREATED)
async def missed_to_flashcards(quiz_id: str, attempt_id: str, user: User = Depends(require_feature("flashcards")),
                               session: AsyncSession = Depends(get_session)):
    """Turn the questions answered wrongly (or not graded) in an attempt into flashcards, with no AI call and no quota.
    Cards go into one deck per quiz, "Missed: <quiz title>"; a question already in that deck is not added twice,
    so doing this after every attempt only adds what is new."""
    from app.routers.flashcards import MAX_CARDS_PER_USER

    quiz = await _owned_quiz(session, user, quiz_id)
    attempt, answers = await _owned_attempt(session, user, quiz, attempt_id)
    missed = [q for q in await _questions(session, quiz.id) if q.id in answers and answers[q.id].correct is not True]
    if not missed:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Nothing was missed in this attempt.")
    title = (MISSED_DECK_PREFIX + quiz.title)[:200]
    deck = (await session.execute(select(Deck).where(Deck.user_id == user.id, Deck.title == title)
                                  .order_by(Deck.created_at).limit(1))).scalar_one_or_none()
    have: set[str] = set()
    last = 0
    if deck is None:
        deck = Deck(user_id=user.id, title=title, document_ids=list(quiz.document_ids or []), model=None)
        session.add(deck)
        await session.flush()
    else:
        existing = (await session.execute(select(Card.front, Card.ordinal).where(Card.deck_id == deck.id))).all()
        have = {f for f, _ in existing}
        last = max((o for _, o in existing), default=0)
    new = []
    for q in missed:
        front = q.question.strip()[:600]
        if front in have:
            continue
        have.add(front)
        back = correct_answer_text(q).strip()
        if q.type == "tf":
            back = "True" if back == "true" else "False"
        if q.explanation.strip():
            back += f"\n\n{q.explanation.strip()}"
        new.append(Card(deck_id=deck.id, user_id=user.id, ordinal=last + len(new) + 1, front=front, back=back[:1200],
                        topic=(q.topic or "")[:120], source=q.source or {}))
    total = (await session.execute(select(func.count(Card.id)).where(Card.user_id == user.id))).scalar_one()
    if total + len(new) > MAX_CARDS_PER_USER:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                            {"message": f"Card limit ({MAX_CARDS_PER_USER}) reached", "upgrade": True})
    session.add_all(new)
    await session.commit()
    return {"deck_id": deck.id, "title": deck.title, "added": len(new), "already_there": len(missed) - len(new)}
