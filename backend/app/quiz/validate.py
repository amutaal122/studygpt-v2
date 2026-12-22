"""Turn untrusted LLM question JSON into validated questions.

A question is dropped unless it is well-formed AND its supporting quote really appears in the source chunk
it cites. That check is what keeps invented facts out of a student's quiz.
"""

import random
import re
import unicodedata
from dataclasses import dataclass, field

QUESTION_TYPES = ("mcq", "tf", "short")


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", str(s)).casefold()
    s = re.sub(r"\s+", " ", s).strip()
    return s.strip("\"'“”‘’«»` ")


@dataclass
class SourceChunk:
    n: int  # 1-based number used in the prompt
    document_id: str
    chunk_id: str
    filename: str
    page: int | None
    heading: str | None
    text: str


@dataclass
class ValidQuestion:
    type: str
    question: str
    options: list[str] = field(default_factory=list)
    answer: str = ""  # mcq: index as str; tf: "true"/"false"; short: expected answer
    key_points: list[str] = field(default_factory=list)
    explanation: str = ""
    topic: str = ""
    source: dict = field(default_factory=dict)


def _str(v, lo: int, hi: int) -> str | None:
    if not isinstance(v, str):
        return None
    v = v.strip()
    return v if lo <= len(v) <= hi else None


def validate_question(raw, chunks: list[SourceChunk], allowed: tuple[str, ...], rng: random.Random):
    """Return (ValidQuestion | None, reason). `reason` is for logs/tests, never shown to students."""
    if not isinstance(raw, dict):
        return None, "not an object"
    qtype = raw.get("type")
    if qtype not in allowed:
        return None, "type not allowed"
    question = _str(raw.get("question"), 8, 600)
    if question is None:
        return None, "bad question text"
    n = raw.get("source")
    if isinstance(n, bool) or not isinstance(n, int) or not (1 <= n <= len(chunks)):
        return None, "bad source number"
    chunk = chunks[n - 1]
    quote = _str(raw.get("quote"), 15, 600)
    if quote is None or norm(quote) not in norm(chunk.text):
        return None, "quote not found in source"
    explanation = _str(raw.get("explanation"), 1, 1500)
    if explanation is None:
        return None, "missing explanation"

    q = ValidQuestion(type=qtype, question=question, explanation=explanation[:600])
    topic = _str(raw.get("topic"), 1, 120)
    q.topic = topic or (chunk.heading or chunk.filename)[:120]
    q.source = {"document_id": chunk.document_id, "chunk_id": chunk.chunk_id, "filename": chunk.filename,
                "page": chunk.page, "heading": chunk.heading, "quote": quote}

    if qtype == "mcq":
        opts, idx = raw.get("options"), raw.get("answer_index")
        if not isinstance(opts, list) or len(opts) != 4:
            return None, "mcq needs exactly 4 options"
        clean = [_str(o, 1, 200) for o in opts]
        if any(o is None for o in clean) or len({norm(o) for o in clean}) != 4:
            return None, "mcq options invalid or duplicated"
        if isinstance(idx, bool) or not isinstance(idx, int) or not (0 <= idx < 4):
            return None, "bad answer_index"
        order = list(range(4))
        rng.shuffle(order)  # LLMs favour certain answer positions; position is randomised server-side
        q.options = [clean[i] for i in order]
        q.answer = str(order.index(idx))
    elif qtype == "tf":
        a = raw.get("answer")
        if isinstance(a, str) and a.strip().lower() in ("true", "false"):
            a = a.strip().lower() == "true"
        if not isinstance(a, bool):
            return None, "tf needs a boolean answer"
        q.answer = "true" if a else "false"
    else:  # short
        expected = _str(raw.get("expected_answer"), 1, 600)
        if expected is None:
            return None, "short needs expected_answer"
        q.answer = expected
        kp = raw.get("key_points")
        q.key_points = [k.strip()[:200] for k in kp if isinstance(k, str) and k.strip()][:5] if isinstance(kp, list) else []
    return q, "ok"


def validate_all(raw_questions, chunks, allowed, rng, seen: set[str]):
    """Validate a list; skip duplicates (by normalized question text, across attempts via `seen`)."""
    out, reasons = [], []
    for raw in raw_questions if isinstance(raw_questions, list) else []:
        q, why = validate_question(raw, chunks, allowed, rng)
        if q is None:
            reasons.append(why)
            continue
        key = norm(q.question)
        if key in seen:
            reasons.append("duplicate")
            continue
        seen.add(key)
        out.append(q)
    return out, reasons
