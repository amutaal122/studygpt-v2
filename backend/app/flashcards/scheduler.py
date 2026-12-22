"""Spaced-repetition scheduling: SM-2 (SuperMemo 2) behind a small, swappable interface.

Why SM-2 and not FSRS: FSRS needs tuned model weights that must be exact to schedule well; they are not
reproduced here. `schedule()` is the only function the rest of the app calls, so FSRS can replace it later.

Ratings map to SM-2 quality q: again=1 (fail), hard=3, good=4, easy=5.
  - fail (q<3): repetitions reset, a lapse is counted, card returns in 10 minutes, ease unchanged
  - pass: interval = 1 day, then 6 days, then previous interval * ease; ease += 0.1 - (5-q)*(0.08 + (5-q)*0.02),
    never below 1.3
"""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

QUALITY = {"again": 1, "hard": 3, "good": 4, "easy": 5}
MIN_EASE = 1.3
DEFAULT_EASE = 2.5
RELEARN_MINUTES = 10
MAX_INTERVAL_DAYS = 3650


@dataclass(frozen=True)
class CardState:
    ease: float = DEFAULT_EASE
    interval_days: int = 0
    repetitions: int = 0
    lapses: int = 0


def schedule(state: CardState, rating: str, now: datetime) -> tuple[CardState, datetime]:
    """Return the new state and the next due time. Pure function: no I/O, no clock."""
    q = QUALITY[rating]  # KeyError for an unknown rating: callers validate first
    if q < 3:
        return replace(state, interval_days=0, repetitions=0, lapses=state.lapses + 1), now + timedelta(minutes=RELEARN_MINUTES)
    ease = max(MIN_EASE, round(state.ease + 0.1 - (5 - q) * (0.08 + (5 - q) * 0.02), 2))
    if state.repetitions == 0:
        interval = 1
    elif state.repetitions == 1:
        interval = 6
    else:
        interval = max(state.interval_days + 1, round(state.interval_days * ease))  # always grows
    interval = min(interval, MAX_INTERVAL_DAYS)
    return (replace(state, ease=ease, interval_days=interval, repetitions=state.repetitions + 1),
            now + timedelta(days=interval))


def _label(delta: timedelta) -> str:
    minutes = round(delta.total_seconds() / 60)
    if minutes < 60:
        return f"{minutes}m"
    days = round(delta.total_seconds() / 86400)
    return f"{days}d" if days < 365 else f"{round(days / 365, 1)}y"


def preview(state: CardState, now: datetime) -> dict[str, str]:
    """What each button would schedule, e.g. {'again': '10m', 'good': '6d'} (shown on the review buttons)."""
    return {r: _label(schedule(state, r, now)[1] - now) for r in QUALITY}
