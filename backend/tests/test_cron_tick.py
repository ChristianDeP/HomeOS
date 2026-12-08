"""POST /api/cron/tick: bearer auth, slot idempotency, catch-up and concurrency."""

import asyncio
from datetime import datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core import cron
from app.core.config import settings
from app.core.database import Base, async_session_factory, engine
from app.core.models import CronRun
from app.core.time import HOME_TZ, utcnow
from app.main import app
from app.modules.prayer import service as prayer_service
from app.modules.prayer.schemas import PrayerTimesResponse
from app.modules.tasks.models import Task

BEARER = {"Authorization": "Bearer tick-secret"}
MONDAY = datetime(2026, 12, 7, tzinfo=HOME_TZ)  # a Monday


@pytest.fixture(autouse=True)
async def setup_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setattr(settings, "CRON_SECRET", "tick-secret")

    async def no_network(day):
        return PrayerTimesResponse(prayers=[], hijri_date=None)

    monkeypatch.setattr(prayer_service, "_fetch_for", no_network)


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def clock(monkeypatch):
    """Set the London time the tick believes it is."""

    def set_now(moment: datetime) -> None:
        monkeypatch.setattr(cron, "london_now", lambda: moment)

    return set_now


async def _two_members_one_task(client) -> tuple[int, int, int]:
    first = (await client.post("/api/v1/members", json={"name": "Ada", "colour": "#111111"})).json()
    second = (await client.post("/api/v1/members", json={"name": "Bea", "colour": "#222222"})).json()
    task = (
        await client.post("/api/v1/tasks", json={"title": "Bins", "assigned_to": first["id"]})
    ).json()
    return first["id"], second["id"], task["id"]


async def _assignee(client, task_id: int) -> int:
    tasks = (await client.get("/api/v1/tasks")).json()
    return next(t for t in tasks if t["id"] == task_id)["assigned_to"]


async def _seed_run(job: str, slot: str, status: str = "done", claimed_at=None) -> None:
    async with async_session_factory() as session:
        session.add(CronRun(job=job, slot=slot, status=status, claimed_at=claimed_at or utcnow()))
        await session.commit()


async def _tick(client) -> dict:
    response = await client.post("/api/cron/tick", headers=BEARER)
    assert response.status_code == 200
    return response.json()


# --- authorisation ---------------------------------------------------------


async def test_missing_bearer_is_401(client):
    response = await client.post("/api/cron/tick")
    assert response.status_code == 401
    assert response.json() == {"error": "Unauthorised"}


@pytest.mark.parametrize(
    "header",
    ["Bearer wrong", "Bearer tick-secre", "Bearer tick-secret2", "Basic tick-secret", "tick-secret", "Bearer"],
)
async def test_bad_bearer_is_401(client, header):
    response = await client.post("/api/cron/tick", headers={"Authorization": header})
    assert response.status_code == 401


async def test_unset_cron_secret_refuses_everything(client, monkeypatch):
    monkeypatch.setattr(settings, "CRON_SECRET", "")
    assert (await client.post("/api/cron/tick", headers={"Authorization": "Bearer "})).status_code == 401
    assert (await client.post("/api/cron/tick", headers=BEARER)).status_code == 401


async def test_tick_does_nothing_without_authorisation(client, clock):
    first, _, task = await _two_members_one_task(client)
    clock(MONDAY + timedelta(minutes=5))
    await client.post("/api/cron/tick", headers={"Authorization": "Bearer wrong"})
    assert await _assignee(client, task) == first
    async with async_session_factory() as session:
        assert (await session.scalars(select(CronRun))).all() == []


# --- slots -------------------------------------------------------------------


async def test_same_slot_twice_runs_once(client, clock):
    first, second, task = await _two_members_one_task(client)

    clock(MONDAY + timedelta(minutes=5))
    one = await _tick(client)
    assert "weekly_task_rotation" in one["ran"]
    assert "daily_recurrence_reset" in one["ran"]
    assert one["jobs"]["weekly_task_rotation"] == {"slot": "2026-12-07", "outcome": "ran"}
    assert await _assignee(client, task) == second

    clock(MONDAY + timedelta(minutes=20))
    two = await _tick(client)
    assert "weekly_task_rotation" in two["skipped"]
    assert two["jobs"]["weekly_task_rotation"]["outcome"] == "already_done"
    assert two["jobs"]["daily_recurrence_reset"]["outcome"] == "already_done"
    # Rotated exactly once: a second rotation would hand it back to the first member.
    assert await _assignee(client, task) == second

    async with async_session_factory() as session:
        rows = (
            await session.scalars(select(CronRun).where(CronRun.job == "weekly_task_rotation"))
        ).all()
    assert [(row.slot, row.status) for row in rows] == [("2026-12-07", "done")]


async def test_monday_rotation_slot(client, clock):
    first, second, task = await _two_members_one_task(client)
    await _seed_run("weekly_task_rotation", "2026-11-30")  # last week already rotated

    clock(datetime(2026, 12, 6, 23, 50, tzinfo=HOME_TZ))  # Sunday night
    sunday = await _tick(client)
    assert sunday["jobs"]["weekly_task_rotation"] == {"slot": "2026-11-30", "outcome": "already_done"}
    assert await _assignee(client, task) == first

    clock(MONDAY)  # Monday 00:00 exactly
    monday = await _tick(client)
    assert monday["jobs"]["weekly_task_rotation"] == {"slot": "2026-12-07", "outcome": "ran"}
    assert await _assignee(client, task) == second

    clock(datetime(2026, 12, 13, 23, 59, tzinfo=HOME_TZ))  # the following Sunday: same week
    later = await _tick(client)
    assert later["jobs"]["weekly_task_rotation"] == {"slot": "2026-12-07", "outcome": "already_done"}
    assert await _assignee(client, task) == second


async def test_jobs_wait_for_their_time_of_day(client, clock):
    await _seed_run("weekly_task_rotation", "2026-12-07")

    clock(MONDAY + timedelta(seconds=30))
    early = await _tick(client)
    assert early["jobs"]["daily_recurrence_reset"]["outcome"] == "not_due"
    assert early["jobs"]["daily_prayer_refresh"]["outcome"] == "not_due"
    assert early["jobs"]["daily_cleanup"]["outcome"] == "not_due"
    assert early["ran"] == ["email_sync"]

    clock(MONDAY + timedelta(hours=1, minutes=10))
    one_am = await _tick(client)
    assert set(one_am["ran"]) == {"daily_recurrence_reset", "daily_prayer_refresh", "email_sync"}
    assert one_am["jobs"]["daily_cleanup"]["outcome"] == "not_due"

    clock(MONDAY + timedelta(hours=2))
    two_am = await _tick(client)
    assert set(two_am["ran"]) == {"daily_cleanup", "email_sync"}


async def test_missed_ticks_are_caught_up(client, clock):
    first, second, task = await _two_members_one_task(client)
    await _seed_run("weekly_task_rotation", "2026-11-30")

    # Nothing ticked from Sunday until Wednesday mid-morning.
    clock(datetime(2026, 12, 9, 10, 0, tzinfo=HOME_TZ))
    result = await _tick(client)

    assert result["ok"] is True
    assert result["jobs"]["weekly_task_rotation"] == {"slot": "2026-12-07", "outcome": "ran"}
    assert set(result["ran"]) == {
        "weekly_task_rotation",
        "daily_recurrence_reset",
        "daily_prayer_refresh",
        "daily_cleanup",
        "email_sync",
    }
    assert await _assignee(client, task) == second


async def test_first_ever_tick_midweek_records_a_baseline_instead_of_rotating(client, clock):
    first, _, task = await _two_members_one_task(client)

    clock(datetime(2026, 12, 9, 10, 0, tzinfo=HOME_TZ))  # go-live on a Wednesday
    result = await _tick(client)
    assert result["jobs"]["weekly_task_rotation"] == {"slot": "2026-12-07", "outcome": "baseline"}
    assert await _assignee(client, task) == first

    clock(datetime(2026, 12, 14, 0, 15, tzinfo=HOME_TZ))  # next Monday rotates normally
    result = await _tick(client)
    assert result["jobs"]["weekly_task_rotation"] == {"slot": "2026-12-14", "outcome": "ran"}
    assert await _assignee(client, task) != first


async def test_late_recurrence_reset_keeps_tasks_completed_today(client, clock, monkeypatch):
    stale = (await client.post("/api/v1/tasks", json={"title": "Old", "recurrence": "daily"})).json()
    fresh = (await client.post("/api/v1/tasks", json={"title": "New", "recurrence": "daily"})).json()
    weekly = (await client.post("/api/v1/tasks", json={"title": "Wk", "recurrence": "weekly"})).json()
    async with async_session_factory() as session:
        for task_id, done_at in (
            (stale["id"], datetime(2026, 12, 8, 21, 0)),  # Tuesday evening
            (fresh["id"], datetime(2026, 12, 9, 8, 0)),  # Wednesday 08:00, before the late tick
            (weekly["id"], datetime(2026, 12, 6, 12, 0)),  # last week; Monday reset was missed
        ):
            task = await session.get(Task, task_id)
            task.is_completed = True
            task.completed_at = done_at
        await session.commit()

    clock(datetime(2026, 12, 9, 9, 0, tzinfo=HOME_TZ))
    await _tick(client)

    done = {t["title"]: t["is_completed"] for t in (await client.get("/api/v1/tasks")).json()}
    assert done == {"Old": False, "New": True, "Wk": False}


# --- failure and concurrency ---------------------------------------------------


def _only(monkeypatch, run, name="probe"):
    job = cron.Job(name, cron._daily_at(0, 1), run)
    monkeypatch.setattr(cron, "JOBS", (job,))


async def test_failed_job_is_reported_and_retried_next_tick(client, clock, monkeypatch):
    attempts = 0

    async def flaky(db, now):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("upstream down")

    _only(monkeypatch, flaky)
    clock(MONDAY + timedelta(hours=3))

    first = await _tick(client)
    assert first["ok"] is False
    assert first["failed"] == ["probe"]

    second = await _tick(client)
    assert second["ran"] == ["probe"]
    third = await _tick(client)
    assert third["skipped"] == ["probe"]
    assert attempts == 2


async def test_concurrent_ticks_run_a_slot_once(monkeypatch):
    runs = 0

    async def slow(db, now):
        nonlocal runs
        runs += 1
        await asyncio.sleep(0.2)

    _only(monkeypatch, slow)
    moment = MONDAY + timedelta(hours=3)

    results = await asyncio.gather(*(cron.run_tick(moment) for _ in range(4)))

    outcomes = sorted(result["jobs"]["probe"]["outcome"] for result in results)
    assert runs == 1
    assert outcomes.count("ran") == 1
    assert set(outcomes) <= {"ran", "in_progress", "already_done"}

    after = await cron.run_tick(moment)
    assert after["jobs"]["probe"]["outcome"] == "already_done"
    assert runs == 1


async def test_claim_abandoned_by_a_dead_invocation_is_taken_over(monkeypatch):
    runs = 0

    async def work(db, now):
        nonlocal runs
        runs += 1

    _only(monkeypatch, work)
    moment = MONDAY + timedelta(hours=3)

    await _seed_run("probe", "2026-12-07", status="running", claimed_at=utcnow())
    held = await cron.run_tick(moment)
    assert held["jobs"]["probe"]["outcome"] == "in_progress"
    assert runs == 0

    async with async_session_factory() as session:
        row = await session.scalar(select(CronRun).where(CronRun.job == "probe"))
        row.claimed_at = utcnow() - cron.STALE_CLAIM - timedelta(minutes=1)
        await session.commit()

    taken = await cron.run_tick(moment)
    assert taken["jobs"]["probe"]["outcome"] == "ran"
    assert runs == 1
