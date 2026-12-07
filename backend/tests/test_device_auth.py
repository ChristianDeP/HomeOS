"""FastAPI repeats the middleware's device-cookie check as defence in depth."""

import time

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.database import Base, async_session_factory, engine
from app.main import app
from app.core.config import settings
from app.core.device_auth import (
    COOKIE_MAX_AGE,
    COOKIE_NAME,
    bearer_matches,
    sign_device_cookie,
    verify_device_cookie,
)

SECRET = "test-secret-please-change"
# Shared with middleware.test.ts: both implementations must produce this value.
KNOWN_COOKIE = "v1.1765000000.rHaY0bbpToCPcPxZIbopY63MDk8m1Nhi2lBPkeTnbtU"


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


@pytest.fixture
def gated(monkeypatch):
    monkeypatch.setattr(settings, "DEVICE_COOKIE_SECRET", SECRET)
    monkeypatch.setattr(settings, "CRON_SECRET", "cron-secret")


def test_signature_matches_the_middleware_test_vector():
    assert sign_device_cookie(SECRET, 1765000000) == KNOWN_COOKIE
    assert verify_device_cookie(SECRET, KNOWN_COOKIE, now=1765000000 + 60)


def test_rejects_tampered_wrong_secret_and_malformed_values():
    now = 1765000100
    assert not verify_device_cookie("another-secret", KNOWN_COOKIE, now=now)
    assert not verify_device_cookie(SECRET, KNOWN_COOKIE.replace("1765000000", "1765000001"), now=now)
    assert not verify_device_cookie(SECRET, KNOWN_COOKIE[:-1] + "A", now=now)
    assert not verify_device_cookie(SECRET, KNOWN_COOKIE.replace("v1.", "v2."), now=now)
    for junk in (None, "", "v1", "v1.abc.def", "a.b.c.d"):
        assert not verify_device_cookie(SECRET, junk, now=now)
    assert not verify_device_cookie("", KNOWN_COOKIE, now=now)


def test_rejects_expired_and_future_dated_cookies():
    issued = 1765000000
    cookie = sign_device_cookie(SECRET, issued)
    assert verify_device_cookie(SECRET, cookie, now=issued + COOKIE_MAX_AGE)
    assert not verify_device_cookie(SECRET, cookie, now=issued + COOKIE_MAX_AGE + 1)
    assert not verify_device_cookie(SECRET, cookie, now=issued - 3600)


def test_bearer_matches():
    assert bearer_matches("Bearer abc", "abc")
    assert bearer_matches("bearer abc", "abc")
    assert not bearer_matches("Bearer abcd", "abc")
    assert not bearer_matches("Basic abc", "abc")
    assert not bearer_matches(None, "abc")
    assert not bearer_matches("Bearer ", "")


async def test_gate_is_off_without_a_secret_for_local_development(client):
    response = await client.get("/api/v1/members")
    assert response.status_code == 200
    assert response.headers["x-robots-tag"] == "noindex, nofollow"


async def test_api_refuses_requests_without_a_cookie(client, gated):
    response = await client.get("/api/v1/members")
    assert response.status_code == 401
    assert response.json() == {"error": "Unauthorised"}
    assert response.headers["x-robots-tag"] == "noindex, nofollow"


async def test_api_refuses_a_forged_cookie(client, gated):
    forged = sign_device_cookie("not-the-secret")
    response = await client.get("/api/v1/members", cookies={COOKIE_NAME: forged})
    assert response.status_code == 401


async def test_api_accepts_a_valid_cookie(client, gated):
    cookie = sign_device_cookie(SECRET, int(time.time()))
    response = await client.get("/api/v1/members", cookies={COOKIE_NAME: cookie})
    assert response.status_code == 200


async def test_rotating_the_secret_revokes_existing_cookies(client, gated, monkeypatch):
    cookie = sign_device_cookie(SECRET)
    monkeypatch.setattr(settings, "DEVICE_COOKIE_SECRET", "rotated-secret")
    response = await client.get("/api/v1/members", cookies={COOKIE_NAME: cookie})
    assert response.status_code == 401


async def test_cron_bearer_is_accepted_only_on_cron_paths(client, gated):
    bearer = {"Authorization": "Bearer cron-secret"}
    assert (await client.get("/api/health", headers=bearer)).status_code == 200
    assert (await client.post("/api/cron/tick", headers=bearer)).status_code == 200
    assert (await client.get("/api/v1/members", headers=bearer)).status_code == 401
    assert (await client.get("/api/health")).status_code == 401
    assert (await client.get("/api/health", headers={"Authorization": "Bearer nope"})).status_code == 401


async def test_fails_closed_on_vercel_without_a_secret(client, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    response = await client.get("/api/v1/members")
    assert response.status_code == 503


async def test_health_reports_database_status(client):
    response = await client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok"}
