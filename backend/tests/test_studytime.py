from datetime import date, datetime, timezone

from app import studytime


def test_the_students_day_starts_five_hours_before_utc_midnight():
    assert studytime.day_start(date(2026, 1, 2)) == datetime(2026, 1, 1, 19, 0, tzinfo=timezone.utc)


def test_local_date_uses_the_students_day():
    from datetime import date, datetime, timezone

    from app import studytime

    late = datetime(2026, 3, 1, 20, 0, tzinfo=timezone.utc)  # 01:00 the next day in Pakistan
    assert studytime.local_date(late) == date(2026, 3, 2)
    assert studytime.local_date(late.replace(tzinfo=None)) == date(2026, 3, 2)
