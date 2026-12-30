"""The study-only gate and the answer checker still apply when our own model writes the answer."""

import json

from app.main import app
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import PHOTO, answer_text, hdr, last, make_client, parse_sse
from tests.integration.test_search import _ingest


async def test_own_model_answers_but_hosted_models_gate_and_check_it(pg_sessionmaker, tmp_path):
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a1", PHOTO)
    own = ScriptedProvider(["Plants make glucose [1]. They glow at night [1]."], name="studygpt")
    own.own = True
    hosted = ScriptedProvider([json.dumps({"label": "study"}), json.dumps({"unsupported": ["They glow at night"]}),
                               "Plants make glucose [1].", json.dumps({"unsupported": []}),
                               json.dumps({"label": "off_topic"})], name="groq")
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [own, hosted], study_only=True,
                                     chat_checker_enabled=True) as c:
            ask = {"message": "photosynthesis sunlight glucose?"}
            ev = parse_sse((await c.post("/chat", headers=hdr(), json=ask)).text)
            assert answer_text(ev).endswith("glow at night [1].") and own.calls == 1
            done = last(ev, "done")
            assert done["model"] == "studygpt/m1" and done["content"] == "Plants make glucose [1]."
            assert done["verification"]["revised"] is True and hosted.calls == 4

            ev = parse_sse((await c.post("/chat", headers=hdr(), json={"message": "who is the hottest singer"})).text)
            assert last(ev, "done")["kind"] == "off_topic" and own.calls == 1
    finally:
        app.dependency_overrides.clear()
