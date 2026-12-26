import json

from sqlalchemy import select

from app.main import app
from app.models import Summary, UsageLedger
from app.summary.paper import build_report, validate_item
from app.quiz.validate import SourceChunk
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import hdr, make_client
from tests.integration.test_summary_long import add_long_doc

Q = "Explain why idea 3 matters for the exam"  # appears (case-insensitively) in the generated paragraphs below


def chunk(text, n=1):
    return SourceChunk(n, "d1", "c1", "paper.pdf", 1, None, text)


def test_items_are_dropped_unless_their_quote_is_in_the_cited_source():
    src = {1: chunk("Q1. Explain how mitochondria produce ATP. (5 marks)  Q2. Describe the Krebs cycle in detail.")}
    ok = validate_item({"source": 1, "quote": "Explain how mitochondria produce ATP.", "topic": "Respiration",
                        "marks": 5}, src)
    assert ok == {"n": 1, "quote": "Explain how mitochondria produce ATP.", "topic": "Respiration", "marks": 5}
    bad = [{"source": 1, "quote": "Explain how chloroplasts make sugar.", "topic": "Photosynthesis"},  # not in source
           {"source": 2, "quote": "Describe the Krebs cycle in detail.", "topic": "x"},  # no such source
           {"source": 1, "quote": "Q2.", "topic": "x"},  # too short
           {"source": 1, "quote": "Describe the Krebs cycle in detail.", "topic": ""},
           {"source": True, "quote": "Describe the Krebs cycle in detail.", "topic": "x"}, "nope", None]
    assert [validate_item(b, src) for b in bad] == [None] * len(bad)
    assert validate_item({"source": 1, "quote": "describe  the KREBS cycle in detail.", "topic": "t", "marks": "5"}, src)["marks"] is None


def test_report_counts_topics_exactly_and_ranks_by_frequency():
    qs = [{"n": 1, "quote": "Question one about ATP?", "topic": "Respiration", "marks": 5},
          {"n": 2, "quote": "Question two about ribosomes?", "topic": "Cells", "marks": None},
          {"n": 1, "quote": "Question three about the Krebs cycle?", "topic": "respiration ", "marks": 3}]
    text, used = build_report(qs, files=1)
    assert "Found **3** questions in 1 file, grouped into 2 topics" in text
    assert text.index("| Respiration | 2 | 8 |") < text.index("| Cells | 1 | – |")
    assert "- Question one about ATP? (5 marks) [1]" in text and used == [1, 2]
    assert "pipe | in topic".replace("|", "\\|") in build_report(
        [{"n": 1, "quote": "A question with a pipe?", "topic": "pipe | in topic", "marks": None}], 1)[0]


def reply(*items):
    return json.dumps({"questions": list(items)})


async def test_analysis_extracts_validated_questions_and_builds_the_report(pg_sessionmaker, tmp_path):
    await add_long_doc(pg_sessionmaker, tmp_path, n=5)
    # one batch (5 chunks). The quote must be copied from the source text: use the real generated sentence.
    quote = "Detail 3 explains why idea 3 matters for the exam."
    llm = ScriptedProvider([reply({"source": 4, "quote": quote, "topic": "Idea 3", "marks": 4},
                                  {"source": 2, "quote": "Detail 99 explains something that is not there.", "topic": "Made up"},
                                  {"source": 4, "quote": quote, "topic": "Idea 3", "marks": 4})])  # duplicate
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.post("/summaries", headers=hdr(), json={"kind": "past_paper"})
            again = await c.post("/summaries", headers=hdr(), json={"kind": "past_paper"})
            listed = (await c.get("/summaries", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    b = r.json()
    assert r.status_code == 200 and b["kind"] == "past_paper" and b["cached"] is False
    assert "Found **1** question in 1 file" in b["content"] and "| Idea 3 | 1 | 4 |" in b["content"]
    assert "Made up" not in b["content"] and quote in b["content"]
    assert [s["n"] for s in b["sources"]] == [4] and "[4]" in b["content"]
    assert again.json()["cached"] is True and again.json()["id"] == b["id"] and llm.calls == 1
    assert listed[0]["kind"] == "past_paper"
    async with pg_sessionmaker() as s:
        assert len((await s.execute(select(UsageLedger).where(UsageLedger.feature == "summary"))).scalars().all()) == 1


async def test_no_valid_questions_is_502_and_tokens_are_still_recorded(pg_sessionmaker, tmp_path):
    await add_long_doc(pg_sessionmaker, tmp_path, n=5)
    llm = ScriptedProvider([reply({"source": 1, "quote": "A question the model made up entirely.", "topic": "x"})])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.post("/summaries", headers=hdr(), json={"kind": "past_paper"})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 502
    async with pg_sessionmaker() as s:
        assert (await s.execute(select(Summary))).scalars().all() == []
        assert len((await s.execute(select(UsageLedger).where(UsageLedger.feature == "summary"))).scalars().all()) == 1


async def test_long_material_is_read_in_batches_and_capped(pg_sessionmaker, tmp_path):
    await add_long_doc(pg_sessionmaker, tmp_path, n=100)
    llm = ScriptedProvider([reply()])  # nothing found in any batch
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.post("/summaries", headers=hdr(), json={"kind": "past_paper"})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 502 and len(llm.prompts) == 4  # at most 4 batches however long the material
    assert '<source id="13"' in llm.prompts[1][0]["content"]  # later batches keep global source numbers


def test_group_parsing_ignores_anything_malformed_or_repeated():
    from app.summary.paper import parse_groups

    labels = ["ATP production", "electron transport", "ribosome structure", "ribosome function", "membranes"]
    data = {"groups": [{"topic": "Respiration", "labels": [1, 2]},
                       {"topic": "Ribosomes", "labels": [3, 4, 2, 99, True, "x"]},  # 2 already taken; bad entries dropped
                       {"topic": "Alone", "labels": [5]},  # a group of one changes nothing
                       {"topic": "", "labels": [1, 5]}, {"labels": [1, 5]}, "junk"]}
    assert parse_groups(data, labels) == {"atp production": "Respiration", "electron transport": "Respiration",
                                          "ribosome structure": "Ribosomes", "ribosome function": "Ribosomes"}
    assert parse_groups({"groups": "no"}, labels) == {} and parse_groups([], labels) == {}


async def test_similar_topic_labels_are_merged_so_counts_are_not_split(pg_sessionmaker, tmp_path):
    await add_long_doc(pg_sessionmaker, tmp_path, n=5)
    mk = lambda i, topic: {"source": i, "quote": f"Detail {i - 1} explains why idea {i - 1} matters for the exam.",  # noqa: E731
                           "topic": topic, "marks": 2}
    extract = reply(mk(2, "ATP production"), mk(3, "electron transport"), mk(4, "ribosome structure"))
    grouping = json.dumps({"groups": [{"topic": "Respiration", "labels": [1, 2]}]})
    llm = ScriptedProvider([extract, grouping])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.post("/summaries", headers=hdr(), json={"kind": "past_paper"})
    finally:
        app.dependency_overrides.clear()
    body = r.json()["content"]
    assert r.status_code == 200 and llm.calls == 2
    assert "| Respiration | 2 | 4 |" in body and "| ribosome structure | 1 | 2 |" in body


async def test_failed_grouping_still_returns_the_report(pg_sessionmaker, tmp_path):
    await add_long_doc(pg_sessionmaker, tmp_path, n=5)
    mk = lambda i, topic: {"source": i, "quote": f"Detail {i - 1} explains why idea {i - 1} matters for the exam.",  # noqa: E731
                           "topic": topic, "marks": None}
    llm = ScriptedProvider([reply(mk(2, "A"), mk(3, "B"), mk(4, "C")), "not json at all"])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.post("/summaries", headers=hdr(), json={"kind": "past_paper"})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200 and "Found **3** questions" in r.json()["content"]


async def test_found_questions_are_kept_when_every_provider_goes_down_part_way(pg_sessionmaker, tmp_path):
    await add_long_doc(pg_sessionmaker, tmp_path)
    quote = "Detail 3 explains why idea 3 matters for the exam."
    llm = ScriptedProvider([reply({"source": 4, "quote": quote, "topic": "Idea 3"})], fail_on_call={1})
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.post("/summaries", headers=hdr(), json={"kind": "past_paper"})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200 and quote in r.json()["content"]
    async with pg_sessionmaker() as s:
        assert (await s.execute(select(UsageLedger).where(UsageLedger.feature == "summary"))).scalar_one().tokens_in > 0
