"""Study levels: how deep and in what style content is written. A level changes wording and emphasis only;
facts still come from the student's sources (grounded modes) and the grounding/citation rules always win."""

from typing import Literal

Level = Literal["school", "university", "competitive"]
LEVELS = ("school", "university", "competitive")

_RULES = {
    "school": (
        "Level: school student. Use everyday words and short sentences, one idea at a time. Explain with a simple "
        "everyday analogy or example, define every technical term when first used, and avoid heavy notation or "
        "advanced detail the student has not met yet."),
    "university": (
        "Level: university student. Use precise subject terminology, state assumptions, and show the reasoning "
        "or derivation, not only the result. Connect the idea to related concepts and mention limits or edge cases "
        "where the material supports it."),
    "competitive": (
        "Level: competitive-exam candidate. Be concise and exam-oriented: key facts, formulas and definitions up "
        "front, common traps and misconceptions, quick methods and time-savers, and how a question on this is "
        "usually asked. Prefer plausible, misconception-based wrong options in multiple-choice questions."),
}


def level_rules(level: str | None) -> str:
    """Prompt text for a level, or '' for none/unknown. Safe to append to any system prompt."""
    if level not in _RULES:
        return ""
    return _RULES[level] + " This only affects wording, depth and emphasis: never add facts beyond the sources."
