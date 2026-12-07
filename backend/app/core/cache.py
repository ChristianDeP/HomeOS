"""Database-backed TTL cache for upstream fetches.

Serverless functions keep no memory between invocations, so the weather, news
and prayer responses are cached in the ``api_cache`` table instead. There are no
background refresh jobs: the first request after expiry refetches.
"""

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.models import ApiCache
from app.core.time import utcnow

logger = get_logger(__name__)


async def _store(db: AsyncSession, key: str, payload: str, ttl: timedelta) -> None:
    now = utcnow()
    values = {"payload": payload, "fetched_at": now, "expires_at": now + ttl}
    result = await db.execute(update(ApiCache).where(ApiCache.key == key).values(**values))
    if result.rowcount:
        return
    try:
        async with db.begin_nested():
            db.add(ApiCache(key=key, **values))
    except IntegrityError:
        # Another request inserted the same key first; its value is just as fresh.
        pass


async def get_or_fetch[T: BaseModel](
    db: AsyncSession,
    key: str,
    model: type[T],
    ttl: timedelta,
    fetch: Callable[[], Awaitable[T | None]],
    *,
    force: bool = False,
) -> T | None:
    """Return the cached value for *key*, refetching when it has expired.

    *fetch* returns ``None`` when the upstream call failed. In that case the
    stale cached value is returned if there is one.
    """
    row = await db.get(ApiCache, key)
    cached: T | None = None
    if row is not None:
        try:
            cached = model.model_validate_json(row.payload)
        except ValueError:
            logger.warning("Discarding unreadable cache entry %s", key)
        if cached is not None and not force and row.expires_at > utcnow():
            return cached

    fresh = await fetch()
    if fresh is None:
        return cached
    await _store(db, key, fresh.model_dump_json(), ttl)
    return fresh


async def purge_expired(db: AsyncSession, older_than: datetime) -> int:
    result = await db.execute(delete(ApiCache).where(ApiCache.expires_at < older_than))
    return result.rowcount or 0
