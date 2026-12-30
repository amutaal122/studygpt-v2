import json

from sqlalchemy import select

from app.entitlements import requests_today
from app.main import app
from app.models import Message, UsageLedger
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import PHOTO, _ingest, answer_text, hdr, last, make_client, parse_sse

QS = ["How do plants store the glucose they make?", "What role does chlorophyll play?", "Why do leaves look green?"]


async def chat_once(c, message="photosynthesis sunlight glucose?", **kw):
    r = await c.post("/chat", headers=hdr(), json={"message": message, **kw})
    ev = parse_sse(r.text)
    return last(ev, "meta")["conversation_id"], last(ev, "done")["message_id"]


def url(cid, mid):
    return f"/conversations/{cid}/messages/{mid}/suggestions"


async def test_suggestions_are_generated_once_saved_and_grounded(pg_sessionmaker, tmp_path):
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a1", PHOTO)
    llm = ScriptedProvider(["Plants make glucose using light [1].", json.dumps({"questions": QS + QS[:1]})])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            cid, mid = await chat_once(c)
            first = await c.post(url(cid, mid), headers=hdr())
            again = await c.post(url(cid, mid), headers=hdr())  # cached: no second LLM call
            msgs = (await c.get(f"/conversations/{cid}/messages", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    assert first.json()["questions"] == QS and again.json()["questions"] == QS  # duplicate dropped
    assert len(llm.prompts) == 2
    prompt = llm.prompts[1][0]["content"] + llm.prompts[1][1]["content"]
    assert "answerable from the numbered sources" in prompt and "Photosynthesis converts" in prompt
    assert msgs[-1]["suggestions"] == QS and msgs[0]["suggestions"] is None
    async with pg_sessionmaker() as s:
        led = (await s.execute(select(UsageLedger).where(UsageLedger.feature == "suggest"))).scalars().all()
        assert len(led) == 1 and led[0].tokens_in > 0
        # Suggestions use tokens but do not count toward the daily request cap (chat did: 1 request).
        assert await requests_today(s, "alice") == 1


async def test_bad_model_output_returns_empty_and_is_not_cached(pg_sessionmaker, tmp_path):
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a1", PHOTO)
    llm = ScriptedProvider(["Plants make glucose [1].", "sorry, no json here", json.dumps({"questions": QS})])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            cid, mid = await chat_once(c)
            bad = await c.post(url(cid, mid), headers=hdr())
            retry = await c.post(url(cid, mid), headers=hdr())
    finally:
        app.dependency_overrides.clear()
    assert bad.json() == {"questions": []} and retry.json()["questions"] == QS


async def test_refusals_and_greetings_get_no_suggestions_and_no_llm_call(pg_sessionmaker, tmp_path):
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a1", PHOTO)
    llm = ScriptedProvider([json.dumps({"questions": QS})])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            cid, mid = await chat_once(c, message="quantum chromodynamics gluon confinement", grounding="sources")  # weak retrieval
            r = await c.post(url(cid, mid), headers=hdr())
    finally:
        app.dependency_overrides.clear()
    assert r.json() == {"questions": []} and len(llm.prompts) == 0


async def test_foreign_or_unknown_message_is_404_and_leaks_nothing(pg_sessionmaker, tmp_path):
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a1", PHOTO)
    llm = ScriptedProvider(["Plants make glucose [1].", json.dumps({"questions": QS})])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            cid, mid = await chat_once(c)
            foreign = await c.post(url(cid, mid), headers=hdr("mallory"))
            missing = await c.post(url(cid, "nope"), headers=hdr())
            user_msg = await c.post(url(cid, (await c.get(f"/conversations/{cid}/messages", headers=hdr())).json()[0]["id"]),
                                    headers=hdr())  # the student's own message
    finally:
        app.dependency_overrides.clear()
    assert foreign.status_code == 404 and missing.status_code == 404 and user_msg.status_code == 404
    assert len(llm.prompts) == 1  # nothing was generated for the failed requests
