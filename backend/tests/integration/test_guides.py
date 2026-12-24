import json

from sqlalchemy import select

from app.main import app
from app.models import Summary, UsageLedger
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import hdr, make_client, names, parse_sse
from tests.integration.test_quiz import add_doc

A = "### Summary\n- Mitochondria make ATP [1].\n### Method\n- Facts first, then functions [1][2]."
Q1 = json.dumps({"queries": ["mitochondria", "ribosomes"]})
B = "- Ribosomes make proteins [2]. Bogus [9]."
C = "### What the teacher emphasises\n- Organelle functions [1][2].\n### Teaching style and assumptions\n- Definitions [1].\n### Likely exam focus\n- Match organelle to job [2]."
Q2 = json.dumps({"queries": ["ribosomes"]})
D = "- The other material supports the focus on functions [1]."
E = "### Focus first\n- Mitochondria [1]\n### Predicted questions\n**What do mitochondria do?** definition. Outline: ATP [1].\n### Study plan\n1. Review.\n### Check yourself\n1. What is ATP?"


async def stream(c, **body):
    r = await c.post("/guides/stream", headers=hdr(), json=body)
    assert r.status_code == 200, r.text
    return parse_sse(r.text)


async def test_staged_guide_runs_in_order_validates_citations_and_saves(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([A, Q1, B, C, Q2, D, E])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            ev = await stream(c, level="university")
            saved = (await c.get(f"/summaries/{ev[-1][1]['id']}", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    assert names(ev) == ["stage", "section", "stage", "section", "stage", "section", "stage", "section", "stage", "section", "done"]
    assert [d["n"] for n, d in ev if n == "section"] == [1, 2, 3, 4, 5]
    done = ev[-1][1]
    assert done["cached"] is False and done["coverage"]["sections_total"] >= 2
    text = saved["content"]
    for i, t in enumerate(["Summary and method", "Research: what else", "How your teacher thinks", "Research: checking", "Predicted questions"], 1):
        assert f"## {i}. {t}" in text
    assert "an inference from the material" in text and "[9]" not in text and "[1]" in text
    assert saved["kind"] == "guide" and {s["n"] for s in saved["sources"]} <= {1, 2}
    assert len(llm.prompts) == 7
    assert "Infer how the TEACHER" in llm.prompts[3][0]["content"] and "Predicted questions" in llm.prompts[6][0]["content"]
    assert "Level: university" in llm.prompts[6][0]["content"]
    async with pg_sessionmaker() as s:
        led = (await s.execute(select(UsageLedger).where(UsageLedger.feature == "guide"))).scalars().all()
        assert len(led) == 7


async def test_same_request_is_cached_until_refresh(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([A, Q1, B, C, Q2, D, E])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            first = await stream(c)
            again = await stream(c)
    finally:
        app.dependency_overrides.clear()
    assert names(again) == ["done"] and again[0][1]["cached"] is True and "## 5." in again[0][1]["content"]
    assert again[0][1]["id"] == first[-1][1]["id"] and len(llm.prompts) == 7


async def test_research_with_no_hits_skips_the_llm_call(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    none = json.dumps({"queries": ["zzzxqv"]})
    llm = ScriptedProvider([A, none, C, none, E])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            ev = await stream(c)
    finally:
        app.dependency_overrides.clear()
    assert names(ev)[-1] == "done" and len(llm.prompts) == 5
    assert "No additional relevant material" in [d for n, d in ev if n == "section"][1]["markdown"]


async def test_errors_are_events_not_crashes(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([A])]) as c:
            no_docs = await stream(c)
        await add_doc(pg_sessionmaker, tmp_path)
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider(["too short"])]) as c:
            unusable = await stream(c)
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([A, Q1, B, C], fail_on_call={3})]) as c:  # provider dies at stage 3
            dry = await stream(c)
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([A, Q1, B, C, Q2, D, "No citations at all, sadly. " * 10])]) as c:
            uncited = await stream(c)
    finally:
        app.dependency_overrides.clear()
    assert names(no_docs) == ["error"] and "No processed document" in no_docs[0][1]["message"]
    assert names(unusable) == ["stage", "error"]
    assert names(dry)[-1] == "error" and "section" in names(dry)  # earlier sections were already delivered
    assert names(uncited)[-1] == "error"
    async with pg_sessionmaker() as s:
        assert (await s.execute(select(Summary).where(Summary.kind == "guide"))).scalars().all() == []


async def test_guide_requires_auth_and_valid_level(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([A])]) as c:
            anon = await c.post("/guides/stream", json={})
            bad = await c.post("/guides/stream", headers=hdr(), json={"level": "phd"})
    finally:
        app.dependency_overrides.clear()
    assert anon.status_code == 401 and bad.status_code == 422
