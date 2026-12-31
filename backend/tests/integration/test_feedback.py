"""Rating an answer: only the student's own answers, and the rating stays with the conversation."""

from app.main import app
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import PHOTO, _ingest, hdr, make_client
from tests.integration.test_suggestions import chat_once


async def test_student_rates_and_unrates_only_their_own_answer(pg_sessionmaker, tmp_path):
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a1", PHOTO)
    llm = ScriptedProvider(["Plants make glucose using light [1]."])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            cid = (await chat_once(c))[0]

            async def messages():
                return (await c.get(f"/conversations/{cid}/messages", headers=hdr())).json()

            question, answer = await messages()
            url = f"/messages/{answer['id']}/feedback"
            rated = await c.put(url, headers=hdr(), json={"rating": "wrong"})
            after_rating = (await messages())[1]["feedback"]
            foreign = await c.put(url, headers=hdr("mallory"), json={"rating": "up"})
            own_question = await c.put(f"/messages/{question['id']}/feedback", headers=hdr(), json={"rating": "up"})
            missing = await c.put("/messages/nope/feedback", headers=hdr(), json={"rating": "up"})
            junk = await c.put(url, headers=hdr(), json={"rating": "great"})
            anon = await c.put(url, json={"rating": "up"})
            exported = (await c.get("/me/export", headers=hdr())).json()
            cleared = await c.put(url, headers=hdr(), json={"rating": None})
            after_clearing = (await messages())[1]["feedback"]
    finally:
        app.dependency_overrides.clear()
    assert rated.status_code == 204 and after_rating == "wrong"
    assert foreign.status_code == own_question.status_code == missing.status_code == 404
    assert junk.status_code == 422 and anon.status_code == 401
    assert "wrong" in [m.get("feedback") for m in exported["conversations"][0]["messages"]]
    assert cleared.status_code == 204 and after_clearing is None
