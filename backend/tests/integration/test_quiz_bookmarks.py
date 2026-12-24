import json

import pytest

from app.models import Quiz, QuizQuestion, User
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import hdr, make_client
from tests.integration.test_quiz import add_doc, q_mcq1, q_tf, quiz_json


@pytest.mark.asyncio
class TestQuizBookmarks:
    async def test_bookmark_list_unbookmark(self, pg_sessionmaker, tmp_path):
        await add_doc(pg_sessionmaker, tmp_path)
        llm = ScriptedProvider([quiz_json(q_mcq1(), q_tf())])
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            # Create a quiz to get questions
            r = await c.post("/quizzes", headers=hdr(), json={"n_questions": 2, "types": ["mcq", "tf"]})
            assert r.status_code == 201
            quiz = r.json()
            q1_id = quiz["questions"][0]["id"]
            q2_id = quiz["questions"][1]["id"]

            # Bookmark first question
            r = await c.post(f"/quizzes/bookmarks/{q1_id}", headers=hdr(), json={"note": "Important for exam"})
            assert r.status_code == 201
            assert r.json()["question_id"] == q1_id
            assert r.json()["note"] == "Important for exam"

            # Bookmark second question without note
            r = await c.post(f"/quizzes/bookmarks/{q2_id}", headers=hdr())
            assert r.status_code == 201
            assert r.json()["note"] is None

            # List bookmarks
            r = await c.get("/quizzes/bookmarks", headers=hdr())
            assert r.status_code == 200
            bookmarks = r.json()
            assert len(bookmarks) == 2
            # newest first
            assert bookmarks[0]["question"]["id"] == q2_id
            assert bookmarks[1]["question"]["id"] == q1_id
            assert bookmarks[1]["note"] == "Important for exam"
            # includes question data
            assert "question" in bookmarks[0]
            assert "options" in bookmarks[0]["question"]
            assert "answer" in bookmarks[0]["question"]
            assert "quiz_title" in bookmarks[0]

            # Upsert: bookmark again with updated note
            r = await c.post(f"/quizzes/bookmarks/{q1_id}", headers=hdr(), json={"note": "Updated note"})
            assert r.status_code == 201
            assert r.json()["note"] == "Updated note"

            # Verify upsert worked
            r = await c.get("/quizzes/bookmarks", headers=hdr())
            notes = {b["question"]["id"]: b["note"] for b in r.json()}
            assert notes[q1_id] == "Updated note"
            assert len(r.json()) == 2  # still 2, not 3

            # Unbookmark
            r = await c.delete(f"/quizzes/bookmarks/{q1_id}", headers=hdr())
            assert r.status_code == 204

            # Verify removal
            r = await c.get("/quizzes/bookmarks", headers=hdr())
            assert len(r.json()) == 1
            assert r.json()[0]["question"]["id"] == q2_id

    async def test_bookmark_nonexistent_question(self, pg_sessionmaker, tmp_path):
        await add_doc(pg_sessionmaker, tmp_path)
        llm = ScriptedProvider([quiz_json(q_mcq1())])
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.post("/quizzes/bookmarks/nonexistent", headers=hdr(), json={"note": "test"})
            assert r.status_code == 404

    async def test_unbookmark_nonexistent_is_silent(self, pg_sessionmaker, tmp_path):
        await add_doc(pg_sessionmaker, tmp_path)
        llm = ScriptedProvider([quiz_json(q_mcq1())])
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.delete("/quizzes/bookmarks/nonexistent", headers=hdr())
            assert r.status_code == 204
