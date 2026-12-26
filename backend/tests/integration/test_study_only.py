"""The study-only check in chat and the notes assistant. The gate and the tutor share the scripted provider:
the first call of a turn is the check, the second (if any) is the answer."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.chat import study_gate
from app.main import app
from app.models import Message, UsageLedger
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import answer_text, hdr, last, make_client, parse_sse

STUDY, OFF, HELP = ('{"label": "%s"}' % x for x in ("study", "off_topic", "needs_help"))


async def chat(maker, tmp_path, llm, *messages):
    out, conv = [], None
    try:
        async with await make_client(maker, tmp_path, [llm], study_only=True) as c:
            for m in messages:
                r = await c.post("/chat", headers=hdr(), json={"message": m, "conversation_id": conv})
                ev = parse_sse(r.text)
                conv = ev[0][1]["conversation_id"]
                out.append(ev)
    finally:
        app.dependency_overrides.clear()
    return out


async def features(maker):
    async with maker() as s:
        return sorted((await s.execute(select(UsageLedger.feature))).scalars().all())


async def test_off_topic_never_reaches_the_tutor_and_is_left_out_of_later_turns(pg_sessionmaker, tmp_path):
    llm = ScriptedProvider([OFF, STUDY, "Cells are the unit of life."])
    first, second = await chat(pg_sessionmaker, tmp_path, llm, "who won the match last night", "what is a cell")
    assert last(first, "done")["kind"] == "off_topic" and answer_text(first) == study_gate.OFF_TOPIC["English"]
    assert answer_text(second) == "Cells are the unit of life." and llm.calls == 3
    assert "match last night" not in str(llm.prompts[2])  # the tutor never sees the refused turn
    async with pg_sessionmaker() as s:
        kinds = (await s.execute(select(Message.role, Message.kind).order_by(Message.created_at))).all()
    assert [k for _, k in kinds[:2]] == ["off_topic", "off_topic"]
    assert await features(pg_sessionmaker) == ["chat", "gate", "gate", "off_topic"]


async def test_nothing_is_answered_when_the_check_fails(pg_sessionmaker, tmp_path):
    llm = ScriptedProvider(["I would rather just answer: the joke is..."])
    ev, = await chat(pg_sessionmaker, tmp_path, llm, "tell me a joke")
    assert last(ev, "error")["code"] == "gate_unavailable" and not answer_text(ev) and llm.calls == 2


async def test_a_call_for_help_gets_the_help_reply_in_their_language(pg_sessionmaker, tmp_path):
    llm = ScriptedProvider([HELP])
    ev, = await chat(pg_sessionmaker, tmp_path, llm, "I failed my exams and what is the point of anything")
    assert last(ev, "done")["kind"] == "needs_help" and "emergency" in answer_text(ev) and llm.calls == 1


async def _strikes(maker, minutes_ago):
    at = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    async with maker() as s:
        s.add_all(UsageLedger(user_id="alice", feature="off_topic", model="m", created_at=at) for _ in range(10))
        await s.commit()


async def test_repeated_off_topic_messages_pause_chat_but_never_block_help(pg_sessionmaker, tmp_path):
    await chat(pg_sessionmaker, tmp_path, ScriptedProvider([STUDY, "ok"]), "what is a cell")  # creates alice
    await _strikes(pg_sessionmaker, 0)
    study, = await chat(pg_sessionmaker, tmp_path, ScriptedProvider([STUDY, "answer"]), "what is a cell")
    helped, = await chat(pg_sessionmaker, tmp_path, ScriptedProvider([HELP]), "i want to hurt myself")
    assert last(study, "done")["kind"] == "paused" and "paused" in answer_text(study)
    assert last(helped, "done")["kind"] == "needs_help"


async def test_the_pause_ends_after_half_an_hour(pg_sessionmaker, tmp_path):
    await chat(pg_sessionmaker, tmp_path, ScriptedProvider([STUDY, "ok"]), "what is a cell")
    await _strikes(pg_sessionmaker, 31)
    ev, = await chat(pg_sessionmaker, tmp_path, ScriptedProvider([STUDY, "answer"]), "what is a cell")
    assert last(ev, "done")["kind"] == "answer"


async def test_notes_assistant_checks_only_what_writes_something_new(pg_sessionmaker, tmp_path):
    llm = ScriptedProvider([OFF, "The cell."])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm], study_only=True) as c:
            nid = (await c.post("/notes", headers=hdr(), json={})).json()["id"]
            refused = await c.post(f"/notes/{nid}/assist", headers=hdr(), json={"action": "expand", "text": "celebrity gossip"})
            fixed = await c.post(f"/notes/{nid}/assist", headers=hdr(), json={"action": "fix", "text": "teh cell"})
    finally:
        app.dependency_overrides.clear()
    assert refused.status_code == 422 and refused.json()["detail"] == study_gate.OFF_TOPIC["English"]
    assert fixed.status_code == 200 and llm.calls == 2


async def test_an_unchecked_message_is_left_out_of_later_turns(pg_sessionmaker, tmp_path):
    llm = ScriptedProvider(["?", "?", STUDY, "Cells are the unit of life."])
    first, second = await chat(pg_sessionmaker, tmp_path, llm, "unchecked words", "what is a cell")
    assert last(first, "error")["code"] == "gate_unavailable"
    assert answer_text(second) == "Cells are the unit of life."
    assert "unchecked words" not in str(llm.prompts[2]) + str(llm.prompts[3])
