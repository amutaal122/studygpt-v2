"""Follow-up search and neighbouring passages, end to end against Postgres."""

import json

import pytest
from sqlalchemy import select

from app.chat.context import with_neighbours
from app.main import app
from app.models import Chunk, Document, Message, User
from app.retrieval import Hit
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import PHOTO, hdr, last, make_client, parse_sse
from tests.integration.test_search import EMB, _ingest


async def add_doc(maker, user, doc, texts, pages=None, headings=None, status="ready"):
    async with maker() as s:
        if await s.get(User, user) is None:
            s.add(User(id=user, plan_code="free"))
            await s.flush()
        s.add(Document(id=doc, user_id=user, filename=f"{doc}.txt", extension="txt", size_bytes=1,
                       sha256=doc.ljust(64, "0"), storage_path="x", status=status, embedder=EMB.name))
        await s.flush()
        for i, t in enumerate(texts):
            s.add(Chunk(id=f"{doc}-{i}", document_id=doc, ordinal=i, text=t, page=pages[i] if pages else None,
                        heading=headings[i] if headings else None, embedding=EMB.embed_query(t)))
        await s.commit()


def hit(doc, i, text, page=None, heading=None):
    return Hit(chunk_id=f"{doc}-{i}", document_id=doc, filename=f"{doc}.txt", page=page, heading=heading, text=text,
               score=1.0, similarity=0.9, matched_by=["vector"])


async def test_neighbours_are_added_without_repeating_text_and_hits_stay_unchanged(pg_sessionmaker):
    shared = "this part is repeated by the chunker"
    texts = ["Before it.", f"The start of it, {shared}", f"{shared} and here it ends.", "Far away."]
    await add_doc(pg_sessionmaker, "alice", "a", texts)
    h = hit("a", 1, texts[1])
    async with pg_sessionmaker() as s:
        [got] = await with_neighbours(s, "alice", [h])
    assert got.text == f"Before it.\n\nThe start of it, {shared} and here it ends."
    assert h.text == texts[1] and (got.chunk_id, got.page) == (h.chunk_id, h.page)


async def test_a_neighbour_that_is_a_hit_or_was_used_is_not_added_again(pg_sessionmaker):
    texts = [f"Passage number {i}." for i in range(5)]
    await add_doc(pg_sessionmaker, "alice", "a", texts)
    async with pg_sessionmaker() as s:
        got = await with_neighbours(s, "alice", [hit("a", i, texts[i]) for i in (1, 3, 4)])
    assert [g.chunk_id for g in got] == ["a-1", "a-3", "a-4"]
    everything = "\n".join(g.text for g in got)
    assert all(everything.count(t) == 1 for t in texts)


async def test_never_reaches_another_students_text(pg_sessionmaker):
    await add_doc(pg_sessionmaker, "bob", "b", ["Bob one.", "Bob two.", "Bob three."])
    await add_doc(pg_sessionmaker, "alice", "a", ["Alice one.", "Alice two."])
    async with pg_sessionmaker() as s:
        got = await with_neighbours(s, "alice", [hit("b", 1, "Bob two."), hit("a", 0, "Alice one.")])
    assert [g.text for g in got] == ["Bob two.", "Alice one.\n\nAlice two."]  # a foreign hit is never extended


async def test_size_budget_is_strict_and_only_the_best_hits_grow(pg_sessionmaker):
    texts = [f"{i} " + "word " * 280 + "end." for i in range(12)]
    await add_doc(pg_sessionmaker, "alice", "a", texts)
    hits = [hit("a", i, texts[i]) for i in (1, 4, 7, 10)]
    async with pg_sessionmaker() as s:
        got = await with_neighbours(s, "alice", hits, side_chars=300, total_chars=1000)
    grown = [len(g.text) - len(h.text) for g, h in zip(got, hits)]
    assert sum(grown) <= 1000 and all(g <= 600 for g in grown)
    assert grown[0] > 400 and grown[3] == 0


async def test_page_and_section_limits_keep_the_citation_true(pg_sessionmaker):
    await add_doc(pg_sessionmaker, "alice", "a", ["Page one. The rate depends on", "light and heat. New topic here.", "More."],
                  pages=[1, 2, 2])
    await add_doc(pg_sessionmaker, "alice", "b", ["Finished.", "Next page."], pages=[1, 2])
    await add_doc(pg_sessionmaker, "alice", "c", ["Slide one", "Slide two"], pages=[1, 1], headings=["One", "Two"])
    async with pg_sessionmaker() as s:
        got = await with_neighbours(s, "alice", [hit("a", 0, "Page one. The rate depends on", 1),
                                                 hit("b", 0, "Finished.", 1), hit("c", 0, "Slide one", 1, "One")])
    assert [g.text for g in got] == ["Page one. The rate depends on light and heat.", "Finished.", "Slide one"]


@pytest.fixture
def seen(monkeypatch):
    """Every text the chat searched the student's documents with."""
    from app.chat import service

    queries, real = [], service.hybrid_search

    async def spy(s, user, query, *a, **kw):
        queries.append(query)
        return await real(s, user, query, *a, **kw)

    monkeypatch.setattr(service, "hybrid_search", spy)
    return queries


async def test_follow_up_is_answered_from_the_topic_but_sent_and_saved_as_written(pg_sessionmaker, tmp_path, seen):
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a1", PHOTO)
    first = "photosynthesis sunlight glucose?"
    llm = ScriptedProvider(["Plants make glucose [1]."])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            async def say(text, conv=None):
                r = await c.post("/chat", headers=hdr(), json={"message": text, "conversation_id": conv})
                return parse_sse(r.text)

            conv = (await say(first))[0][1]["conversation_id"]
            follow = await say("explain it more", conv)
            other = await say("how do I cook it?", conv)
            alone = await say("explain it more")
    finally:
        app.dependency_overrides.clear()
    assert follow[0][1]["grounding"] == "sources" and [x["n"] for x in last(follow, "done")["citations"]] == [1]
    assert llm.prompts[1][-1] == {"role": "user", "content": "explain it more"}
    assert other[0][1]["grounding"] == alone[0][1]["grounding"] == "general"  # not carried by the old topic
    assert seen == [first, first, f"{first}\nhow do I cook it?", "how do I cook it?", "explain it more"]
    async with pg_sessionmaker() as s:
        said = (await s.execute(select(Message.content).where(Message.role == "user", Message.conversation_id == conv)
                                .order_by(Message.created_at))).scalars().all()
    assert said == [first, "explain it more", "how do I cook it?"]


async def test_tutor_and_checker_read_the_same_text_and_the_snippet_is_the_passage(pg_sessionmaker, tmp_path):
    texts = ["Chlorophyll absorbs light because", "its electrons are easily excited.", "Unrelated third."]
    await add_doc(pg_sessionmaker, "alice", "a", texts)
    await add_doc(pg_sessionmaker, "bob", "b", ["Chlorophyll absorbs light, says Bob.", "Bob's secret."])
    llm = ScriptedProvider(["Its electrons are excited [1].", json.dumps({"unsupported": []})])
    try:
        # One hit only, so the second chunk can reach the models only as a neighbour.
        async with await make_client(pg_sessionmaker, tmp_path, [llm], chat_checker_enabled=True, chat_top_k=1) as c:
            ev = parse_sse((await c.post("/chat", headers=hdr(), json={"message": "chlorophyll absorbs light because"})).text)
    finally:
        app.dependency_overrides.clear()
    whole = "\n\n".join(texts[:2])
    assert whole in llm.prompts[0][0]["content"] and whole in llm.prompts[1][1]["content"]
    assert "Bob" not in str(llm.prompts)
    assert [x["snippet"] for x in ev[0][1]["sources"]] == [texts[0]]
    assert [(x["n"], x["snippet"]) for x in last(ev, "done")["citations"]] == [(1, texts[0])]
