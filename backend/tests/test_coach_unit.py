import datetime as dt

from app.coach import Facts, next_action, streak, weak_topics

D = dt.date(2026, 1, 10)
TASK = (("p1", "Read chapter 2"),)
WEAK = (("Algebra", 0.2), ("Optics", 0.5))


def kind(**kw):
    return next_action(Facts(has_material=True, **kw))["kind"]


def test_priority_order():
    assert kind(open_tasks=TASK, exam_days=3, cards_due=9, weak_topics=WEAK) == "plan"
    assert kind(open_tasks=TASK, exam_days=30, cards_due=9, weak_topics=WEAK) == "review"
    assert kind(open_tasks=TASK, exam_days=30, weak_topics=WEAK) == "weak"
    assert kind(weak_topics=WEAK, goal_met=True) == "mix"
    assert kind(open_tasks=TASK, exam_days=30) == "plan"
    assert kind(today_minutes=10) == "focus"
    assert kind(today_minutes=30, goal_met=True) == "done"
    assert next_action(Facts())["kind"] == "start"


def test_every_action_explains_itself_and_reads_well():
    a = next_action(Facts(cards_due=1))
    assert a["title"] == "Review 1 due flashcard" and a["technique"]["name"] == "Spaced repetition" and a["href"].startswith("/")
    assert next_action(Facts(has_material=True, today_minutes=29.8))["title"] == "Study for 1 more minute"


def test_weak_topics_need_enough_answers():
    rows = [{"topic": "A", "accuracy": 0.0, "total": 1}, {"topic": "B", "accuracy": 0.3, "total": 5},
            {"topic": "", "accuracy": 0.1, "total": 9}, {"topic": "C", "accuracy": 0.6, "total": 9}]
    assert weak_topics(rows) == (("B", 0.3),)


def test_streak():
    days = lambda *ago: {D - dt.timedelta(days=i) for i in ago}  # noqa: E731
    assert streak(days(0, 1, 2), D) == 3
    assert streak(days(1, 2), D) == 2  # today is not over yet
    assert streak(days(0, 2, 3), D) == 1
    assert streak(days(2, 3), D) == 0 and streak(set(), D) == 0
