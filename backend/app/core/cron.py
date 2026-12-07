"""Scheduled work, driven by POST /api/cron/tick instead of an in-process scheduler.

A serverless function cannot keep a scheduler alive, so an external caller
(Supabase pg_cron + pg_net, every 15 minutes) hits the tick endpoint. Each tick
works out, in Europe/London time, which jobs are due and whether they have
already run for their slot:

    weekly_task_rotation     Monday 00:00   slot = ISO date of that Monday
    daily_recurrence_reset   00:01          slot = ISO date
    daily_prayer_refresh     01:00          slot = ISO date
    daily_cleanup            02:00          slot = ISO date
    email_sync               every tick     slot = minute of the tick

``cron_runs`` holds one row per (job, slot) under a unique constraint. A tick
claims a slot by inserting that row; the loser of a race gets an integrity error
and skips. Because a slot stays due until it has a row, a missed tick is caught
up by the next one.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_factory
from app.core.logging import get_logger
from app.core.models import CronRun
from app.core.time import HOME_TZ, london_now, utcnow

logger = get_logger(__name__)

# A claim still marked "running" after this long belongs to an invocation that
# died (timeout, crash). The next tick may take it over.
STALE_CLAIM = timedelta(minutes=10)
# First tick ever for a job (fresh deployment or freshly migrated data): if the
# slot fell due longer ago than this, record it as a baseline instead of running,
# so going live mid-week does not rotate the chores a second time.
BOOTSTRAP_GRACE = timedelta(hours=6)


@dataclass(frozen=True)
class Due:
    slot: str
    due_at: datetime  # aware, Europe/London


@dataclass(frozen=True)
class Job:
    name: str
    due: Callable[[datetime], Due | None]
    run: Callable[[AsyncSession, datetime], Awaitable[None]]
    # Not safe to run "late for the first time": see BOOTSTRAP_GRACE.
    baseline_on_first_run: bool = False


def _weekly_monday(now: datetime) -> Due:
    monday = now.date() - timedelta(days=now.weekday())
    return Due(monday.isoformat(), datetime.combine(monday, time(0, 0), tzinfo=HOME_TZ))


def _daily_at(hour: int, minute: int) -> Callable[[datetime], Due | None]:
    def due(now: datetime) -> Due | None:
        due_at = datetime.combine(now.date(), time(hour, minute), tzinfo=HOME_TZ)
        if now < due_at:
            return None
        return Due(now.date().isoformat(), due_at)

    return due


def _every_tick(now: datetime) -> Due:
    return Due(now.strftime("%Y-%m-%dT%H:%M"), now)


async def _rotation(db: AsyncSession, now: datetime) -> None:
    from app.modules.tasks.rotation import rotate_tasks

    await rotate_tasks(db)


async def _recurrence_reset(db: AsyncSession, now: datetime) -> None:
    from app.modules.tasks.recurrence import reset_recurring_tasks

    await reset_recurring_tasks(db, slot_day=now.date())


async def _prayer_refresh(db: AsyncSession, now: datetime) -> None:
    from app.modules.prayer.service import refresh_prayer_times

    await refresh_prayer_times(db)


async def _cleanup(db: AsyncSession, now: datetime) -> None:
    from app.modules.cleanup.service import cleanup_old_records

    await cleanup_old_records(db)


async def _email_sync(db: AsyncSession, now: datetime) -> None:
    from app.modules.email.service import sync_all_connections

    await sync_all_connections(db)


JOBS: tuple[Job, ...] = (
    Job("weekly_task_rotation", _weekly_monday, _rotation, baseline_on_first_run=True),
    Job("daily_recurrence_reset", _daily_at(0, 1), _recurrence_reset),
    Job("daily_prayer_refresh", _daily_at(1, 0), _prayer_refresh),
    Job("daily_cleanup", _daily_at(2, 0), _cleanup),
    Job("email_sync", _every_tick, _email_sync),
)


async def _claim(job: str, slot: str, status: str = "running") -> bool:
    """Take the (job, slot) pair. True only for the single caller that wins it."""
    now = utcnow()
    async with async_session_factory() as session:
        try:
            session.add(CronRun(job=job, slot=slot, status=status, claimed_at=now))
            await session.commit()
            return True
        except IntegrityError:
            await session.rollback()
        # Already claimed. Take it over only if the holder evidently died. The
        # WHERE clause makes this atomic: one concurrent caller updates the row.
        result = await session.execute(
            update(CronRun)
            .where(
                CronRun.job == job,
                CronRun.slot == slot,
                CronRun.status == "running",
                CronRun.claimed_at < now - STALE_CLAIM,
            )
            .values(claimed_at=now)
        )
        await session.commit()
        return result.rowcount == 1


async def _release(job: str, slot: str) -> None:
    async with async_session_factory() as session:
        await session.execute(
            delete(CronRun).where(
                CronRun.job == job, CronRun.slot == slot, CronRun.status == "running"
            )
        )
        await session.commit()


async def _slot_status(job: str, slot: str) -> str | None:
    async with async_session_factory() as session:
        return await session.scalar(
            select(CronRun.status).where(CronRun.job == job, CronRun.slot == slot)
        )


async def _has_history(job: str) -> bool:
    async with async_session_factory() as session:
        count = await session.scalar(
            select(func.count()).select_from(CronRun).where(CronRun.job == job)
        )
        return bool(count)


async def _run_job(job: Job, now: datetime) -> dict[str, str | None]:
    due = job.due(now)
    if due is None:
        return {"slot": None, "outcome": "not_due"}

    existing = await _slot_status(job.name, due.slot)
    if existing in ("done", "baseline"):
        return {"slot": due.slot, "outcome": "already_done"}

    if (
        existing is None
        and job.baseline_on_first_run
        and now - due.due_at > BOOTSTRAP_GRACE
        and not await _has_history(job.name)
    ):
        won = await _claim(job.name, due.slot, status="baseline")
        return {"slot": due.slot, "outcome": "baseline" if won else "already_done"}

    if not await _claim(job.name, due.slot):
        return {"slot": due.slot, "outcome": "in_progress"}

    try:
        async with async_session_factory() as session:
            await job.run(session, now)
            await session.execute(
                update(CronRun)
                .where(CronRun.job == job.name, CronRun.slot == due.slot)
                .values(status="done", finished_at=utcnow())
            )
            await session.commit()
    except Exception:
        logger.exception("Cron job %s failed for slot %s", job.name, due.slot)
        # Give the slot back so the next tick retries it.
        await _release(job.name, due.slot)
        return {"slot": due.slot, "outcome": "failed"}

    logger.info("Cron job %s ran for slot %s", job.name, due.slot)
    return {"slot": due.slot, "outcome": "ran"}


async def run_tick(now: datetime | None = None) -> dict:
    """Run every job that is due and not yet done. Safe to call at any frequency."""
    now = (now or london_now()).astimezone(HOME_TZ)
    results: dict[str, dict[str, str | None]] = {}
    for job in JOBS:
        results[job.name] = await _run_job(job, now)

    def names(*outcomes: str) -> list[str]:
        return [name for name, result in results.items() if result["outcome"] in outcomes]

    failed = names("failed")
    return {
        "ok": not failed,
        "now": now.isoformat(timespec="seconds"),
        "ran": names("ran"),
        "skipped": names("not_due", "already_done", "in_progress", "baseline"),
        "failed": failed,
        "jobs": results,
    }
