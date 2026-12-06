"""Home clock for HomeOS.

The household clock is Europe/London. It is not a setting: prayer highlighting,
schedules, and email event times all use this zone. World clocks in the header
are a fixed list and convert themselves.
"""

from datetime import UTC, datetime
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
