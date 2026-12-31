"""Give the model the text around the best passages, because a chunk can be cut in the middle of an explanation.

Only the text sent to the model (and to the answer checker) grows. The hits themselves, their order and their numbers
stay as they were, so citations and the snippets shown to the student do not change.
"""

import re
from dataclasses import replace

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import Chunk, Document
from app.retrieval import Hit

TOP_HITS = 3
SIDE_CHARS = 500  # added on one side of a passage
TOTAL_CHARS = 2400  # added to one question, over all passages (about 600 tokens in English)
OVERLAP_MIN, OVERLAP_MAX = 20, 400  # the chunker repeats up to 150 characters between pieces of one long block

_END = re.compile(r"[.!?؟۔](?=[\s\"')\]]|$)")
_CLOSED = re.compile(r"[.!?؟۔:][\s\"')\]\d]*$")  # a page number may follow the last sentence


def overlap(left: str, right: str) -> int:
    """How many characters at the end of `left` are repeated at the start of `right`."""
    for n in range(min(len(left), len(right), OVERLAP_MAX), OVERLAP_MIN - 1, -1):
        if left.endswith(right[:n]):
            return n
    return 0


def _head(text: str, limit: int) -> str:
    """The start of `text`, ending at a sentence if possible and never inside a word."""
    if len(text) <= limit:
        return text.rstrip()
    cut = text[:limit]
    # One character more than the cut, so a full stop inside "3.5" is not taken for the end of a sentence.
    ends = [m.end() for m in _END.finditer(text[:limit + 1]) if m.end() <= limit]
    if ends and ends[-1] >= limit // 3:
        return cut[:ends[-1]]
    return cut[:cut.rfind(" ")].rstrip() if " " in cut else ""


def _tail(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text.lstrip()
    cut = text[-limit:]
    starts = [m.end() for m in _END.finditer(cut)]
    if starts and starts[0] <= limit * 2 // 3:
        return cut[starts[0]:].lstrip()
    return cut[cut.find(" ") + 1:].lstrip() if " " in cut else ""


def _rest_of_sentence(text: str, limit: int) -> str:
    m = _END.search(text)
    return text[:m.end()] if m and m.end() <= limit else ""


def _start_of_sentence(text: str, limit: int) -> str:
    ends = [m.end() for m in _END.finditer(text)]
    part = text[ends[-1]:].strip() if ends else ""
    return part if len(part) <= limit else ""


async def with_neighbours(session: AsyncSession, user_id: str, hits: list[Hit], *, top: int = TOP_HITS,
                          side_chars: int = SIDE_CHARS, total_chars: int = TOTAL_CHARS) -> list[Hit]:
    """Copies of `hits`, same order and length, where the best ones also hold text from the chunks beside them.

    Scoped to `user_id` again here, whatever the hits say. Shared library hits are returned unchanged.
    """
    own = [h for h in hits if not getattr(h, "source_slug", "")]
    if not own or total_chars <= 0:
        return list(hits)
    base, near = aliased(Chunk), aliased(Chunk)
    rows = (await session.execute(
        select(base.id, near.id, near.document_id, near.ordinal, near.text, near.page, near.heading)
        .join(near, and_(near.document_id == base.document_id, near.ordinal.between(base.ordinal - 1, base.ordinal + 1)))
        .join(Document, Document.id == base.document_id)
        .where(Document.user_id == user_id, Document.status == "ready", base.id.in_([h.chunk_id for h in own]))
    )).all()
    chunks: dict[tuple[str, int], tuple[str, int | None, str | None]] = {}
    where: dict[str, tuple[str, int]] = {}
    for hit_id, cid, doc, ordinal, text, page, heading in rows:
        chunks[(doc, ordinal)] = (text, page, heading)
        if cid == hit_id:
            where[cid] = (doc, ordinal)
    taken = set(where.values())  # every hit is already in the prompt, and a neighbour is added only once
    left = total_chars
    out: dict[str, Hit] = {}
    for h in own[:top]:
        if h.chunk_id not in where:
            continue
        doc, at = where[h.chunk_id]
        text = h.text
        for step in (1, -1):  # what follows usually completes an explanation, so it gets the budget first
            key = (doc, at + step)
            limit = min(side_chars, left)
            if key in taken or key not in chunks or limit < OVERLAP_MIN:
                continue
            extra, page, heading = chunks[key]
            if heading != h.heading:
                continue  # another section or slide
            # Drop what the passages on either side of the neighbour already say.
            before, after = (doc, key[1] - 1), (doc, key[1] + 1)
            joined = False
            if before in taken and (n := overlap(chunks[before][0], extra)):
                extra, joined = extra[n:], step == 1
            if after in taken and (n := overlap(extra, chunks[after][0])):
                extra, joined = extra[:-n], joined or step == -1
            if page != h.page:
                # The citation names one page: only finish a sentence that runs over the page break.
                if step == 1:
                    extra = "" if _CLOSED.search(h.text) else _rest_of_sentence(extra, limit)
                else:
                    extra = "" if _CLOSED.search(extra) else _start_of_sentence(extra, limit)
                gap = " "
            else:
                gap = "" if joined else "\n\n"
                room = limit - len(gap)
                extra = _head(extra, room) if step == 1 else _tail(extra, room)
            if not extra.strip() or len(extra) + len(gap) > limit:
                continue
            text = text + gap + extra if step == 1 else extra + gap + text
            left -= len(extra) + len(gap)
            taken.add(key)
        if text != h.text:
            out[h.chunk_id] = replace(h, text=text)
    return [out.get(h.chunk_id, h) for h in hits]
