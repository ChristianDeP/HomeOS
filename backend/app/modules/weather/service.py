"""Weather and tides for the configured location (WEATHER_LATITUDE / WEATHER_LONGITUDE).

Forecast: Open-Meteo Forecast API (no key).
Tides: Open-Meteo Marine API sea_level_height_msl extrema (no key).
"""

from __future__ import annotations

from datetime import datetime, timedelta

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import get_or_fetch
from app.core.config import settings
from app.core.logging import get_logger
from app.core.time import HOME_TZ
from app.modules.weather.schemas import HourlyWeather, TideEvent, WeatherResponse

logger = get_logger(__name__)

WEATHER_CODES = {
    0: ("Clear", "sunny"),
    1: ("Mostly Clear", "sunny"),
    2: ("Partly Cloudy", "partly-cloudy"),
    3: ("Overcast", "cloudy"),
    45: ("Foggy", "cloudy"),
    48: ("Freezing Fog", "cloudy"),
    51: ("Light Drizzle", "rainy"),
    53: ("Drizzle", "rainy"),
    55: ("Heavy Drizzle", "rainy"),
    56: ("Freezing Drizzle", "rainy"),
    57: ("Heavy Freezing Drizzle", "rainy"),
    61: ("Light Rain", "rainy"),
    63: ("Rain", "rainy"),
    65: ("Heavy Rain", "rainy"),
    66: ("Freezing Rain", "rainy"),
    67: ("Heavy Freezing Rain", "rainy"),
    71: ("Light Snow", "snowy"),
    73: ("Snow", "snowy"),
    75: ("Heavy Snow", "snowy"),
    77: ("Snow Grains", "snowy"),
    80: ("Light Showers", "rainy"),
    81: ("Showers", "rainy"),
    82: ("Heavy Showers", "rainy"),
    85: ("Light Snow Showers", "snowy"),
    86: ("Heavy Snow Showers", "snowy"),
    95: ("Thunderstorm", "stormy"),
    96: ("Thunderstorm with Hail", "stormy"),
    99: ("Thunderstorm with Heavy Hail", "stormy"),
}

COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def wind_compass(degrees: float) -> str:
    idx = int((degrees % 360) / 22.5 + 0.5) % 16
    return COMPASS[idx]


def _empty_weather() -> WeatherResponse:
    return WeatherResponse(
        temperature=0,
        condition="Unavailable",
        icon="cloudy",
        location=settings.WEATHER_LOCATION_NAME,
        latitude=settings.WEATHER_LATITUDE,
        longitude=settings.WEATHER_LONGITUDE,
    )


def _parse_local(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp).replace(tzinfo=HOME_TZ)


def _interpolate_extremum(
    prev_t: datetime, prev_h: float, mid_t: datetime, mid_h: float, next_t: datetime, next_h: float
) -> tuple[datetime, float]:
    """Parabolic peak between hourly samples for a slightly sharper tide time."""
    # Map samples to minutes from prev for a simple quadratic fit.
    t0, t1, t2 = 0.0, (mid_t - prev_t).total_seconds() / 60.0, (next_t - prev_t).total_seconds() / 60.0
    if t2 == 0:
        return mid_t, mid_h
    # y = at^2 + bt + c through three points; vertex at t = -b/(2a)
    denom = (t0 - t1) * (t0 - t2) * (t1 - t2)
    if denom == 0:
        return mid_t, mid_h
    a = (t2 * (mid_h - prev_h) + t1 * (prev_h - next_h) + t0 * (next_h - mid_h)) / denom
    b = (
        t2 * t2 * (prev_h - mid_h)
        + t1 * t1 * (next_h - prev_h)
        + t0 * t0 * (mid_h - next_h)
    ) / denom
    if abs(a) < 1e-9:
        return mid_t, mid_h
    vertex = -b / (2 * a)
    if vertex < t0 or vertex > t2:
        return mid_t, mid_h
    height = a * vertex * vertex + b * vertex + prev_h
    when = prev_t + timedelta(minutes=vertex)
    return when, height


def _tide_events(times: list[str], heights: list[float | None]) -> list[TideEvent]:
    series = [
        (_parse_local(stamp), float(height))
        for stamp, height in zip(times, heights, strict=False)
        if height is not None
    ]
    if len(series) < 3:
        return []
    events: list[TideEvent] = []
    last: tuple[str, int] | None = None
    for index in range(1, len(series) - 1):
        prev_t, prev_h = series[index - 1]
        mid_t, mid_h = series[index]
        next_t, next_h = series[index + 1]
        if mid_h > prev_h and mid_h >= next_h:
            kind = "high"
        elif mid_h < prev_h and mid_h <= next_h:
            kind = "low"
        else:
            continue
        when, height = _interpolate_extremum(prev_t, prev_h, mid_t, mid_h, next_t, next_h)
        if when.date() != mid_t.date():
            continue
        bucket = when.hour * 60 + when.minute
        if last and last[0] == kind and abs(bucket - last[1]) < 90:
            continue
        events.append(
            TideEvent(time=when.strftime("%H:%M"), height_m=round(height, 2), type=kind)
        )
        last = (kind, bucket)
    return events


def _cache_key() -> str:
    return f"weather:{settings.WEATHER_LATITUDE:.4f},{settings.WEATHER_LONGITUDE:.4f}"


async def get_weather(db: AsyncSession) -> WeatherResponse:
    """Weather for the configured location, fetched on request and cached in the database."""
    result = await get_or_fetch(
        db,
        _cache_key(),
        WeatherResponse,
        timedelta(minutes=settings.WEATHER_CACHE_MINUTES),
        _fetch_weather,
    )
    return result or _empty_weather()


async def _fetch_weather() -> WeatherResponse | None:
    forecast_params = {
        "latitude": settings.WEATHER_LATITUDE,
        "longitude": settings.WEATHER_LONGITUDE,
        "current": (
            "temperature_2m,apparent_temperature,weather_code,"
            "wind_speed_10m,wind_direction_10m,is_day"
        ),
        "hourly": (
            "temperature_2m,precipitation_probability,weather_code,"
            "wind_speed_10m,wind_direction_10m"
        ),
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": "Europe/London",
        "forecast_days": 1,
    }
    marine_params = {
        "latitude": settings.WEATHER_LATITUDE,
        "longitude": settings.WEATHER_LONGITUDE,
        "hourly": "sea_level_height_msl",
        "timezone": "Europe/London",
        "forecast_days": 1,
    }

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            forecast_resp = await client.get(
                "https://api.open-meteo.com/v1/forecast", params=forecast_params
            )
            forecast_resp.raise_for_status()
            data = forecast_resp.json()
            try:
                marine_resp = await client.get(
                    "https://marine-api.open-meteo.com/v1/marine", params=marine_params
                )
                marine_resp.raise_for_status()
                marine = marine_resp.json()
            except Exception:
                logger.exception("Marine tide fetch failed; continuing without tides")
                marine = {}

        current = data["current"]
        code = current.get("weather_code", 0)
        condition, icon = WEATHER_CODES.get(code, ("Unknown", "cloudy"))
        daily = data.get("daily", {})
        hourly = data.get("hourly", {})
        wind_dir = int(round(current.get("wind_direction_10m", 0) or 0))

        hours: list[HourlyWeather] = []
        for index, stamp in enumerate(hourly.get("time", [])):
            hours.append(
                HourlyWeather(
                    time=_parse_local(stamp).strftime("%H:%M"),
                    temperature=round((hourly.get("temperature_2m") or [0])[index] or 0, 1),
                    rain_chance=int((hourly.get("precipitation_probability") or [0])[index] or 0),
                    weather_code=int((hourly.get("weather_code") or [0])[index] or 0),
                    wind_speed=round((hourly.get("wind_speed_10m") or [0])[index] or 0, 1),
                    wind_direction=int(round((hourly.get("wind_direction_10m") or [0])[index] or 0)),
                )
            )

        tides = _tide_events(
            marine.get("hourly", {}).get("time", []),
            marine.get("hourly", {}).get("sea_level_height_msl", []),
        )

        result = WeatherResponse(
            temperature=round(current["temperature_2m"], 1),
            condition=condition,
            icon=icon,
            wind_speed=round(current.get("wind_speed_10m", 0), 1),
            wind_direction=wind_dir,
            wind_compass=wind_compass(wind_dir),
            feels_like=round(current.get("apparent_temperature", 0), 1),
            rain_chance=daily.get("precipitation_probability_max", [0])[0],
            temp_high=round(daily.get("temperature_2m_max", [0])[0], 1),
            temp_low=round(daily.get("temperature_2m_min", [0])[0], 1),
            is_day=bool(current.get("is_day", 1)),
            location=settings.WEATHER_LOCATION_NAME,
            latitude=settings.WEATHER_LATITUDE,
            longitude=settings.WEATHER_LONGITUDE,
            hourly=hours,
            tides=tides,
        )
        logger.info(
            "Weather fetched: %.1f°C, %s, %d tides",
            result.temperature,
            result.condition,
            len(tides),
        )
        return result
    except Exception:
        logger.exception("Failed to fetch weather")
        return None
