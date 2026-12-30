"""The student's calendar day. A fixed offset from UTC (no tz database needed): see study_utc_offset_hours."""

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import Date, cast, func, literal_column

from app.config import get_settings


def study_tz() -> timezone:
    return timezone(timedelta(hours=get_settings().study_utc_offset_hours))


def today() -> date:
    return datetime.now(study_tz()).date()


def local_date(moment: datetime) -> date:
    """The student's calendar day of a stored (UTC) timestamp. SQLite hands them back without a zone."""
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).astimezone(study_tz()).date()


def day_start(day: date) -> datetime:
    """The moment `day` begins for the student, in UTC so it compares with stored timestamps."""
    return datetime.combine(day, time(), study_tz()).astimezone(timezone.utc)


def day_of(column):
    """SQL (Postgres): the student's calendar day of a timestamp column."""
    # Written into the SQL, not bound: SELECT and GROUP BY must be the same expression. An interval is east-positive.
    hours = int(get_settings().study_utc_offset_hours)
    return cast(func.timezone(literal_column(f"interval '{hours} hours'"), column), Date)
