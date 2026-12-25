import json

import anyio

from app.chat.checker import parse_flags
from app.chat.service import ChatRequest, run_chat, start_conversation
from app.config import Settings
from app.llm.router import LLMRouter
from app.main import app
from app.models import Message
from sqlalchemy import select
import pytest

from tests.conftest import SECRET
from tests.fakes import FakeProvider, ScriptedProvider
from tests.integration.test_chat import PHOTO, hdr, last, ledger, make_client, names, parse_sse
from tests.integration.test_search import EMB, _ingest

GOOD, BAD = "Plants make glucose [1].", "Plants make glucose [1]. They glow at night [1]."
FINE, FLAG = json.dumps({"unsupported": []}), json.dumps({"unsupported": ["They glow at night"]})


async def ask(maker, tmp_path, responses, **kw):
    await _ingest(maker, tmp_path, "alice", "a1", PHOTO)
    llm = ScriptedProvider(responses, **{k: kw.pop(k) for k in ("fail_on_call",) if k in kw})
    try:
        async with await make_client(maker, tmp_path, [llm], **{"chat_checker_enabled": True, **kw}) as c:
            ev = parse_sse((await c.post("/chat", headers=hdr(), json={"message": "photosynthesis sunlight glucose?"})).text)
            conv = ev[0][1]["conversation_id"]
            stored = (await c.get(f"/conversations/{conv}/messages", headers=hdr())).json()[-1]
            usage = (await c.get("/me/usage", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    return llm, ev, last(ev, "done"), stored, usage


async def test_supported_answer_gets_the_badge(pg_sessionmaker, tmp_path):
    llm, ev, done, stored, usage = await ask(pg_sessionmaker, tmp_path, [GOOD, FINE])
    assert names(ev) == ["meta", "token", "checking", "done"] and llm.calls == 2
    assert done["verification"] == {"status": "supported", "revised": False, "unsupported": []} and "content" not in done
    assert stored["verification"] == done["verification"] and stored["content"] == GOOD
    assert "Photosynthesis converts" in llm.prompts[1][1]["content"]
    assert len(await ledger(pg_sessionmaker, "alice", "verify")) == 1
    assert usage["requests_today"] == 1  # the check does not use up the student's daily requests


async def test_unsupported_claim_is_rewritten_once_and_rechecked(pg_sessionmaker, tmp_path):
    llm, _, done, stored, _ = await ask(pg_sessionmaker, tmp_path, [BAD, FLAG, GOOD, FINE])
    assert llm.calls == 4 and "They glow at night" in llm.prompts[2][-1]["content"]
    assert done["content"] == stored["content"] == GOOD
    assert done["verification"] == {"status": "supported", "revised": True, "unsupported": []}


async def test_never_more_than_one_rewrite(pg_sessionmaker, tmp_path):
    llm, _, done, _, _ = await ask(pg_sessionmaker, tmp_path, [BAD, FLAG, BAD, FLAG])
    assert llm.calls == 4 and done["verification"]["status"] == "flagged"
    assert done["verification"]["unsupported"] == ["They glow at night"]


async def test_rewrite_without_citations_is_rejected(pg_sessionmaker, tmp_path):
    llm, _, done, stored, _ = await ask(pg_sessionmaker, tmp_path, [BAD, FLAG, "Sorry, I cannot."])
    assert llm.calls == 3 and stored["content"] == BAD and done["verification"]["status"] == "flagged"


async def test_a_cut_off_rewrite_never_replaces_the_answer(pg_sessionmaker, tmp_path):
    long = GOOD + " More." * 200  # over the 100-token limit set here
    _, _, done, stored, _ = await ask(pg_sessionmaker, tmp_path, [BAD, FLAG, long, FINE], chat_max_tokens=100)
    assert stored["content"] == BAD and done["verification"]["status"] == "flagged"


@pytest.mark.parametrize("stop_at", ["token", "checking"])
async def test_closing_the_tab_loses_neither_text_nor_metering(pg_sessionmaker, tmp_path, stop_at):
    """Starlette cancels the stream's scope on disconnect, so do exactly that here."""
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a1", PHOTO)

    class Slow(ScriptedProvider):
        async def stream(self, messages, *, max_tokens, temperature):
            self.calls += 1
            if self.calls == 2:
                await anyio.sleep(30)  # the checker never answers
            yield GOOD
            if stop_at == "token":
                await anyio.sleep(30)

    s = Settings(jwt_secret=SECRET, chat_checker_enabled=True)
    req = ChatRequest(message="photosynthesis sunlight glucose?")
    conv, hist = await start_conversation(pg_sessionmaker, "alice", req, 6)
    with anyio.move_on_after(20) as limit:
        async with anyio.create_task_group() as tg:
            async def consume():
                async for name, _ in run_chat(maker=pg_sessionmaker, user_id="alice", conversation_id=conv, history=hist,
                                              req=req, embedder=EMB, router=LLMRouter([Slow([])]), settings=s):
                    if name == stop_at:
                        tg.start_soon(stop)

            async def stop():
                await anyio.sleep(0.5)
                tg.cancel_scope.cancel()

            tg.start_soon(consume)
    assert not limit.cancelled_caught
    async with pg_sessionmaker() as db:
        rows = (await db.execute(select(Message).where(Message.role == "assistant"))).scalars().all()
    assert [r.content for r in rows] == [GOOD]
    assert len(await ledger(pg_sessionmaker, "alice", "chat")) == 1
    assert len(await ledger(pg_sessionmaker, "alice", "verify")) == (1 if stop_at == "checking" else 0)


async def test_broken_checker_claims_nothing_and_keeps_the_answer(pg_sessionmaker, tmp_path):
    for kw in ({"responses": [GOOD, "looks fine to me!"]}, {"responses": [GOOD], "fail_on_call": {1}}):
        _, _, done, stored, _ = await ask(pg_sessionmaker, tmp_path, **kw)
        assert done["verification"]["status"] == "unavailable" and stored["content"] == GOOD
        async with pg_sessionmaker() as s:
            await s.execute(Message.__table__.delete())
            from app.models import Document
            await s.execute(Document.__table__.delete())
            await s.commit()


async def test_uncited_answer_is_not_checked_and_switch_works(pg_sessionmaker, tmp_path):
    llm, _, done, _, _ = await ask(pg_sessionmaker, tmp_path, ["No citation here."])
    assert llm.calls == 1 and "verification" not in done


async def test_switch_off(pg_sessionmaker, tmp_path):
    llm, ev, done, _, _ = await ask(pg_sessionmaker, tmp_path, [GOOD], chat_checker_enabled=False)
    assert llm.calls == 1 and "verification" not in done and "checking" not in names(ev)


@pytest.mark.parametrize("raw", ["[]", '{"ok": true}', '{"unsupported": "none"}', '{"unsupported": [1]}', '{"unsupported": [" "]}', "fine"])
def test_malformed_verdict_is_an_error_not_a_pass(raw):
    with pytest.raises(ValueError):
        parse_flags(raw)


def test_checker_prefers_a_different_provider_and_shares_cooldowns():
    r = LLMRouter([FakeProvider("a"), FakeProvider("b")])
    other = r.avoiding("a")
    assert [p.name for p in other.providers] == ["b", "a"] and [p.name for p in r.providers] == ["a", "b"]
    r._trip(r.providers[1], "x")
    assert [p.name for p in other._available()] == ["a"]
