from datetime import date, datetime, timezone

from app import studytime


def test_the_students_day_starts_five_hours_before_utc_midnight():
    assert studytime.day_start(date(2026, 1, 2)) == datetime(2026, 1, 1, 19, 0, tzinfo=timezone.utc)
