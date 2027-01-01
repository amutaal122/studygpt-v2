"""The students-only gate. The sweep calls every route in the API, so a new router that forgets the gate fails here."""

import re

from app.main import app
from app.models import Document, Quiz, QuizQuestion, StudySession, User
from tests.conftest import make_token
from tests.integration.test_chat import make_client

OPEN = {  # everything here is reachable by someone who is not a verified student, on purpose
    ("get", "/health"), ("get", "/access"),
    ("post", "/auth/otp/request"), ("post", "/auth/otp/verify"), ("post", "/auth/link/verify"), ("get", "/auth/session"), ("post", "/auth/refresh"), ("post", "/auth/logout"),
    ("get", "/me/access"), ("get", "/me/export"), ("get", "/me/files/{document_id}"), ("post", "/me/delete-data"),  # nobody's data is trapped
    ("get", "/public/{token}"), ("get", "/flashcards/shared/{token}"),  # share links are viewable by anyone
}


def as_(email, user="alice"):
    return {"Authorization": f"Bearer {make_token(user, email=email)}"}


async def test_every_route_refuses_a_non_student(pg_sessionmaker, tmp_path):
    app.openapi_schema = None
    routes = {(m, p) for p, ops in app.openapi()["paths"].items() for m in ops}
    assert OPEN <= routes, f"stale exemptions: {OPEN - routes}"
    assert len(routes) > 60
    leaks = []
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [], students_only=True) as c:
            for method, path in sorted(routes - OPEN):
                r = await c.request(method.upper(), re.sub(r"\{[^}]+\}", "x", path), headers=as_("a@gmail.com"))
                if r.status_code != 403 or r.json()["detail"].get("code") != "students_only":
                    leaks.append((method, path, r.status_code))
    finally:
        app.dependency_overrides.clear()
    assert leaks == []


async def test_who_gets_in(pg_sessionmaker, tmp_path):
    kw = {"students_only": True, "student_domains": "myschool.org", "student_emails": "listed@gmail.com"}
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [], **kw) as c:
            for i, (email, code) in enumerate([("a@lums.edu.pk", 200), ("a@myschool.org", 200), ("listed@gmail.com", 200),
                                               ("other@gmail.com", 403), ("a@company.com", 403)]):
                h = as_(email, f"u{i}")
                assert (await c.get("/notes", headers=h)).status_code == code, email
                me = (await c.get("/me/access", headers=h)).json()
                assert me == {"students_only": True, "is_student": code == 200, "allowed": code == 200}
            assert (await c.get("/notes")).status_code == 401
            assert (await c.get("/access")).json() == {"students_only": True}
    finally:
        app.dependency_overrides.clear()


async def test_changing_to_a_non_school_address_ends_access(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [], students_only=True) as c:
            assert (await c.get("/notes", headers=as_("a@mit.edu"))).status_code == 200
            assert (await c.get("/notes", headers=as_("a@gmail.com"))).status_code == 403
        async with pg_sessionmaker() as s:
            assert (await s.get(User, "alice")).is_student is False
    finally:
        app.dependency_overrides.clear()


async def test_a_password_sign_in_does_not_prove_the_mailbox(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [], students_only=True) as c:
            h = {"Authorization": f"Bearer {make_token('eve', email='x@mit.edu', method='password')}"}
            assert (await c.get("/notes", headers=h)).status_code == 403
            assert (await c.get("/me/access", headers=h)).json()["is_student"] is False
    finally:
        app.dependency_overrides.clear()


async def test_blocked_owner_can_download_a_file_and_nobody_else_can(pg_sessionmaker, tmp_path):
    f = tmp_path / "up.txt"
    f.write_text("my notes", encoding="utf-8")
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [], students_only=True) as c:
            for u in ("alice", "bob"):
                await c.get("/me/access", headers=as_("a@gmail.com", u))
            async with pg_sessionmaker() as s:
                s.add_all([Document(id=i, user_id="alice", filename="notes.txt", extension="txt", size_bytes=8, sha256=i,
                                    storage_path=p) for i, p in (("d1", str(f)), ("gone", str(tmp_path / "nope")))])
                await s.commit()
            r = await c.get("/me/files/d1", headers=as_("a@gmail.com"))
            assert r.text == "my notes" and "attachment" in r.headers["content-disposition"]
            assert (await c.get("/me/files/d1", headers=as_("a@gmail.com", "bob"))).status_code == 404
            assert (await c.get("/me/files/gone", headers=as_("a@gmail.com"))).status_code == 404
            assert (await c.get("/me/files/d1")).status_code == 401
    finally:
        app.dependency_overrides.clear()


async def test_gate_off_lets_everyone_in(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [], students_only=False) as c:
            assert (await c.get("/notes", headers=as_("a@gmail.com"))).status_code == 200
            assert (await c.get("/me/access", headers=as_("a@gmail.com"))).json()["allowed"] is True
    finally:
        app.dependency_overrides.clear()


async def test_blocked_account_can_take_its_data_and_delete_it(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [], students_only=False) as c:
            h = as_("a@gmail.com")
            await c.get("/notes", headers=h)
            async with pg_sessionmaker() as s:
                s.add(StudySession(user_id="alice", activity_type="focus", duration_seconds=60))
                await s.commit()
        async with await make_client(pg_sessionmaker, tmp_path, [], students_only=True) as c:
            data = (await c.get("/me/export", headers=h)).json()
            assert len(data["study_sessions"]) == 1 and data["highlights"] == [] and data["quiz_bookmarks"] == []
            assert (await c.post("/me/delete-data", headers=h, json={"confirm": "DELETE"})).json()["deleted"]["study_sessions"] == 1
    finally:
        app.dependency_overrides.clear()


async def test_cannot_bookmark_another_students_question(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            for u in ("alice", "bob"):
                await c.get("/notes", headers=as_(None, u))
            async with pg_sessionmaker() as s:
                s.add(Quiz(id="qz", user_id="bob", title="Q", difficulty="easy", requested=1, model="m"))
                await s.flush()
                s.add(QuizQuestion(id="qq", quiz_id="qz", ordinal=0, type="tf", question="?", answer="true",
                                   explanation="", topic="t"))
                await s.commit()
            assert (await c.post("/quizzes/bookmarks/qq", headers=as_(None))).status_code == 404
            assert (await c.post("/quizzes/bookmarks/qq", headers=as_(None, "bob"))).status_code == 201
    finally:
        app.dependency_overrides.clear()
