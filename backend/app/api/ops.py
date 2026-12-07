"""Operational endpoints outside the versioned API: health and the cron tick."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import settings
from app.core.cron import run_tick
from app.core.database import async_session_factory
from app.core.device_auth import bearer_matches
from app.core.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["ops"])


async def database_ok() -> bool:
    try:
        async with async_session_factory() as session:
            await session.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.exception("Database health check failed")
        return False


@router.get("/health")
async def health() -> JSONResponse:
    """Touches the database, which also keeps a free Supabase project from pausing."""
    ok = await database_ok()
    return JSONResponse(
        {"status": "ok" if ok else "degraded", "db": "ok" if ok else "error"},
        status_code=200 if ok else 503,
    )


@router.post("/cron/tick")
async def cron_tick(request: Request) -> JSONResponse:
    if not bearer_matches(request.headers.get("authorization"), settings.CRON_SECRET):
        return JSONResponse({"error": "Unauthorised"}, status_code=401)
    result = await run_tick()
    return JSONResponse(result)
