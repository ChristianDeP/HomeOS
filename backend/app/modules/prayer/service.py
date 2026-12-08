from datetime import date, timedelta

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import get_or_fetch
from app.core.config import settings
from app.core.logging import get_logger
from app.core.time import london_now, london_today
from app.modules.prayer.schemas import PrayerTime, PrayerTimesResponse

logger = get_logger(__name__)

ALADHAN_URL = "https://api.aladhan.com/v1/timings"
PRAYER_NAMES = ["Fajr", "Dhuhr", "Asr", "Maghrib", "Isha"]

# Timings are per calendar day, so the cache key carries the London date and a
# new day always refetches. The TTL only bounds how long a row is kept.
CACHE_TTL = timedelta(hours=36)


def _to_12h(time_24h: str) -> str:
    hour, minute = map(int, time_24h.split(":"))
    period = "AM" if hour < 12 else "PM"
    display_hour = hour % 12 or 12
    return f"{display_hour}:{minute:02d} {period}"


def _to_minutes(prayer: PrayerTime) -> int:
    time_str = prayer.time.replace(" AM", "").replace(" PM", "")
    hour, minute = map(int, time_str.split(":"))
    if "PM" in prayer.time and hour != 12:
        hour += 12
    if "AM" in prayer.time and hour == 12:
        hour = 0
    return hour * 60 + minute


def _find_current_prayer(prayers: list[PrayerTime]) -> str | None:
    now = london_now()
    current_minutes = now.hour * 60 + now.minute

    current = None
    for prayer in prayers:
        if _to_minutes(prayer) <= current_minutes:
            current = prayer.name

    return current


def _cache_key(day: date) -> str:
    return (
        f"prayer:{settings.WEATHER_LATITUDE:.4f},{settings.WEATHER_LONGITUDE:.4f}:{day.isoformat()}"
    )


async def _fetch_for(day: date) -> PrayerTimesResponse | None:
    try:
        params = {
            "latitude": settings.WEATHER_LATITUDE,
            "longitude": settings.WEATHER_LONGITUDE,
            "method": 15,
            "school": 1,
            "tune": "0,0,0,5,0,5,0,24,0",
        }

        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            response = await client.get(f"{ALADHAN_URL}/{day.strftime('%d-%m-%Y')}", params=params)
            response.raise_for_status()
            data = response.json()

        timings = data["data"]["timings"]
        prayers = []
        for name in PRAYER_NAMES:
            raw_time = timings.get(name, "")
            if raw_time:
                clean_time = raw_time.split(" ")[0]
                prayers.append(PrayerTime(name=name, time=_to_12h(clean_time)))

        hijri = data["data"]["date"]["hijri"]
        hijri_date = f"{hijri['day']} {hijri['month']['en']} {hijri['year']}"
        logger.info("Prayer times updated: %d prayers fetched", len(prayers))
        return PrayerTimesResponse(prayers=prayers, current_prayer=None, hijri_date=hijri_date)
    except Exception:
        logger.exception("Failed to fetch prayer times")
        return None


async def get_prayer_times(db: AsyncSession, *, force: bool = False) -> PrayerTimesResponse:
    """Today's prayer times, fetched on request and cached in the database per day."""
    day = london_today()

    async def fetch() -> PrayerTimesResponse | None:
        return await _fetch_for(day)

    cached = await get_or_fetch(
        db, _cache_key(day), PrayerTimesResponse, CACHE_TTL, fetch, force=force
    )
    if cached is None:
        return PrayerTimesResponse(prayers=[], current_prayer=None)
    return PrayerTimesResponse(
        prayers=cached.prayers,
        current_prayer=_find_current_prayer(cached.prayers),
        hijri_date=cached.hijri_date,
    )


async def refresh_prayer_times(db: AsyncSession) -> None:
    """Cron job: warm today's entry so the first morning request is instant."""
    await get_prayer_times(db, force=True)
