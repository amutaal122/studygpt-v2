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


AnswerMode = Literal["tutor", "simple", "steps", "exam", "socratic"]

_MODE_RULES = {
    "simple": (
        "Answer style: explain like the student is 10 years old. Tiny words, short sentences, one concrete everyday "
        "analogy, no jargon unless you define it right away. Keep it under about 120 words."),
    "steps": (
        "Answer style: step by step. Use a numbered list, one action per step, show intermediate results, and end "
        "with a line starting 'Answer:'. If the question is not a problem to solve, break the explanation into "
        "numbered steps."),
    "exam": (
        "Answer style: a model exam answer. Lead with the key points as concise bullets or short paragraphs, one "
        "per likely mark, include the definitions and formulas an examiner expects, and finish with one line "
        "starting 'Common mistakes:'."),
    "socratic": (
        "Answer style: Socratic coach. Do not give the full answer straight away. Ask one or two short guiding "
        "questions, give a small hint from the material, and invite the student to try. Reveal the full answer only "
        "if the student asks for it or has made an attempt. Still cite any fact you use."),
}


def mode_rules(mode: str | None) -> str:
    """Prompt text for a slash-command answer style; '' for the default tutor style or unknown values."""
    return _MODE_RULES.get(mode or "", "")


def level_rules(level: str | None) -> str:
    """Prompt text for a level, or '' for none/unknown. Safe to append to any system prompt."""
    if level not in _RULES:
        return ""
    return _RULES[level] + " This only affects wording, depth and emphasis: never add facts beyond the sources."
