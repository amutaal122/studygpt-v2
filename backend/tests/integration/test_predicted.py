import json

from sqlalchemy import select

from app.main import app
from app.models import Summary, UsageLedger
from app.quiz.validate import SourceChunk
from app.summary.predicted import validate_item
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import hdr, make_client
from tests.integration.test_summary_long import add_long_doc


def item(i, **over):
    base = {"source": i, "quote": f"Detail {i - 1} explains why idea {i - 1} matters for the exam.", "type": "explain",
            "question": f"Why does idea {i - 1} matter?", "answer": f"Idea {i - 1} matters for the exam [{i}]."}
    return {**base, **over}


def reply(*items):
    return json.dumps({"questions": list(items)})


def test_items_need_a_real_quote_and_a_real_citation():
    src = {1: SourceChunk(1, "d", "c", "n.pdf", 1, None, "Mitochondria produce ATP by respiration.")}
    good = {"source": 1, "quote": "Mitochondria produce ATP", "question": "What produces ATP?",
            "answer": "Mitochondria produce ATP by respiration [1] [9].", "type": "odd"}
    ok = validate_item(good, src)
    assert ok["type"] == "explain" and "[9]" not in ok["answer"] and "[1]" in ok["answer"]
    for bad in ({"quote": "Chloroplasts make sugar."}, {"answer": "Mitochondria do it, trust me on this."},
                {"answer": "Mitochondria produce ATP by respiration [9]."}, {"source": True}, {"question": None}):
        assert validate_item({**good, **bad}, src) is None


async def run(pg_sessionmaker, tmp_path, replies):
    await add_long_doc(pg_sessionmaker, tmp_path, n=5)
    llm = ScriptedProvider(replies)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.post("/summaries", headers=hdr(), json={"kind": "predicted"})
            again = await c.post("/summaries", headers=hdr(), json={"kind": "predicted"})
    finally:
        app.dependency_overrides.clear()
    return r, again, llm


async def test_unsupported_answers_are_dropped_and_the_result_is_saved(pg_sessionmaker, tmp_path):
    r, again, llm = await run(pg_sessionmaker, tmp_path,
                              [reply(item(2), item(3)), json.dumps({"unsupported": [2]})])
    b = r.json()
    assert r.status_code == 200 and b["kind"] == "predicted"
    assert "Why does idea 1 matter?" in b["content"] and "Why does idea 2 matter?" not in b["content"]
    assert "not** the real exam paper" in b["content"] and "not double-checked" not in b["content"]
    assert [s["n"] for s in b["sources"]] == [2]
    assert again.json()["cached"] is True and llm.calls == 2
    async with pg_sessionmaker() as s:
        assert len((await s.execute(select(UsageLedger).where(UsageLedger.feature == "summary"))).scalars().all()) == 1


async def test_answers_are_labelled_when_the_check_is_garbled(pg_sessionmaker, tmp_path):
    r, _, _ = await run(pg_sessionmaker, tmp_path, [reply(item(2)), "not json"])
    assert r.status_code == 200 and "not double-checked" in r.json()["content"]


async def test_nothing_usable_is_502_and_tokens_are_recorded(pg_sessionmaker, tmp_path):
    r, _, _ = await run(pg_sessionmaker, tmp_path, [reply(item(2, quote="Something the model made up entirely."))])
    assert r.status_code == 502
    async with pg_sessionmaker() as s:
        assert (await s.execute(select(Summary))).scalars().all() == []
        assert (await s.execute(select(UsageLedger).where(UsageLedger.feature == "summary"))).scalars().all()
