from sqlalchemy import select

from app.ingestion.service import ingest_document
from app.main import app
from app.models import Document, Summary, UsageLedger, User
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import EMB, hdr, make_client

N = 30  # chunks; more than one 12-chunk pass, fewer than the 6-batch cap (72)


async def add_long_doc(maker, tmp_path, n=N, user_id="alice", doc_id="long1"):
    f = tmp_path / f"{doc_id}.txt"
    paras = [f"Topic {i} covers idea number {i}. " + (f"Detail {i} explains why idea {i} matters for the exam. " * 4)
             for i in range(n)]
    f.write_text("\n\n".join(paras), encoding="utf-8")
    async with maker() as s:
        if await s.get(User, user_id) is None:
            s.add(User(id=user_id, plan_code="free"))
            await s.flush()
        s.add(Document(id=doc_id, user_id=user_id, filename="long.txt", extension="txt", size_bytes=1,
                       sha256=doc_id.ljust(64, "0"), storage_path=str(f)))
        await s.commit()
        await ingest_document(s, doc_id, EMB, max_chars=300)


def notes(first, last):
    return f"- Idea {first} matters [{first}].\n- Idea {last} matters too [{last}]."


REDUCED = "## Overview\n- The material covers ideas from the start [1] and the middle [14].\n- It ends with later ideas [30]."


async def test_long_material_is_summarised_batch_by_batch_then_combined(pg_sessionmaker, tmp_path):
    await add_long_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([notes(1, 12), notes(13, 24), notes(25, 30), REDUCED])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.post("/summaries", headers=hdr(), json={"kind": "detailed"})
    finally:
        app.dependency_overrides.clear()
    b = r.json()
    assert r.status_code == 200 and len(llm.prompts) == 4  # 3 map calls + 1 reduce
    # every chunk reached the model, numbered globally and batch by batch
    assert '<source id="1"' in llm.prompts[0][0]["content"] and '<source id="12"' in llm.prompts[0][0]["content"]
    assert '<source id="13"' in llm.prompts[1][0]["content"] and '<source id="30"' in llm.prompts[2][0]["content"]
    assert "<notes>" in llm.prompts[3][0]["content"] and "Idea 25 matters" in llm.prompts[3][0]["content"]
    assert b["coverage"] == {"sections_used": N, "sections_total": N}
    assert {s["n"] for s in b["sources"]} == {1, 14, 30} and b["content"].count("[") == 3
    async with pg_sessionmaker() as s:  # one ledger row for the whole request (it is one request to the student)
        assert len((await s.execute(select(UsageLedger).where(UsageLedger.feature == "summary"))).scalars().all()) == 1


async def test_uncited_batches_are_skipped_and_coverage_says_so(pg_sessionmaker, tmp_path):
    await add_long_doc(pg_sessionmaker, tmp_path)
    # batch 1 cites only sources outside its range, batch 2 is uncited junk, batch 3 is good.
    # (A provider failure is not tested here: the router puts a failing provider on cooldown, so every later batch fails too.)
    llm = ScriptedProvider(["- Wrong range [20].", "No citations here, just invented text.",
                            "- Late idea [25] and bogus [3].", REDUCED])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.post("/summaries", headers=hdr(), json={"kind": "brief"})
    finally:
        app.dependency_overrides.clear()
    b = r.json()
    assert r.status_code == 200 and b["coverage"]["sections_used"] == 6 and b["coverage"]["sections_total"] == N
    reduce_prompt = llm.prompts[-1][0]["content"]
    assert "[25]" in reduce_prompt and "[3]" not in reduce_prompt and "invented" not in reduce_prompt


async def test_every_batch_failing_is_a_503_and_nothing_is_saved(pg_sessionmaker, tmp_path):
    await add_long_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider(["x"], fail_on_call={0, 1, 2})
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.post("/summaries", headers=hdr(), json={})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 503
    async with pg_sessionmaker() as s:
        assert (await s.execute(select(Summary))).scalars().all() == []


async def test_huge_material_is_capped_at_six_batches_and_sampled(pg_sessionmaker, tmp_path):
    await add_long_doc(pg_sessionmaker, tmp_path, n=100)
    llm = ScriptedProvider([notes(1, 12)] * 6 + [REDUCED])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.post("/summaries", headers=hdr(), json={})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200 and len(llm.prompts) == 7  # 6 map + 1 reduce, however long the document
    assert r.json()["coverage"]["sections_total"] == 100


async def test_tokens_are_recorded_when_every_provider_goes_down_part_way(pg_sessionmaker, tmp_path):
    await add_long_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([notes(1, 12)], fail_on_call={1})
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.post("/summaries", headers=hdr(), json={"kind": "detailed"})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 503
    async with pg_sessionmaker() as s:
        row = (await s.execute(select(UsageLedger).where(UsageLedger.feature == "summary"))).scalar_one()
    assert row.tokens_in > 0 and row.tokens_out > 0
