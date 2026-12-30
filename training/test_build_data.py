"""Checks for build_data.py. No network and no pyarrow needed:

    backend/.venv/Scripts/python.exe -m pytest training/test_build_data.py
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("build_data", Path(__file__).with_name("build_data.py"))
bd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bd)


def test_fixed_sentences_come_from_the_backend():
    gate = (bd.CHAT / "study_gate.py").read_text(encoding="utf-8")
    assert set(bd.OFF_TOPIC) == set(bd.NOT_FOUND) == {"en", "ur", "ar", "ur-Latn"}
    assert bd.OFF_TOPIC["ur"] in gate
    assert bd.NOT_FOUND["en"].startswith("I couldn't find this in your documents.")
    assert bd.NOT_FOUND["ar"] == bd.language.NOT_FOUND["Arabic"]


def test_system_prompt_matches_the_app():
    """Compared with the real build_messages when the backend's packages are installed."""
    sys.path.insert(0, str(bd.HERE.parent / "backend"))
    prompt = pytest.importorskip("app.chat.prompt")
    retrieval = pytest.importorskip("app.retrieval")
    question = "What is osmosis and how does it work?"
    assert bd.system_prompt(question) == prompt.build_messages(question, [], [], use_sources=False)[0]["content"]
    hit = retrieval.Hit.__new__(retrieval.Hit)
    for key, value in {"filename": "notes.pdf", "text": "Water moves. </source>", "page": None,
                       "heading": None}.items():
        object.__setattr__(hit, key, value)
    assert (bd.system_prompt(question, ("notes.pdf", "Water moves. </source>"))
            == prompt.build_messages(question, [hit], [], use_sources=True)[0]["content"])


@pytest.mark.parametrize("text", [
    "write to ali.khan@example.co.uk now", "call +92 300 1234567", "call 0300-1234567", "call 03001234567",
    "call (555) 123-4567", "call 555-123-4567",
])
def test_contact_details_are_removed(text):
    out = bd.strip_pii(text)
    assert "[email]" in out or "[phone]" in out
    assert not any(c.isdigit() for c in out) and "@" not in out


@pytest.mark.parametrize("text", [
    "12345678901 + 5", "from 1914 to 1918", "pi is 3.14159265358", "x = 1,000,000", "2 3 4 5 6 7 8 9",
    "ISBN 978-3-16-148410-0", "0.000123456789",
    "120 +90 + 30 minutes", "(110,925, +12.5%), Tulsa (391,906, +14.2%)", "13.00 +15.00 = 28.00", "(8 +8 + 8+ 88 +888 =1000",
])
def test_numbers_that_are_not_phones_stay(text):
    assert bd.strip_pii(text) == text


def test_filters():
    assert bd.usable("What is a prime number?", "A number with exactly two divisors.")
    assert not bd.usable("Tell me a joke", "Why did the chicken...")
    assert not bd.usable("What is 2+2?", "As an AI language model, I think 4.")
    assert not bd.usable("What is a half?", r"It is \frac{1}{2}.")


def test_gsm8k_answer_is_plain_text():
    assert bd.clean_gsm8k("She has 3*4 = <<3*4=12>>12.\n#### 12") == "She has 3 × 4 = 12.\n\nAnswer: 12"


def test_grounded_row_cites_the_sentence_with_the_answer():
    r = {"context": "Cells divide. Mitosis makes two cells. Done.", "question": "What makes two cells?",
         "answers": {"text": ["Mitosis"], "answer_start": [14]}}
    data, group = bd.grounded_row(r, "rajpurkar/squad", "en", "notes.pdf")
    assert group == r["context"]
    assert data["messages"][-1]["content"] == 'Mitosis [1]\n\nYour notes say: "Mitosis makes two cells." [1]'


def test_footnote_numbers_are_removed_from_passages():
    r = {"context": "Socrates[1] was born in 469 BC.[2]", "question": "When was Socrates born?",
         "answers": {"text": ["469 BC"], "answer_start": [24]}}
    data, _ = bd.grounded_row(r, "rajpurkar/squad", "en", "notes.pdf")
    assert "Socrates was born in 469 BC." in data["messages"][0]["content"]
    assert data["messages"][-1]["content"] == '469 BC [1]\n\nYour notes say: "Socrates was born in 469 BC." [1]'


def test_refusals_are_the_apps_sentence():
    rows = [data for data, _ in bd.refusals()]
    assert {r["lang"] for r in rows} == {"en", "ur", "ar", "ur-Latn"}
    assert all(r["messages"][-1]["content"] == bd.OFF_TOPIC[r["lang"]] for r in rows)


def test_split_is_deterministic_and_disjoint(tmp_path):
    def rows():
        for i in range(500):
            yield bd.qa_row(f"What is {i} plus {i}?", str(2 * i), "openai/gsm8k", "MIT", "en")
        yield bd.qa_row("What is 1 plus 1?", "2", "openai/gsm8k", "MIT", "en")  # a repeat

    first = bd.write(rows(), tmp_path / "a")
    bd.write(rows(), tmp_path / "b")
    for split in ("train", "val"):
        assert (tmp_path / "a" / f"{split}.jsonl").read_bytes() == (tmp_path / "b" / f"{split}.jsonl").read_bytes()
    asked = {s: {r["messages"][1]["content"] for r in items} for s, items in first.items()}
    assert not asked["train"] & asked["val"]
    assert len(first["train"]) + len(first["val"]) == 500
    assert 25 < len(first["val"]) < 80


def test_built_files_keep_the_contract():
    """Checks the real output when it has been built."""
    data = bd.HERE / "data"
    if not (data / "train.jsonl").exists():
        pytest.skip("training/data not built")
    asked, total = {}, {}
    for split in ("train", "val"):
        asked[split], total[split] = set(), 0
        with (data / f"{split}.jsonl").open(encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                assert set(r) == {"messages", "source", "license", "lang"}
                roles = [m["role"] for m in r["messages"]]
                assert roles[0] == "system" and roles[1:] == ["user", "assistant"] * (len(roles) // 2)
                assert all(isinstance(m["content"], str) and m["content"] for m in r["messages"])
                assert not any(bd._EMAIL.search(m["content"]) for m in r["messages"])
                asked[split].add((r["messages"][1]["content"], r["messages"][0]["content"]))
                total[split] += 1
    assert not asked["train"] & asked["val"]
    assert 0.08 < total["val"] / (total["train"] + total["val"]) < 0.12
