from sqlalchemy import select, update

from app.main import app
from app.models import Document, Plan, Summary, UsageLedger
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import hdr, make_client
from tests.integration.test_quiz import add_doc

GOOD = "## Overview\n- Mitochondria produce most of the cell's ATP [1].\n- Ribosomes build proteins from mRNA [2]."


async def post(c, **body):
    return await c.post("/summaries", headers=hdr(), json=body)


async def test_summary_has_validated_citations_and_coverage(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([GOOD + " Bogus [9]."])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await post(c, kind="detailed")
            got = await c.get(f"/summaries/{r.json()['id']}", headers=hdr())
            other = await c.get(f"/summaries/{r.json()['id']}", headers=hdr("mallory"))
    finally:
        app.dependency_overrides.clear()
    b = r.json()
    assert r.status_code == 200 and b["cached"] is False and "[9]" not in b["content"] and "[1]" in b["content"]
    assert {s["n"] for s in b["sources"]} == {1, 2} and b["sources"][0]["filename"] == "cells.txt"
    assert b["coverage"]["sections_used"] == b["coverage"]["sections_total"] == 2
    assert '<source id="1"' in llm.prompts[0][0]["content"] and got.json()["content"] == b["content"]
    assert other.status_code == 404
    async with pg_sessionmaker() as s:
        led = (await s.execute(select(UsageLedger).where(UsageLedger.feature == "summary"))).scalars().all()
    assert len(led) == 1


async def test_same_request_is_served_from_cache_until_refresh_or_kind_changes(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([GOOD, GOOD + " More [1].", GOOD])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            a = await post(c)
            b = await post(c)
            r = await post(c, refresh=True)
            k = await post(c, kind="study_guide")
    finally:
        app.dependency_overrides.clear()
    assert (a.json()["cached"], b.json()["cached"], r.json()["cached"], k.json()["cached"]) == (False, True, False, False)
    assert a.json()["id"] == b.json()["id"] != r.json()["id"] and len(llm.prompts) == 3


async def test_uncited_or_empty_output_is_502_and_tokens_still_recorded(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path,
                                     [ScriptedProvider(["A long summary with no citations at all, sadly invented."])]) as c:
            r = await post(c)
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 502
    async with pg_sessionmaker() as s:
        assert len((await s.execute(select(Summary))).scalars().all()) == 0
        assert len((await s.execute(select(UsageLedger).where(UsageLedger.feature == "summary"))).scalars().all()) == 1


async def test_no_documents_422_and_quota_429(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([GOOD])]) as c:
            none = await post(c)
        await add_doc(pg_sessionmaker, tmp_path)
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([GOOD])]) as c:
            async with pg_sessionmaker() as s:
                await s.execute(update(Plan).where(Plan.code == "free").values(monthly_token_cap=10))
                s.add(UsageLedger(user_id="alice", feature="chat", model="x", tokens_in=500, tokens_out=500))
                await s.commit()
            blocked = await post(c)
    finally:
        app.dependency_overrides.clear()
    assert none.status_code == 422 and blocked.status_code == 429 and blocked.json()["detail"]["upgrade"] is True


async def test_document_selection_is_owner_scoped_and_list_delete(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path, user_id="bob", doc_id="bobdoc")
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([GOOD])]) as c:
            foreign = await post(c, document_ids=["bobdoc"])  # alice cannot summarise bob's document
            ok = await post(c, document_ids=["d1"])
            lst = (await c.get("/summaries", headers=hdr())).json()
            d = await c.delete(f"/summaries/{ok.json()['id']}", headers=hdr())
            lst2 = (await c.get("/summaries", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    assert foreign.status_code == 422 and ok.status_code == 200 and len(lst) == 1 and d.status_code == 204 and lst2 == []


async def test_gpt_oss_style_citations_are_accepted(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider(
                ["- Mitochondria produce most of the cell's ATP【1†L1-L3】.\n- Ribosomes build proteins【2】【9】."])]) as c:
            r = await post(c)
    finally:
        app.dependency_overrides.clear()
    b = r.json()
    assert r.status_code == 200 and "[1]" in b["content"] and "[2]" in b["content"] and "【" not in b["content"] and "9" not in b["content"]


MAP = ("- Cell biology [1]\n  - Mitochondria [1]\n    - Make most of the ATP [1]\n  - Ribosomes [2]\n"
       "    - Build proteins from mRNA [2]\n    - Invented branch [9]")


async def test_mind_map_is_a_cited_nested_list_with_invalid_markers_stripped(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([MAP])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await post(c, kind="mind_map")
    finally:
        app.dependency_overrides.clear()
    b = r.json()
    assert r.status_code == 200 and b["kind"] == "mind_map" and b["title"].startswith("Mind map: ")
    assert "[9]" not in b["content"] and "Invented branch" in b["content"]  # the node stays, the bad marker goes
    assert b["content"].splitlines()[1].startswith("  - Mitochondria") and {s["n"] for s in b["sources"]} == {1, 2}
    assert "ONE top-level bullet" in llm.prompts[0][0]["content"]


SCRIPT = ("# Audio overview\nAlex: Today we look at how cells get energy [1].\n"
          "**Sam:** So where does that energy come from?\n"
          "Alex: Mitochondria produce most of the cell's ATP [1]. They work like power stations [9].\n"
          "- Sam: And what builds the proteins?\n"
          "Alex: Ribosomes build proteins from mRNA [2].\n"
          "it is one of the cell's busiest jobs.\n"
          "Sam: So: mitochondria make energy [1], ribosomes make proteins [2].")


async def test_audio_overview_is_a_cited_two_host_script(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([SCRIPT])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await post(c, kind="audio")
            again = await post(c, kind="audio")
    finally:
        app.dependency_overrides.clear()
    b = r.json()
    assert r.status_code == 200 and b["kind"] == "audio" and b["title"] == "Audio overview: cells.txt"
    turns = b["content"].split("\n\n")
    assert len(turns) == 6 and all(t.startswith(("**Alex:** ", "**Sam:** ")) for t in turns)
    assert turns[0] == "**Alex:** Today we look at how cells get energy [1]."  # the heading is dropped
    assert turns[4].endswith("from mRNA [2]. it is one of the cell's busiest jobs.")  # a loose line joins its turn
    assert "[9]" not in b["content"] and {s["n"] for s in b["sources"]} == {1, 2}
    assert "'Alex:' or 'Sam:'" in llm.prompts[0][0]["content"]
    assert again.json()["cached"] is True and len(llm.prompts) == 1


async def test_audio_overview_without_two_hosts_is_502(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    one_voice = "\n".join(f"Alex: Mitochondria produce most of the cell's ATP, point {i} [1]." for i in range(6))
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([one_voice])]) as c:
            r = await post(c, kind="audio")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 502
    async with pg_sessionmaker() as s:
        assert (await s.execute(select(Summary).where(Summary.kind == "audio"))).first() is None
        assert len((await s.execute(select(UsageLedger).where(UsageLedger.feature == "summary"))).all()) == 1
