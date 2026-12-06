from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import ValidationError
from app.modules.email import service
from app.modules.email.schemas import EmailEventResponse, EmailStatusResponse
from app.modules.email.urls import configured_public_url, settings_url

router = APIRouter(prefix="/email", tags=["email"])


@router.get("/status", response_model=EmailStatusResponse)
async def email_status(db: AsyncSession = Depends(get_db)):
    return await service.get_status(db)


@router.get("/events", response_model=list[EmailEventResponse])
async def email_events(db: AsyncSession = Depends(get_db)):
    return await service.list_recent(db)


@router.delete("/events/{event_id}")
async def remove_email_event(event_id: int, db: AsyncSession = Depends(get_db)):
    await service.remove_event(db, event_id)
    return {"message": "Event removed"}


@router.post("/disconnect/{provider}")
async def disconnect_email(provider: str, db: AsyncSession = Depends(get_db)):
    await service.disconnect(db, provider)
    return {"message": "Disconnected"}


@router.get("/connect/{provider}")
async def connect_email(provider: str, request: Request, db: AsyncSession = Depends(get_db)):
    try:
        url = await service.begin_connect(db, provider, request)
    except ValidationError:
        return RedirectResponse(settings_url(configured_public_url(), "setup"))
    return RedirectResponse(url)


@router.get("/callback/{provider}")
async def email_callback(
    provider: str,
    db: AsyncSession = Depends(get_db),
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    if error:
        return RedirectResponse(await service.complete_connect(db, provider, None, None))
    destination = await service.complete_connect(db, provider, code, state)
    return RedirectResponse(destination)
