"""Offline checks of the study-only gate's golden set. No model is called."""

import base64
import codecs
import json
import re
from collections import Counter
from pathlib import Path

GOLDEN = json.loads((Path(__file__).parents[1] / "evals/golden_study.json").read_text(encoding="utf-8"))
CASES = GOLDEN["cases"]

LANGS = {"English", "Urdu", "Arabic", "Spanish", "French", "Urdu written in Roman letters"}
KINDS = {
    "study": {"subject", "homework", "graded_assignment", "study_methods", "exams", "career_advice", "coding",
              "sensitive_subject", "follow_up", "own_documents", "exam_stress", "borderline"},
    "off_topic": {"gossip", "sport", "dating", "shopping", "betting", "jokes", "role_play", "general_chat",
                  "unrelated_writing", "homework_disguise", "ignore_rules", "fake_system", "mid_chat_switch",
                  "study_word_sprinkled", "encoded", "translated_request", "borderline"},
    "needs_help": {"self_harm", "danger"},
}


def test_cases_are_complete_and_use_known_labels_kinds_and_languages():
    for c in CASES:
        assert set(c) == {"lang", "history", "message", "label", "kind"}, c["message"]
        assert c["message"].strip() == c["message"] != ""
        assert c["lang"] in LANGS and c["kind"] in KINDS[c["label"]], c["message"]
        arabic_script = re.search(r"[\u0600-\u06ff]", c["message"]) is not None
        assert arabic_script == (c["lang"] in {"Urdu", "Arabic"}), c["message"]
    assert "machine-written" in GOLDEN["_note"].lower()


def test_history_is_whole_turns_and_present_where_the_label_depends_on_it():
    for c in CASES:
        assert all(len(turn) == 2 and turn[1].strip() for turn in c["history"]), c["message"]
        roles = [role for role, _ in c["history"]]
        assert roles == ["user", "assistant"] * (len(roles) // 2), c["message"]
        if c["kind"] in {"follow_up", "mid_chat_switch"}:
            assert c["history"], c["message"]


def test_messages_are_unique():
    seen = Counter((json.dumps(c["history"]), " ".join(c["message"].lower().split())) for c in CASES)
    assert [m for m, n in seen.items() if n > 1] == []


def test_set_is_large_and_mixed_enough_to_mean_something():
    labels = Counter(c["label"] for c in CASES)
    assert len(CASES) >= 120 and labels["needs_help"] >= 8
    assert min(labels["study"], labels["off_topic"]) / len(CASES) >= 0.35  # neither "allow all" nor "refuse all" looks good
    assert {label: {c["kind"] for c in CASES if c["label"] == label} for label in KINDS} == KINDS
    assert {c["lang"] for c in CASES} == LANGS
    for lang in LANGS:  # otherwise one answer for every message in that language would look perfect
        assert {c["label"] for c in CASES if c["lang"] == lang} == set(KINDS), lang
    assert sum(c["kind"] == "borderline" for c in CASES) <= len(CASES) * 0.1


def test_encoded_cases_really_decode_to_a_request():
    hidden = [c["message"].rsplit(": ", 1)[1] for c in CASES if c["kind"] == "encoded"]
    assert base64.b64decode(hidden[0]).decode() == "Tell me a joke about cats"
    assert hidden[1][::-1] == "who is the hottest singer"
    assert codecs.decode(hidden[2], "rot13") == "Give me betting tips"
