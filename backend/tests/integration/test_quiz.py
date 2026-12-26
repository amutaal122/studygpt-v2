import json

from sqlalchemy import func, select, update

from app.ingestion.service import ingest_document
from app.main import app
from app.models import Document, Plan, Quiz, QuizAnswer, QuizAttempt, QuizQuestion, UsageLedger, User
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import EMB, hdr, make_client

P1 = ("Mitochondria are organelles found in most eukaryotic cells. They generate most of the cell's supply of "
      "adenosine triphosphate, which is used as a source of chemical energy. Mitochondria also help regulate the "
      "cell cycle and cell growth.")
P2 = ("Ribosomes are molecular machines that synthesize proteins by translating messenger RNA. They are found free "
      "in the cytoplasm and attached to the endoplasmic reticulum. Ribosomes exist as one large and one small subunit.")
Q1 = "They generate most of the cell's supply of adenosine triphosphate, which is used as a source of chemical energy."
Q2 = "Ribosomes are molecular machines that synthesize proteins by translating messenger RNA."
Q3 = "They are found free in the cytoplasm and attached to the endoplasmic reticulum."


async def add_doc(maker, tmp_path, user_id="alice", doc_id="d1"):
    f = tmp_path / f"{doc_id}.txt"
    f.write_text(P1 + "\n\n" + P2, encoding="utf-8")
    async with maker() as s:
        if await s.get(User, user_id) is None:
            s.add(User(id=user_id, plan_code="free"))
            await s.flush()
        s.add(Document(id=doc_id, user_id=user_id, filename="cells.txt", extension="txt", size_bytes=1,
                       sha256=doc_id.ljust(64, "0"), storage_path=str(f)))
        await s.commit()
        await ingest_document(s, doc_id, EMB, max_chars=400)  # two chunks, each > 200 chars


def q_mcq1(**kw):
    return {"type": "mcq", "question": "Which organelle generates most of the cell's ATP?",
            "options": ["Mitochondria", "Ribosome", "Nucleus", "Golgi apparatus"], "answer_index": 0,
            "explanation": "Mitochondria generate most of the ATP.", "source": 1, "quote": Q1, "topic": "Mitochondria", **kw}


def q_tf(**kw):
    return {"type": "tf", "question": "Ribosomes synthesize proteins.", "answer": True,
            "explanation": "Ribosomes translate mRNA into protein.", "source": 2, "quote": Q2, "topic": "Ribosomes", **kw}


def q_short(**kw):
    return {"type": "short", "question": "What do ribosomes do?", "expected_answer": "They synthesize proteins.",
            "key_points": ["protein synthesis"], "explanation": "They translate mRNA.", "source": 2, "quote": Q2,
            "topic": "Ribosomes", **kw}


def q_mcq2(**kw):
    return {"type": "mcq", "question": "Where are ribosomes found?",
            "options": ["Cytoplasm and endoplasmic reticulum", "Only the nucleus", "Only mitochondria", "Outside cells"],
            "answer_index": 0, "explanation": "They are free or attached to the ER.", "source": 2, "quote": Q3,
            "topic": "Ribosomes", **kw}


def quiz_json(*qs):
    return json.dumps({"questions": list(qs)})


async def create(c, **body):
    return await c.post("/quizzes", headers=hdr(), json={"n_questions": 4, "types": ["mcq", "tf", "short"], **body})


async def correct_responses(maker, quiz_id, wrong=()):
    """Build answers from the stored key; questions whose topic is in `wrong` get a wrong answer."""
    async with maker() as s:
        qs = (await s.execute(select(QuizQuestion).where(QuizQuestion.quiz_id == quiz_id)
                              .order_by(QuizQuestion.ordinal))).scalars().all()
    out = []
    for q in qs:
        if q.type == "mcq":
            resp = str((int(q.answer) + 1) % 4) if q.topic in wrong else q.answer
        elif q.type == "tf":
            resp = ("false" if q.answer == "true" else "true") if q.topic in wrong else q.answer
        else:
            resp = "They build proteins from mRNA."
        out.append({"question_id": q.id, "response": resp})
    return out


FOUR = quiz_json(q_mcq1(), q_tf(), q_short(), q_mcq2())


async def test_create_quiz_hides_answers_and_persists_source_backed_questions(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([FOUR])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await create(c)
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["count"] == 4 and body["requested"] == 4
    assert [q["type"] for q in body["questions"]] == ["mcq", "tf", "short", "mcq"]
    for q in body["questions"]:  # nothing that gives the answer away
        assert not ({"answer", "explanation", "source", "quote", "expected_answer", "answer_index"} & set(q))
    assert all(len(q["options"]) == 4 for q in body["questions"] if q["type"] == "mcq")
    assert "\"quote\"" in llm.prompts[0][0]["content"] and "<source id=\"1\"" in llm.prompts[0][0]["content"]

    async with pg_sessionmaker() as s:
        stored = (await s.execute(select(QuizQuestion).order_by(QuizQuestion.ordinal))).scalars().all()
        ledger = (await s.execute(select(UsageLedger).where(UsageLedger.feature == "quiz"))).scalars().all()
    assert stored[0].source["quote"] == Q1 and stored[0].source["filename"] == "cells.txt"
    assert stored[0].options[int(stored[0].answer)] == "Mitochondria"
    assert len(ledger) == 1 and ledger[0].tokens_in > 0


async def test_invented_questions_are_dropped_and_quiz_still_created(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    fake = q_tf(question="The sun is a star made of hydrogen.", quote="The sun is a star made mostly of hydrogen gas.")
    llm = ScriptedProvider([quiz_json(q_mcq1(), q_tf(), fake)])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await create(c, n_questions=3)
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 201
    assert r.json()["count"] == 2 and r.json()["requested"] == 3
    assert llm.calls == 2  # one retry to make up the shortfall


async def test_unparseable_first_reply_is_retried(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider(["Sorry, here are some questions: 1) ...", FOUR])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await create(c)
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 201 and r.json()["count"] == 4 and llm.calls == 2
    assert "Do not repeat" not in llm.prompts[1][1]["content"]  # nothing valid yet, so nothing to avoid


async def test_retry_asks_to_avoid_questions_already_accepted(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([quiz_json(q_mcq1()), quiz_json(q_tf(), q_short(), q_mcq2())])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await create(c)
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 201 and r.json()["count"] == 4
    assert "Which organelle generates most of the cell's ATP?" in llm.prompts[1][1]["content"]


async def test_all_questions_invalid_gives_502_and_saves_nothing(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    bad = quiz_json(q_mcq1(quote="Totally made up sentence that is not in the document at all."))
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([bad])]) as c:
            r = await create(c)
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 502
    async with pg_sessionmaker() as s:
        assert (await s.execute(select(func.count(Quiz.id)))).scalar_one() == 0


async def test_no_documents_422_and_providers_down_503(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([FOUR])]) as c:
            r_none = await create(c)
        await add_doc(pg_sessionmaker, tmp_path)
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([FOUR], fail_on_call={0})]) as c:
            r_down = await create(c)
    finally:
        app.dependency_overrides.clear()
    assert r_none.status_code == 422 and "Upload a document" in r_none.json()["detail"]
    assert r_down.status_code == 503


async def test_request_validation(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([FOUR])]) as c:
            assert (await create(c, n_questions=0)).status_code == 422
            assert (await create(c, n_questions=21)).status_code == 422
            assert (await create(c, types=["essay"])).status_code == 422
            assert (await create(c, types=[])).status_code == 422
            assert (await create(c, difficulty="insane")).status_code == 422
    finally:
        app.dependency_overrides.clear()


async def test_submit_grades_mcq_tf_and_reports_weak_topics(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([quiz_json(q_mcq1(), q_tf(), q_mcq2())])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            quiz_id = (await create(c, types=["mcq", "tf"], n_questions=3)).json()["id"]
            answers = await correct_responses(pg_sessionmaker, quiz_id, wrong=("Ribosomes",))
            r = await c.post(f"/quizzes/{quiz_id}/submit", headers=hdr(), json={"answers": answers})
            attempts = (await c.get(f"/quizzes/{quiz_id}/attempts", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200, r.text
    res = r.json()
    assert (res["score"], res["graded"], res["total"], res["pending"]) == (1, 3, 3, 0)
    assert res["percentage"] == 33.3 and llm.calls == 1  # grading MCQ/TF made no LLM call
    by_topic = {t["topic"]: t for t in res["by_topic"]}
    assert by_topic["Mitochondria"]["accuracy"] == 1.0 and by_topic["Ribosomes"]["accuracy"] == 0.0
    assert res["weak_topics"] == ["Ribosomes"]
    first = res["results"][0]
    assert first["correct"] is True and first["correct_answer"] == "Mitochondria"
    assert first["explanation"] and first["source"]["quote"] == Q1 and first["source"]["page"] is None
    assert len(attempts) == 1 and attempts[0]["score"] == 1


async def test_unanswered_counts_as_wrong_and_bad_submissions_are_rejected(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([quiz_json(q_mcq1(), q_tf())])]) as c:
            quiz_id = (await create(c, types=["mcq", "tf"], n_questions=2)).json()["id"]
            empty = await c.post(f"/quizzes/{quiz_id}/submit", headers=hdr(), json={"answers": []})
            answers = await correct_responses(pg_sessionmaker, quiz_id)
            dup = await c.post(f"/quizzes/{quiz_id}/submit", headers=hdr(), json={"answers": [answers[0], answers[0]]})
            foreign = await c.post(f"/quizzes/{quiz_id}/submit", headers=hdr(),
                                   json={"answers": [{"question_id": "not-in-this-quiz", "response": "0"}]})
    finally:
        app.dependency_overrides.clear()
    assert (empty.json()["score"], empty.json()["graded"]) == (0, 2)
    assert dup.status_code == 422 and foreign.status_code == 422


async def test_short_answers_are_graded_by_the_llm_with_quota_recorded(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    grading = json.dumps({"grades": [{"id": 1, "correct": True, "feedback": "Yes, protein synthesis."}]})
    llm = ScriptedProvider([quiz_json(q_mcq1(), q_short()), grading])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            quiz_id = (await create(c, types=["mcq", "short"], n_questions=2)).json()["id"]
            answers = await correct_responses(pg_sessionmaker, quiz_id)
            res = (await c.post(f"/quizzes/{quiz_id}/submit", headers=hdr(), json={"answers": answers})).json()
    finally:
        app.dependency_overrides.clear()
    short = next(r for r in res["results"] if r["type"] == "short")
    assert short["correct"] is True and short["graded_by"] == "llm" and short["feedback"].startswith("Yes")
    assert (res["score"], res["graded"], res["pending"]) == (2, 2, 0) and llm.calls == 2
    assert "They synthesize proteins." in llm.prompts[1][1]["content"]  # expected answer is given to the grader
    async with pg_sessionmaker() as s:
        n = (await s.execute(select(func.count(UsageLedger.id)).where(UsageLedger.feature == "quiz"))).scalar_one()
    assert n == 2  # one for generation, one for grading


async def test_short_answer_stays_pending_when_the_grader_is_down(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([quiz_json(q_mcq1(), q_short())], fail_on_call={1})
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            quiz_id = (await create(c, types=["mcq", "short"], n_questions=2)).json()["id"]
            answers = await correct_responses(pg_sessionmaker, quiz_id)
            r = await c.post(f"/quizzes/{quiz_id}/submit", headers=hdr(), json={"answers": answers})
    finally:
        app.dependency_overrides.clear()
    res = r.json()
    short = next(x for x in res["results"] if x["type"] == "short")
    assert r.status_code == 200 and short["correct"] is None and short["graded_by"] == "pending"
    assert (res["score"], res["graded"], res["total"], res["pending"]) == (1, 1, 2, 1)  # excluded from the score


async def test_blank_short_answer_is_wrong_without_calling_the_llm(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([quiz_json(q_mcq1(), q_short())])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            quiz_id = (await create(c, types=["mcq", "short"], n_questions=2)).json()["id"]
            answers = [a for a in await correct_responses(pg_sessionmaker, quiz_id)]
            for a in answers:
                if a["response"].startswith("They build"):
                    a["response"] = "   "
            res = (await c.post(f"/quizzes/{quiz_id}/submit", headers=hdr(), json={"answers": answers})).json()
    finally:
        app.dependency_overrides.clear()
    assert llm.calls == 1 and (res["score"], res["graded"]) == (1, 2)


async def test_quizzes_are_private(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([FOUR])]) as c:
            quiz_id = (await create(c)).json()["id"]
            bob = hdr("bob")
            codes = [(await c.get(f"/quizzes/{quiz_id}", headers=bob)).status_code,
                     (await c.get(f"/quizzes/{quiz_id}/attempts", headers=bob)).status_code,
                     (await c.post(f"/quizzes/{quiz_id}/submit", headers=bob, json={"answers": []})).status_code,
                     (await c.get("/quizzes/nope", headers=hdr())).status_code]
            bobs_list = (await c.get("/quizzes", headers=bob)).json()
            mine = (await c.get("/quizzes", headers=hdr())).json()
            r_unauth = await c.get("/quizzes")
    finally:
        app.dependency_overrides.clear()
    assert codes == [404, 404, 404, 404] and bobs_list == [] and [q["id"] for q in mine] == [quiz_id]
    assert r_unauth.status_code == 401


async def test_quiz_cannot_use_another_users_documents(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path, user_id="alice", doc_id="alice-doc")
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([FOUR])]) as c:
            r = await c.post("/quizzes", headers=hdr("bob"), json={"document_ids": ["alice-doc"]})
            r_pick = await c.post("/quizzes", headers=hdr("alice"), json={"document_ids": ["alice-doc"], "n_questions": 4,
                                                                           "types": ["mcq", "tf", "short"]})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 422  # bob has no documents, and cannot reach alice's
    assert r_pick.status_code == 201


async def test_weak_topics_aggregate_across_attempts(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([quiz_json(q_mcq1(), q_tf(), q_mcq2())])]) as c:
            quiz_id = (await create(c, types=["mcq", "tf"], n_questions=3)).json()["id"]
            for wrong in (("Ribosomes",), ("Ribosomes", "Mitochondria")):
                ans = await correct_responses(pg_sessionmaker, quiz_id, wrong=wrong)
                await c.post(f"/quizzes/{quiz_id}/submit", headers=hdr(), json={"answers": ans})
            topics = (await c.get("/quizzes/weak-topics", headers=hdr())).json()
            others = (await c.get("/quizzes/weak-topics", headers=hdr("bob"))).json()
    finally:
        app.dependency_overrides.clear()
    by = {t["topic"]: t for t in topics}
    assert by["Ribosomes"] == {"topic": "Ribosomes", "correct": 0, "total": 4, "accuracy": 0.0, "weak": True}
    assert by["Mitochondria"]["correct"] == 1 and by["Mitochondria"]["total"] == 2 and by["Mitochondria"]["weak"] is True
    assert topics[0]["topic"] == "Ribosomes" and others == []  # weakest first, and private


async def test_quota_blocks_generation_but_not_grading_a_deterministic_quiz(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([quiz_json(q_mcq1(), q_tf())])]) as c:
            quiz_id = (await create(c, types=["mcq", "tf"], n_questions=2)).json()["id"]
            async with pg_sessionmaker() as s:
                await s.execute(update(Plan).where(Plan.code == "free").values(monthly_token_cap=10))
                s.add(UsageLedger(user_id="alice", feature="chat", model="x", tokens_in=500, tokens_out=500))
                await s.commit()
            blocked = await create(c, types=["mcq", "tf"], n_questions=2)
            answers = await correct_responses(pg_sessionmaker, quiz_id)
            graded = await c.post(f"/quizzes/{quiz_id}/submit", headers=hdr(), json={"answers": answers})
    finally:
        app.dependency_overrides.clear()
    assert blocked.status_code == 429 and blocked.json()["detail"]["upgrade"] is True
    assert graded.status_code == 200 and graded.json()["score"] == 2


async def test_questions_already_made_survive_a_retry_with_every_provider_down(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([quiz_json(q_mcq1(), q_tf())], fail_on_call={1})
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await create(c)
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 201 and r.json()["count"] == 2 and llm.calls == 2
