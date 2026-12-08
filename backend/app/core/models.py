"""Infrastructure tables: the fetch cache and the cron run ledger."""

from datetime import datetime

from sqlalchemy import DateTime, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.time import utcnow


class ApiCache(Base):
    """Cached upstream responses (weather, news, prayer times) with a TTL."""

    __tablename__ = "api_cache"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class CronRun(Base):
    """One row per job per slot. The unique pair is what makes ticks idempotent."""

    __tablename__ = "cron_runs"
    __table_args__ = (UniqueConstraint("job", "slot", name="uq_cron_runs_job_slot"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    job: Mapped[str] = mapped_column(String(50), nullable=False)
    slot: Mapped[str] = mapped_column(String(32), nullable=False)
    # running | done | baseline
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="running")
    claimed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
