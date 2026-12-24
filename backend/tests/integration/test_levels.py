import json

from sqlalchemy import select

from app.levels import level_rules
from app.main import app
from app.models import User
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import hdr, make_client
from tests.integration.test_flashcards import c1, cj
from tests.integration.test_quiz import add_doc, q_mcq1, quiz_json
from tests.integration.test_summaries import GOOD

SCH, UNI, COMP = level_rules("school"), level_rules("university"), level_rules("competitive")


async def test_preferences_save_validate_and_clear(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider(["x"])]) as c:
            first = (await c.get("/me/preferences", headers=hdr())).json()
            put = await c.put("/me/preferences", headers=hdr(), json={"level": "university"})
            bad = await c.put("/me/preferences", headers=hdr(), json={"level": "phd"})
            got = (await c.get("/me/preferences", headers=hdr())).json()
            cleared = await c.put("/me/preferences", headers=hdr(), json={"level": None})
    finally:
        app.dependency_overrides.clear()
    assert first == {"level": None} and put.json() == {"level": "university"} and bad.status_code == 422
    assert got == {"level": "university"} and cleared.json() == {"level": None}
    async with pg_sessionmaker() as s:
        assert (await s.get(User, "alice")).level is None


async def test_request_level_beats_saved_default_in_every_mode(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider(["Answer.", GOOD, quiz_json(q_mcq1()), cj(c1())])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            await c.put("/me/preferences", headers=hdr(), json={"level": "university"})
            r1 = await c.post("/chat", headers=hdr(), json={"message": "explain", "grounding": "general", "level": "school"})
            r2 = await c.post("/summaries", headers=hdr(), json={"level": "competitive"})
            r3 = await c.post("/quizzes", headers=hdr(), json={"n_questions": 1, "types": ["mcq"]})  # saved default
            r4 = await c.post("/flashcards/decks", headers=hdr(), json={"n_cards": 1, "level": "school"})
            bad = await c.post("/quizzes", headers=hdr(), json={"level": "kindergarten"})
    finally:
        app.dependency_overrides.clear()
    assert [r.status_code for r in (r1, r2, r3, r4)] == [200, 200, 201, 201] and bad.status_code == 422
    sys = [p[0]["content"] for p in llm.prompts]
    assert SCH in sys[0] and COMP in sys[1] and UNI in sys[2] and SCH in sys[3]
    assert all(sum(x in s for x in (SCH, UNI, COMP)) == 1 for s in sys)


async def test_summary_cache_is_per_level(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([GOOD, GOOD])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            a = await c.post("/summaries", headers=hdr(), json={"level": "school"})
            b = await c.post("/summaries", headers=hdr(), json={"level": "school"})
            d = await c.post("/summaries", headers=hdr(), json={"level": "competitive"})
    finally:
        app.dependency_overrides.clear()
    assert (a.json()["cached"], b.json()["cached"], d.json()["cached"]) == (False, True, False)


async def test_chat_answer_mode_reaches_the_prompt_and_is_validated(pg_sessionmaker, tmp_path):
    from app.levels import mode_rules
    llm = ScriptedProvider(["Hint.", "Plain."])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            a = await c.post("/chat", headers=hdr(), json={"message": "explain gravity", "grounding": "general", "mode": "socratic"})
            b = await c.post("/chat", headers=hdr(), json={"message": "explain gravity", "grounding": "general"})
            bad = await c.post("/chat", headers=hdr(), json={"message": "hi there friend", "mode": "hack"})
    finally:
        app.dependency_overrides.clear()
    assert a.status_code == 200 and b.status_code == 200 and bad.status_code == 422
    assert mode_rules("socratic") in llm.prompts[0][0]["content"] and mode_rules("socratic") not in llm.prompts[1][0]["content"]
