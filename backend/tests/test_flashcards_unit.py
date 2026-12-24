from datetime import datetime, timezone

from app.flashcards.generate import validate_cards
from app.flashcards.scheduler import CardState, MIN_EASE, preview, schedule
from app.quiz.validate import SourceChunk

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_sm2_good_sequence_grows_1_6_then_by_ease():
    s, _ = schedule(CardState(), "good", NOW)
    assert (s.interval_days, s.repetitions) == (1, 1)
    s, _ = schedule(s, "good", NOW)
    assert s.interval_days == 6
    s, due = schedule(s, "good", NOW)
    assert s.interval_days == 15 and (due - NOW).days == 15  # round(6 * 2.5)


def test_again_resets_counts_lapse_and_returns_in_10_minutes():
    s = CardState(ease=2.5, interval_days=15, repetitions=3)
    s, due = schedule(s, "again", NOW)
    assert (s.interval_days, s.repetitions, s.lapses, s.ease) == (0, 0, 1, 2.5)
    assert (due - NOW).total_seconds() == 600


def test_ease_floor_and_interval_always_grows():
    s = CardState()
    for _ in range(3):
        s, _ = schedule(s, "hard", NOW)
    assert s.ease >= MIN_EASE
    s = CardState(ease=MIN_EASE, interval_days=1, repetitions=2)
    nxt, _ = schedule(s, "hard", NOW)
    assert nxt.interval_days > s.interval_days and nxt.ease == MIN_EASE


def test_easy_raises_ease_and_preview_labels():
    s, _ = schedule(CardState(), "easy", NOW)
    assert s.ease == 2.6
    p = preview(CardState(), NOW)
    assert p["again"] == "10m" and p["good"] == "1d"


CH = SourceChunk(n=1, chunk_id="c1", document_id="d", filename="f.txt", page=1, heading=None,
                 text="Mitochondria generate most of the cell's supply of ATP, the chemical energy source.")
QUOTE = "Mitochondria generate most of the cell's supply of ATP"


def card(**kw):
    return {"front": "What do mitochondria generate?", "back": "Most of the cell's ATP.", "source": 1,
            "quote": QUOTE, "topic": "Mitochondria", **kw}


def test_validate_keeps_good_and_drops_bad():
    seen: set[str] = set()
    ok, _ = validate_cards([card()], [CH], seen)
    assert len(ok) == 1 and ok[0].source["quote"] == QUOTE
    bad = [card(front="Another?", quote="Mitochondria make all the sugar in plants."), card(source=9, front="Q2 here?"),
           card(front="Same", back="Same"), card(front="What do mitochondria generate?"), "junk"]
    ok2, reasons = validate_cards(bad, [CH], seen)
    assert ok2 == [] and len(reasons) == 5
