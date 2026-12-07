"""Fetch-on-request caching in the api_cache table (no background jobs)."""

from datetime import timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.database import Base, async_session_factory, engine
from app.main import app
from app.core.cache import get_or_fetch
from app.core.models import ApiCache
from app.core.time import utcnow
from app.modules.news import service as news_service
from app.modules.news.schemas import NewsFeedResponse
from app.modules.prayer import service as prayer_service
from app.modules.prayer.schemas import PrayerTime, PrayerTimesResponse
from app.modules.weather import service as weather_service
from app.modules.weather.schemas import WeatherResponse


@pytest.fixture(autouse=True)
async def setup_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


def _weather(temperature: float) -> WeatherResponse:
    return WeatherResponse(temperature=temperature, condition="Clear", icon="sunny", location="Test")


async def test_second_request_is_served_from_the_database(client, monkeypatch):
    calls = 0

    async def fake_fetch():
        nonlocal calls
        calls += 1
        return _weather(11.5)

    monkeypatch.setattr(weather_service, "_fetch_weather", fake_fetch)

    first = await client.get("/api/v1/weather")
    second = await client.get("/api/v1/weather")

    assert first.json()["temperature"] == 11.5
    assert second.json()["temperature"] == 11.5
    assert calls == 1


async def test_expired_entry_is_refetched(client, monkeypatch):
    temperatures = iter([5.0, 9.0])

    async def fake_fetch():
        return _weather(next(temperatures))

    monkeypatch.setattr(weather_service, "_fetch_weather", fake_fetch)
    assert (await client.get("/api/v1/weather")).json()["temperature"] == 5.0

    async with async_session_factory() as session:
        row = await session.get(ApiCache, weather_service._cache_key())
        row.expires_at = utcnow() - timedelta(seconds=1)
        await session.commit()

    assert (await client.get("/api/v1/weather")).json()["temperature"] == 9.0


async def test_stale_value_is_served_when_upstream_fails(client, monkeypatch):
    async def ok():
        return _weather(7.0)

    async def broken():
        return None

    monkeypatch.setattr(weather_service, "_fetch_weather", ok)
    await client.get("/api/v1/weather")

    async with async_session_factory() as session:
        row = await session.get(ApiCache, weather_service._cache_key())
        row.expires_at = utcnow() - timedelta(hours=1)
        await session.commit()

    monkeypatch.setattr(weather_service, "_fetch_weather", broken)
    response = await client.get("/api/v1/weather")
    assert response.status_code == 200
    assert response.json()["temperature"] == 7.0


async def test_weather_unavailable_without_cache(client, monkeypatch):
    async def broken():
        return None

    monkeypatch.setattr(weather_service, "_fetch_weather", broken)
    response = await client.get("/api/v1/weather")
    assert response.status_code == 200
    assert response.json()["condition"] == "Unavailable"


async def test_weather_location_comes_from_settings(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "WEATHER_LATITUDE", 51.5)
    monkeypatch.setattr(settings, "WEATHER_LONGITUDE", -0.12)
    monkeypatch.setattr(settings, "WEATHER_LOCATION_NAME", "London")

    async def broken():
        return None

    monkeypatch.setattr(weather_service, "_fetch_weather", broken)
    data = (await client.get("/api/v1/weather")).json()
    assert data["location"] == "London"
    assert data["latitude"] == 51.5
    assert "51.5000,-0.1200" in weather_service._cache_key()


async def test_news_is_cached(client, monkeypatch):
    calls = 0

    async def fake_fetch():
        nonlocal calls
        calls += 1
        return NewsFeedResponse(stories=[])

    monkeypatch.setattr(news_service, "_fetch_news", fake_fetch)
    await client.get("/api/v1/news")
    await client.get("/api/v1/news")
    assert calls == 1


async def test_prayer_times_cached_per_day_and_current_prayer_recomputed(client, monkeypatch):
    calls = 0

    async def fake_fetch(day):
        nonlocal calls
        calls += 1
        return PrayerTimesResponse(
            prayers=[PrayerTime(name="Fajr", time="12:00 AM"), PrayerTime(name="Isha", time="11:59 PM")],
            hijri_date="1 Rajab 1448",
        )

    monkeypatch.setattr(prayer_service, "_fetch_for", fake_fetch)
    first = (await client.get("/api/v1/prayer-times")).json()
    second = (await client.get("/api/v1/prayer-times")).json()
    assert calls == 1
    assert first["hijri_date"] == second["hijri_date"] == "1 Rajab 1448"
    assert second["current_prayer"] in ("Fajr", "Isha")

    async with async_session_factory() as session:
        await prayer_service.refresh_prayer_times(session)
        await session.commit()
    assert calls == 2


async def test_forced_refresh_overwrites_the_existing_row():
    values = iter([1.0, 2.0])

    async def fetch():
        return _weather(next(values))

    async with async_session_factory() as session:
        await get_or_fetch(session, "k", WeatherResponse, timedelta(minutes=5), fetch)
        await session.commit()
    async with async_session_factory() as session:
        fresh = await get_or_fetch(session, "k", WeatherResponse, timedelta(minutes=5), fetch, force=True)
        await session.commit()
    assert fresh.temperature == 2.0
    async with async_session_factory() as session:
        row = await session.get(ApiCache, "k")
        assert WeatherResponse.model_validate_json(row.payload).temperature == 2.0
