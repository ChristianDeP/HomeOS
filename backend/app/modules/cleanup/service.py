from datetime import timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import purge_expired
from app.core.logging import get_logger
from app.core.models import CronRun
from app.core.time import utcnow
from app.modules.email.models import OAuthState
from app.modules.notes.models import Note
from app.modules.tasks.models import Task

logger = get_logger(__name__)

RETENTION_DAYS = 365
CRON_RUN_RETENTION_DAYS = 60


async def cleanup_old_records(db: AsyncSession) -> None:
    cutoff = utcnow() - timedelta(days=RETENTION_DAYS)

    tasks_result = await db.execute(
        delete(Task).where(Task.is_completed == True, Task.completed_at < cutoff)
    )
    tasks_deleted = tasks_result.rowcount

    notes_result = await db.execute(
        delete(Note).where(Note.created_at < cutoff)
    )
    notes_deleted = notes_result.rowcount

    # Housekeeping for the infrastructure tables.
    now = utcnow()
    await purge_expired(db, now - timedelta(days=2))
    await db.execute(
        delete(CronRun).where(CronRun.claimed_at < now - timedelta(days=CRON_RUN_RETENTION_DAYS))
    )
    await db.execute(delete(OAuthState).where(OAuthState.created_at < now - timedelta(days=1)))

    await db.flush()

    logger.info(
        "Cleanup complete: %d tasks, %d notes deleted (older than %d days)",
        tasks_deleted,
        notes_deleted,
        RETENTION_DAYS,
    )
