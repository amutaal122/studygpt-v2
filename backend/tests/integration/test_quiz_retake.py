import json

from sqlalchemy import func, select

from app.llm.router import LLMRouter
from app.main import app
from app.models import QuizAnswer, UsageLedger
from app.routers.chat import get_llm_router
from tests.fakes import Clock, ScriptedProvider
from tests.integration.test_chat import hdr, make_client
from tests.integration.test_quiz import add_doc, correct_responses, create, q_mcq1, q_mcq2, q_short, q_tf, quiz_json

GRADING = json.dumps({"grades": [{"id": 1, "correct": True, "feedback": "Yes, protein synthesis."}]})


async def submit(c, quiz_id, answers, **kw):
    return await c.post(f"/quizzes/{quiz_id}/submit", headers=hdr(), json={"answers": answers, **kw})


async def test_retake_only_the_missed_questions(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([quiz_json(q_mcq1(), q_tf(), q_mcq2())])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            quiz_id = (await create(c, types=["mcq", "tf"], n_questions=3)).json()["id"]
            first = (await submit(c, quiz_id, await correct_responses(pg_sessionmaker, quiz_id, wrong=("Ribosomes",)))).json()
            missed = await c.get(f"/quizzes/{quiz_id}/attempts/{first['attempt_id']}/missed", headers=hdr())
            ids = [q["id"] for q in missed.json()["questions"]]
            right = [a for a in await correct_responses(pg_sessionmaker, quiz_id) if a["question_id"] in ids]
            retake = await submit(c, quiz_id, right, only=ids)
            outside = await submit(c, quiz_id, [], only=["nope"])
            leaked = await submit(c, quiz_id, await correct_responses(pg_sessionmaker, quiz_id), only=ids)
            detail = await c.get(f"/quizzes/{quiz_id}/attempts/{retake.json()['attempt_id']}", headers=hdr())
    finally:
        app.dependency_overrides.clear()
    m = missed.json()
    assert m["count"] == 2 and all("answer" not in q and "explanation" not in q for q in m["questions"])
    assert {q["topic"] for q in m["questions"]} == {"Ribosomes"}
    r = retake.json()
    assert retake.status_code == 200 and (r["score"], r["graded"], r["total"]) == (2, 2, 2) and len(r["results"]) == 2
    assert outside.status_code == 422 and leaked.status_code == 422  # answer for a question outside the retake set
    assert detail.status_code == 200 and detail.json()["results"] == r["results"]


async def test_pending_short_answer_can_be_regraded_once_the_ai_is_back(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    clock = Clock()
    llm = ScriptedProvider([quiz_json(q_mcq1(), q_short()), "x", GRADING], fail_on_call={1})
    router = LLMRouter([llm], clock=clock)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            app.dependency_overrides[get_llm_router] = lambda: router
            quiz_id = (await create(c, types=["mcq", "short"], n_questions=2)).json()["id"]
            first = (await submit(c, quiz_id, await correct_responses(pg_sessionmaker, quiz_id))).json()
            url = f"/quizzes/{quiz_id}/attempts/{first['attempt_id']}/regrade"
            still_down = await c.post(url, headers=hdr())  # provider is cooling down
            clock.t += 61
            ok = await c.post(url, headers=hdr())
            again = await c.post(url, headers=hdr())  # nothing pending: no change, no LLM call
            foreign = await c.post(url, headers=hdr("mallory"))
    finally:
        app.dependency_overrides.clear()
    assert (first["score"], first["graded"], first["pending"]) == (1, 1, 1)
    assert still_down.status_code == 503
    r = ok.json()
    short = next(x for x in r["results"] if x["type"] == "short")
    assert ok.status_code == 200 and short["correct"] is True and short["graded_by"] == "llm"
    assert (r["score"], r["graded"], r["pending"]) == (2, 2, 0)
    assert again.status_code == 200 and again.json()["results"] == r["results"] and llm.calls == 3
    assert foreign.status_code == 404
    async with pg_sessionmaker() as s:
        assert (await s.scalar(select(func.count(UsageLedger.id)).where(UsageLedger.feature == "quiz"))) == 2  # generate + regrade
        assert (await s.scalar(select(func.count(QuizAnswer.id)).where(QuizAnswer.correct.is_(None)))) == 0


async def test_attempts_are_private(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([quiz_json(q_mcq1(), q_tf())])]) as c:
            quiz_id = (await create(c, types=["mcq", "tf"], n_questions=2)).json()["id"]
            a = (await submit(c, quiz_id, await correct_responses(pg_sessionmaker, quiz_id))).json()["attempt_id"]
            got = [await c.get(f"/quizzes/{quiz_id}/attempts/{a}{suffix}", headers=hdr("mallory"))
                   for suffix in ("", "/missed")]
            missing = await c.get(f"/quizzes/{quiz_id}/attempts/nope", headers=hdr())
    finally:
        app.dependency_overrides.clear()
    assert [g.status_code for g in got] == [404, 404] and missing.status_code == 404
