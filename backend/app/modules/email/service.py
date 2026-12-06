"""Connect a mailbox, read it, and store confirmed events once."""

import secrets
from datetime import date, timedelta

from fastapi import Request
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.core.logging import get_logger
from app.core.time import utcnow
from app.modules.email import gmail, outlook
from app.modules.email.errors import MailSyncError
from app.modules.email.models import EmailConnection, EmailEvent, OAuthState
from app.modules.email.parser import InboundEmail, ParsedEvent, extract_events
from app.modules.email.schemas import EmailEventResponse, EmailProviderStatus, EmailStatusResponse
from app.modules.email.urls import configured_public_url, public_url_from_request, settings_url

logger = get_logger(__name__)

PROVIDERS = ("gmail", "outlook")
RECENT_LIMIT = 20
SYNC_WINDOW = timedelta(days=7)


def provider_configured(provider: str) -> bool:
    from app.core.config import settings

    if provider == "gmail":
        return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)
    if provider == "outlook":
        return bool(settings.MICROSOFT_CLIENT_ID and settings.MICROSOFT_CLIENT_SECRET)
    return False


def _check_provider(provider: str) -> None:
    if provider not in PROVIDERS:
        raise NotFoundError("Email provider", provider)


def to_response(row: EmailEvent) -> EmailEventResponse:
    return EmailEventResponse(
        id=row.id,
        title=row.title,
        event_date=row.event_date,
        time=row.event_time,
        location=row.location,
        source_url=row.source_url,
        needs_review=row.needs_review,
        provider=row.provider,
    )


async def get_status(db: AsyncSession) -> EmailStatusResponse:
    rows = list((await db.scalars(select(EmailConnection))).all())
    by_provider = {row.provider: row for row in rows}
    public = configured_public_url()

    def one(provider: str) -> EmailProviderStatus:
        row = by_provider.get(provider)
        if row is None:
            return EmailProviderStatus(configured=provider_configured(provider), connected=False)
        return EmailProviderStatus(
            configured=provider_configured(provider),
            connected=True,
            email=row.email_address or None,
            last_error=row.last_error,
            last_synced_at=row.last_synced_at,
        )

    return EmailStatusResponse(
        gmail=one("gmail"),
        outlook=one("outlook"),
        public_url=public,
        gmail_redirect_uri=gmail.redirect_uri(public),
        outlook_redirect_uri=outlook.redirect_uri(public),
    )


async def begin_connect(db: AsyncSession, provider: str, request: Request) -> str:
    _check_provider(provider)
    if not provider_configured(provider):
        raise ValidationError(
            f"{provider} is not configured. Set its client id and secret in .env, "
            "restart docker compose, and register the redirect URI shown in Settings."
        )
    public = public_url_from_request(request)
    cutoff = utcnow() - timedelta(minutes=15)
    stale = list((await db.scalars(select(OAuthState).where(OAuthState.created_at < cutoff))).all())
    for row in stale:
        await db.delete(row)
    state = secrets.token_urlsafe(32)
    db.add(OAuthState(state=state, provider=provider, public_base=public, created_at=utcnow()))
    await db.flush()
    if provider == "gmail":
        return gmail.authorize_url(state, public)
    return outlook.authorize_url(state, public)


async def complete_connect(db: AsyncSession, provider: str, code: str | None, state: str | None) -> str:
    """Store tokens and return the settings URL to send the browser to."""
    public = configured_public_url()
    _check_provider(provider)
    if not code or not state:
        return settings_url(public, "error")
    saved = await db.get(OAuthState, state)
    if saved is None or saved.provider != provider:
        return settings_url(public, "error")
    public = saved.public_base or public
    await db.delete(saved)
    try:
        if provider == "gmail":
            bundle = await gmail.exchange_code(code, public)
            address = await gmail.fetch_address(bundle.access_token)
        else:
            bundle = await outlook.exchange_code(code, public)
            address = await outlook.fetch_address(bundle.access_token)
    except MailSyncError:
        logger.warning("Email connect failed for %s", provider)
        return settings_url(public, "error")
    if not bundle.refresh_token:
        logger.warning("Email connect for %s returned no refresh token", provider)
        return settings_url(public, "error")

    connection = await db.scalar(select(EmailConnection).where(EmailConnection.provider == provider))
    if connection is None:
        connection = EmailConnection(
            provider=provider,
            email_address=address,
            access_token=bundle.access_token,
            refresh_token=bundle.refresh_token,
            token_expiry=utcnow() + timedelta(seconds=bundle.expires_in),
            connected_at=utcnow(),
        )
        db.add(connection)
    else:
        connection.email_address = address
        connection.access_token = bundle.access_token
        connection.refresh_token = bundle.refresh_token
        connection.token_expiry = utcnow() + timedelta(seconds=bundle.expires_in)
        connection.last_error = None
    await db.flush()
    await sync_connection(db, connection)
    return settings_url(public, "connected")


async def disconnect(db: AsyncSession, provider: str) -> None:
    _check_provider(provider)
    connection = await db.scalar(select(EmailConnection).where(EmailConnection.provider == provider))
    if connection is not None:
        await db.delete(connection)
        await db.flush()


async def list_recent(db: AsyncSession) -> list[EmailEventResponse]:
    rows = list(
        (
            await db.scalars(
                select(EmailEvent)
                .where(EmailEvent.removed.is_(False))
                .order_by(EmailEvent.created_at.desc(), EmailEvent.id.desc())
                .limit(RECENT_LIMIT)
            )
        ).all()
    )
    return [to_response(row) for row in rows]


async def remove_event(db: AsyncSession, event_id: int) -> None:
    row = await db.get(EmailEvent, event_id)
    if row is None:
        raise NotFoundError("Email event", event_id)
    row.removed = True
    await db.flush()


async def get_events_for_date(db: AsyncSession, day: date) -> list[EmailEventResponse]:
    rows = list(
        (
            await db.scalars(
                select(EmailEvent)
                .where(EmailEvent.removed.is_(False), EmailEvent.event_date == day)
                .order_by(EmailEvent.event_time.is_(None), EmailEvent.event_time, EmailEvent.id)
            )
        ).all()
    )
    return [to_response(row) for row in rows]


async def ingest_emails(db: AsyncSession, emails: list[InboundEmail]) -> int:
    added = 0
    for email in emails:
        for event in extract_events(email):
            if await _save_event(db, event):
                added += 1
    return added


async def _save_event(db: AsyncSession, event: ParsedEvent) -> bool:
    conditions = [EmailEvent.dedup_key == event.dedup_key]
    if event.fingerprint:
        conditions.append(EmailEvent.fingerprint == event.fingerprint)
    existing = await db.scalar(select(EmailEvent.id).where(or_(*conditions)))
    if existing is not None:
        return False
    db.add(
        EmailEvent(
            dedup_key=event.dedup_key,
            fingerprint=event.fingerprint,
            provider=event.provider,
            message_id=event.message_id,
            title=event.title,
            event_date=event.event_date,
            event_time=event.event_time,
            location=event.location,
            source_url=event.source_url,
            needs_review=event.needs_review,
            subject=event.subject,
            removed=False,
            created_at=utcnow(),
        )
    )
    await db.flush()
    return True


async def _access_token(db: AsyncSession, connection: EmailConnection) -> str:
    if connection.token_expiry > utcnow() + timedelta(minutes=2):
        return connection.access_token
    if connection.provider == "gmail":
        bundle = await gmail.refresh_access_token(connection.refresh_token)
    else:
        bundle = await outlook.refresh_access_token(connection.refresh_token)
    connection.access_token = bundle.access_token
    if bundle.refresh_token:
        connection.refresh_token = bundle.refresh_token
    connection.token_expiry = utcnow() + timedelta(seconds=bundle.expires_in)
    await db.flush()
    return connection.access_token


async def sync_connection(db: AsyncSession, connection: EmailConnection) -> None:
    since = utcnow() - SYNC_WINDOW
    try:
        token = await _access_token(db, connection)
        if connection.provider == "gmail":
            messages = await gmail.fetch_messages(token, since)
        else:
            messages = await outlook.fetch_messages(token, since)
        added = await ingest_emails(db, messages)
        connection.last_synced_at = utcnow()
        connection.last_error = None
        logger.info("Email sync for %s added %d events", connection.provider, added)
    except MailSyncError as exc:
        connection.last_error = exc.user_message[:300]
        logger.warning("Email sync failed for %s", connection.provider)
    except Exception:
        connection.last_error = "Couldn't read new mail. HomeOS will try again later."
        logger.exception("Email sync failed for %s", connection.provider)


async def sync_all_connections(db: AsyncSession) -> None:
    connections = list((await db.scalars(select(EmailConnection))).all())
    for connection in connections:
        await sync_connection(db, connection)
