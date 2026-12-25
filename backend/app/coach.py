"""The study coach: turns a student's own numbers into one next action. Plain rules, no AI calls."""

import datetime as dt
from dataclasses import dataclass

MIN_ANSWERS = 3     # fewer graded answers than this says nothing about a topic
WEAK_BELOW = 0.6
EXAM_SOON_DAYS = 7

TECHNIQUES = {
    "spaced-repetition": ("Spaced repetition", "Reviewing a card just before you would forget it makes the memory last "
                          "longer each time. Reviewing on the day it is due beats cramming later."),
    "active-recall": ("Active recall", "Pulling an answer out of your own head strengthens memory far more than reading "
                      "it again. Answer first, then check."),
    "pomodoro": ("Pomodoro", "Work on one thing for 25 minutes, then rest for 5. A short, fixed block is easier to start "
                 "and keeps your attention fresh."),
    "interleaving": ("Interleaving", "Mixing topics in one sitting feels harder than doing them one by one, but it "
                     "teaches you to spot which method a question needs, as in a real exam."),
}


@dataclass(frozen=True)
class Facts:
    cards_due: int = 0
    open_tasks: tuple[tuple[str, str], ...] = ()  # (plan id, text), nearest exam first
    exam_days: int | None = None  # days until the exam of the plan that owns the first open task
    goal_met: bool = False
    weak_topics: tuple[tuple[str, float], ...] = ()  # (topic, accuracy), weakest first
    goal_minutes: int = 30
    today_minutes: float = 0
    has_material: bool = False


def _action(kind: str, title: str, why: str, href: str, button: str, technique: str) -> dict:
    name, how = TECHNIQUES[technique]
    return {"kind": kind, "title": title, "why": why, "href": href, "button": button,
            "technique": {"name": name, "how": how}}


def _n(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def next_action(f: Facts) -> dict:
    """First rule that applies wins: an exam this week, then due cards, weak topics, the plan, the daily goal."""
    if f.open_tasks:
        plan_id, text = f.open_tasks[0]
        task = _action("plan", text, "This is the next open task in your study plan for today.", f"/plans/{plan_id}",
                       "Open my plan", "active-recall")
    if f.open_tasks and f.exam_days is not None and f.exam_days <= EXAM_SOON_DAYS:
        return {**task, "why": ("Your exam is today" if f.exam_days == 0 else f"Your exam is in {_n(f.exam_days, 'day')}")
                + ", so today's plan comes first."}
    if f.cards_due:
        return _action("review", f"Review {_n(f.cards_due, 'due flashcard')}",
                       "These cards are due now. Each day you wait, more of them slip.", "/flashcards", "Start review",
                       "spaced-repetition")
    if len(f.weak_topics) >= 2 and f.goal_met:
        a, b = f.weak_topics[0][0], f.weak_topics[1][0]
        return _action("mix", f"Mix {a} and {b} in one quiz", "You reached today's goal. These are your two weakest topics.",
                       "/quiz", "Make a quiz", "interleaving")
    if f.weak_topics:
        topic, acc = f.weak_topics[0]
        return _action("weak", f"Practise {topic}", f"You get {round(acc * 100)}% of these questions right, your lowest topic.",
                       "/quiz", "Make a quiz", "active-recall")
    if f.open_tasks:
        return task
    if not f.has_material:
        return _action("start", "Add your first study material",
                       "Upload notes or a chapter, and the coach can start from what you are studying.", "/documents",
                       "Add a document", "active-recall")
    if not f.goal_met:
        left = f.goal_minutes - f.today_minutes
        return _action("focus", f"Study for {_n(max(1, round(left)), 'more minute')}",
                       f"That completes today's goal of {_n(f.goal_minutes, 'minute')}.", "/focus", "Start the timer", "pomodoro")
    return _action("done", "You are done for today", "Goal reached and nothing is due. Rest counts too, or test yourself once more.",
                   "/quiz", "Make a quiz", "active-recall")


def weak_topics(topics: list[dict]) -> tuple[tuple[str, float], ...]:
    """From GET /quizzes/weak-topics rows (weakest first)."""
    return tuple((t["topic"], t["accuracy"]) for t in topics
                 if t["topic"] and t["total"] >= MIN_ANSWERS and t["accuracy"] < WEAK_BELOW)


def streak(good_days: set[dt.date], today: dt.date) -> int:
    """Days in a row up to now. Today not being done yet does not break it; a missed yesterday does."""
    day = today if today in good_days else today - dt.timedelta(days=1)
    n = 0
    while day in good_days:
        n += 1
        day -= dt.timedelta(days=1)
    return n
