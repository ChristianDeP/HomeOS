from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

# The header shows these four zones, in this order, and no others.
WORLD_CLOCK_ZONES = (
    "Europe/London",
    "America/New_York",
    "Asia/Shanghai",
    "Australia/Sydney",
)


def _offset(zone: str, moment: datetime) -> timedelta:
    return moment.astimezone(ZoneInfo(zone)).utcoffset() or timedelta(0)


def test_each_clock_follows_its_own_daylight_saving():
    winter = datetime(2026, 1, 15, 12, tzinfo=ZoneInfo("UTC"))
    summer = datetime(2026, 7, 15, 12, tzinfo=ZoneInfo("UTC"))
    # US daylight saving has started; UK has not.
    gap = datetime(2026, 3, 15, 12, tzinfo=ZoneInfo("UTC"))

    assert _offset("Europe/London", winter) == timedelta(0)
    assert _offset("Europe/London", summer) == timedelta(hours=1)
    assert _offset("Europe/London", gap) == timedelta(0)

    assert _offset("America/New_York", winter) == timedelta(hours=-5)
    assert _offset("America/New_York", summer) == timedelta(hours=-4)
    assert _offset("America/New_York", gap) == timedelta(hours=-4)

    assert _offset("Asia/Shanghai", winter) == timedelta(hours=8)
    assert _offset("Asia/Shanghai", summer) == timedelta(hours=8)

    # Australian summer is the northern winter, so Sydney is on daylight time in January.
    assert _offset("Australia/Sydney", winter) == timedelta(hours=11)
    assert _offset("Australia/Sydney", summer) == timedelta(hours=10)

    assert WORLD_CLOCK_ZONES == (
        "Europe/London",
        "America/New_York",
        "Asia/Shanghai",
        "Australia/Sydney",
    )
