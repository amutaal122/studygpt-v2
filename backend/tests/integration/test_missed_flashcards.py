from sqlalchemy import func, select

from app.main import app
from app.models import Card, Deck, UsageLedger
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import hdr, make_client
from tests.integration.test_quiz import add_doc, correct_responses, create, q_mcq1, q_mcq2, q_tf, quiz_json
from tests.integration.test_quiz_retake import submit


async def make(c, maker):
    quiz_id = (await create(c, types=["mcq", "tf"], n_questions=3)).json()["id"]
    first = (await submit(c, quiz_id, await correct_responses(maker, quiz_id, wrong=("Ribosomes",)))).json()
    return quiz_id, first["attempt_id"]


async def test_missed_questions_become_flashcards_once_with_no_ai_call(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([quiz_json(q_mcq1(), q_tf(), q_mcq2())])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            quiz_id, attempt = await make(c, pg_sessionmaker)
            r = await c.post(f"/quizzes/{quiz_id}/attempts/{attempt}/flashcards", headers=hdr())
            again = await c.post(f"/quizzes/{quiz_id}/attempts/{attempt}/flashcards", headers=hdr())
            deck = (await c.get(f"/flashcards/decks/{r.json()['deck_id']}", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    b = r.json()
    assert r.status_code == 201 and b["title"].startswith("Missed: ") and (b["added"], b["already_there"]) == (2, 0)
    assert again.json()["deck_id"] == b["deck_id"] and (again.json()["added"], again.json()["already_there"]) == (0, 2)
    cards = deck["cards"]
    assert len(cards) == 2 and {c["topic"] for c in cards} == {"Ribosomes"}
    tf = next(c for c in cards if c["front"] == "Ribosomes synthesize proteins.")
    assert tf["back"].startswith("True") and "translate mRNA" in tf["back"]  # the answer, then the explanation
    assert all(c["source"].get("quote") for c in cards)  # the source quote travels with the card
    assert len(llm.prompts) == 1  # only the quiz itself used the AI
    async with pg_sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(Deck).where(Deck.title.like("Missed:%"))) == 1
        assert await s.scalar(select(func.count()).select_from(UsageLedger).where(UsageLedger.feature == "flashcards")) == 0


async def test_nothing_missed_and_other_students_attempts(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([quiz_json(q_mcq1(), q_tf(), q_mcq2())])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            quiz_id = (await create(c, types=["mcq", "tf"], n_questions=3)).json()["id"]
            perfect = (await submit(c, quiz_id, await correct_responses(pg_sessionmaker, quiz_id))).json()["attempt_id"]
            none = await c.post(f"/quizzes/{quiz_id}/attempts/{perfect}/flashcards", headers=hdr())
            foreign = await c.post(f"/quizzes/{quiz_id}/attempts/{perfect}/flashcards", headers=hdr("mallory"))
            nope = await c.post(f"/quizzes/{quiz_id}/attempts/nope/flashcards", headers=hdr())
    finally:
        app.dependency_overrides.clear()
    assert none.status_code == 422 and foreign.status_code == 404 and nope.status_code == 404
    async with pg_sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(Card)) == 0


async def test_a_second_attempt_only_adds_new_misses(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([quiz_json(q_mcq1(), q_tf(), q_mcq2())])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            quiz_id, a1 = await make(c, pg_sessionmaker)
            await c.post(f"/quizzes/{quiz_id}/attempts/{a1}/flashcards", headers=hdr())
            a2 = (await submit(c, quiz_id, await correct_responses(pg_sessionmaker, quiz_id, wrong=("Mitochondria",)))).json()["attempt_id"]
            r = await c.post(f"/quizzes/{quiz_id}/attempts/{a2}/flashcards", headers=hdr())
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 201 and r.json()["added"] == 1 and r.json()["already_there"] == 0
    async with pg_sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(Card)) == 3
