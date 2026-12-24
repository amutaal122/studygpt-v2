from datetime import date, timedelta

import pytest

from app.plan.schedule import Topic, build_schedule, clean_topics, parse_topics

START = date(2030, 1, 1)


def sched(n_days, topics, minutes=60):
    return build_schedule(topics, START, START + timedelta(days=n_days), minutes)


def texts(days):
    return [t["text"] for d in days for t in d["tasks"]]


def test_one_entry_per_day_before_the_exam_with_unique_task_ids():
    days = sched(10, [Topic("A"), Topic("B"), Topic("C")])
    assert len(days) == 10 and days[0]["date"] == "2030-01-01" and days[-1]["date"] == "2030-01-10"
    ids = [t["id"] for d in days for t in d["tasks"]]
    assert len(ids) == len(set(ids)) and all(d["minutes"] == 60 for d in days)


def test_every_topic_is_studied_then_revised_and_the_last_day_is_light():
    days = sched(14, [Topic("Cells"), Topic("Energy"), Topic("Genes")])
    t = texts(days)
    for name in ("Cells", "Energy", "Genes"):
        assert any(x.startswith("Study: " + name) for x in t)
    assert any("Take a practice quiz" in x for x in t)
    assert [x["kind"] for x in days[-1]["tasks"]] == ["revise"] and "Rest" in days[-1]["tasks"][0]["text"]
    first_quiz = next(i for i, d in enumerate(days) if any(x["kind"] == "quiz" for x in d["tasks"]))
    last_study = max(i for i, d in enumerate(days) if any(x["kind"] == "study" for x in d["tasks"]))
    assert last_study < first_quiz


def test_heavier_topics_get_more_days():
    days = sched(20, [Topic("Small", 1), Topic("Big", 5)])
    t = texts(days)
    assert sum(x.startswith("Study: Big") for x in t) > 2 * sum(x.startswith("Study: Small") for x in t)


def test_more_topics_than_days_still_lists_every_topic():
    days = sched(3, [Topic(f"T{i}") for i in range(8)])
    t = " ".join(texts(days))
    assert len(days) == 3 and all(f"Study: T{i}" in t for i in range(8))


def test_one_day_before_the_exam_still_works_and_bad_input_is_rejected():
    assert len(sched(1, [Topic("A")])) == 1
    with pytest.raises(ValueError):
        sched(0, [Topic("A")])
    with pytest.raises(ValueError):
        sched(5, [])


def test_clean_topics_trims_dedupes_and_clamps():
    got = clean_topics([{"name": "  - Cells  ", "weight": 9}, {"name": "cells"}, {"name": 5}, "Energy", {"name": ""},
                        {"name": "Genes", "weight": 2}])
    assert [(t.name, t.weight) for t in got] == [("Cells", 3), ("Energy", 3), ("Genes", 2)]
    assert len(clean_topics([f"t{i}" for i in range(40)])) == 12


def test_parse_topics_handles_fences_prose_and_junk():
    assert [t.name for t in parse_topics('Here:\n```json\n{"topics":[{"name":"A","weight":4}]}\n```')] == ["A"]
    assert [t.name for t in parse_topics('["A","B"]')] == ["A", "B"]
    assert parse_topics("no json") == [] and parse_topics('{"topics": "x"}') == []
