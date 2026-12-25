import json
from pathlib import Path

import pytest

from app.chat.language import NOT_FOUND, detect, language_rule

GOLDEN = json.loads((Path(__file__).parents[1] / "evals/golden_checker.json").read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("c", GOLDEN, ids=lambda c: f"{c['lang']}-{c['passage']}")
def test_golden_questions(c):
    assert detect(c["question"]) == c["lang"]


@pytest.mark.parametrize("text,lang", [
    ("photosynthesis kya hai", "Urdu written in Roman letters"), ("photosynthesis کیا ہے؟", "Urdu"),
    ("What does کتاب mean?", "English"), ("mitosis", None), ("", None), ("12345 + 7", None),
    ("Was ist Photosynthese in Pflanzen?", "German"), ("O que é fotossíntese e como funciona?", "Portuguese"),
    ("Che cosa è la fotosintesi?", "Italian"), ("Photosynthesis explain karo", None),
    ("یہ Law of Conservation of Energy کیا ہے؟", "Urdu"), ("光合作用是什么？", None), ("فتوسنتز چیست", None),
])
def test_edges(text, lang):
    assert detect(text) == lang


def test_rule_lets_the_student_ask_for_another_language_and_is_silent_when_unsure():
    assert "unless the student asks" in language_rule("What is mitosis and how does it work?")
    assert language_rule("mitosis") == ""


def test_refusals_are_in_the_language_they_claim():
    assert all(detect(text) == lang for lang, text in NOT_FOUND.items())
