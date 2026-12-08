"""Home clock for HomeOS.

The household clock is Europe/London. It is not a setting: prayer highlighting,
schedules, weather hours, tides, and email event times all use this zone.
"""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

HOME_TIMEZONE = "Europe/London"
HOME_TZ = ZoneInfo(HOME_TIMEZONE)


def utcnow() -> datetime:
    """Naive UTC timestamp, matching how SQLite stores datetimes here."""
    return datetime.now(UTC).replace(tzinfo=None)


def as_aware_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def to_london(dt: datetime) -> datetime:
    return as_aware_utc(dt).astimezone(HOME_TZ)


def london_now() -> datetime:
    return datetime.now(HOME_TZ)


def london_today() -> date:
    """Today's date at home. Serverless hosts run in UTC, so never use date.today()."""
    return london_now().date()


def london_midnight_utc(day: date) -> datetime:
    """Naive UTC instant of 00:00 Europe/London on *day*."""
    local = datetime(day.year, day.month, day.day, tzinfo=HOME_TZ)
    return local.astimezone(UTC).replace(tzinfo=None)
