"""Async SQLAlchemy engine.

Local development and tests use SQLite. In the cloud DATABASE_URL points at
Supabase Postgres through the Supavisor pooler in transaction mode (port 6543).
Transaction pooling hands each transaction to a different server connection, so
prepared statements must not be cached, and each serverless invocation opens its
own short-lived connection (NullPool) instead of holding a pool.
"""

from collections.abc import AsyncGenerator
from typing import Any
from uuid import uuid4

from sqlalchemy import make_url
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import settings

# libpq-only query parameters that asyncpg does not understand.
_LIBPQ_ONLY = {"sslmode", "pgbouncer", "channel_binding", "options", "supa", "connection_limit"}
# asyncpg's ``ssl`` argument accepts these libpq sslmode names directly.
_SSLMODES = {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}


def normalise_database_url(raw: str) -> tuple[URL, dict[str, Any]]:
    """Return an async SQLAlchemy URL and connect_args for *raw*.

    Accepts ``postgres://``, ``postgresql://`` and ``postgresql+asyncpg://`` and
    always yields the asyncpg driver. ``sslmode`` is a libpq parameter that
    asyncpg rejects as a keyword, so it is removed from the query string and
    passed as asyncpg's ``ssl`` argument instead.
    """
    text = raw.strip()
    if text.startswith("postgres://"):
        text = "postgresql://" + text[len("postgres://") :]
    url = make_url(text)
    backend = url.get_backend_name()

    if backend != "postgresql":
        return url, {}

    url = url.set(drivername="postgresql+asyncpg")
    query = dict(url.query)
    sslmode = query.get("sslmode") or query.get("ssl")
    for key in list(query):
        if key in _LIBPQ_ONLY or key == "ssl":
            query.pop(key)
    url = url.set(query=query)

    connect_args: dict[str, Any] = {
        # Required behind a transaction-mode pooler (Supavisor / PgBouncer).
        "statement_cache_size": 0,
        "prepared_statement_cache_size": 0,
        "prepared_statement_name_func": lambda: f"__asyncpg_{uuid4()}__",
    }
    if isinstance(sslmode, str) and sslmode in _SSLMODES:
        connect_args["ssl"] = False if sslmode == "disable" else sslmode
    return url, connect_args


def build_engine(raw_url: str, *, echo: bool = False) -> AsyncEngine:
    url, connect_args = normalise_database_url(raw_url)
    if url.get_backend_name() == "postgresql":
        return create_async_engine(url, echo=echo, poolclass=NullPool, connect_args=connect_args)
    return create_async_engine(url, echo=echo)


engine = build_engine(settings.DATABASE_URL, echo=settings.DEBUG)

async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
