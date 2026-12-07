from datetime import date, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.time import london_midnight_utc, london_today
from app.modules.tasks.models import Task

logger = get_logger(__name__)


async def reset_recurring_tasks(db: AsyncSession, slot_day: date | None = None) -> None:
    """Un-tick completed recurring tasks for a new day, week or month.

    Called directly (``slot_day`` omitted) it resets every completed daily task,
    weekly tasks on a Monday and monthly tasks on the 1st, by the London date.

    The cron tick passes ``slot_day``. Then only tasks completed *before* the
    start of the current day / week / month (London time) are reset. That makes
    the job safe to run late or twice: a catch-up run at 09:00 does not undo a
    task somebody ticked at 08:00, and a week or month boundary missed entirely
    is still honoured on the next run.
    """
    today = slot_day or london_today()

    def completed(recurrence: str, period_start: date | None):
        clauses = [Task.recurrence == recurrence, Task.is_completed.is_(True)]
        if period_start is not None:
            cutoff = london_midnight_utc(period_start)
            clauses.append(or_(Task.completed_at.is_(None), Task.completed_at < cutoff))
        return select(Task).where(and_(*clauses))

    strict = slot_day is not None
    daily_tasks = list((await db.scalars(completed("daily", today if strict else None))).all())

    weekly_tasks: list[Task] = []
    if strict or today.weekday() == 0:
        week_start = today - timedelta(days=today.weekday())
        weekly_tasks = list(
            (await db.scalars(completed("weekly", week_start if strict else None))).all()
        )

    monthly_tasks: list[Task] = []
    if strict or today.day == 1:
        month_start = today.replace(day=1)
        monthly_tasks = list(
            (await db.scalars(completed("monthly", month_start if strict else None))).all()
        )

    all_tasks = daily_tasks + weekly_tasks + monthly_tasks

    for task in all_tasks:
        task.is_completed = False
        task.completed_at = None

    await db.flush()

    if all_tasks:
        logger.info(
            "Recurring task reset: %d daily, %d weekly, %d monthly",
            len(daily_tasks), len(weekly_tasks), len(monthly_tasks),
        )
    else:
        logger.info("Recurring task reset: no tasks to reset")
