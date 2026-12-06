"""Gmail read-only OAuth and message fetch. Tokens are not logged."""

import base64
from datetime import UTC, datetime
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.modules.email.errors import MailSyncError
from app.modules.email.parser import InboundEmail, inbound_from_rfc822
from app.modules.email.types import TokenBundle
from app.modules.email.urls import redirect_uri as build_redirect_uri

GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
PROFILE_URL = "https://gmail.googleapis.com/gmail/v1/users/me/profile"
LIST_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
MAX_MESSAGES = 80


def redirect_uri(base_url: str | None = None) -> str:
    return build_redirect_uri("gmail", base_url)


def authorize_url(state: str, base_url: str | None = None) -> str:
    query = urlencode(
        {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": redirect_uri(base_url),
            "response_type": "code",
            "scope": GMAIL_SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "false",
            "state": state,
        }
    )
    return f"{AUTH_URL}?{query}"


def _token_from_response(payload: dict[str, object]) -> TokenBundle:
    access = payload.get("access_token")
    if not isinstance(access, str) or not access:
        raise MailSyncError("Gmail didn't return an access token. Try Connect again.")
    refresh = payload.get("refresh_token")
    expires = payload.get("expires_in")
    return TokenBundle(
        access_token=access,
        refresh_token=refresh if isinstance(refresh, str) else None,
        expires_in=int(expires) if isinstance(expires, int) else 3600,
    )


async def exchange_code(code: str, base_url: str | None = None) -> TokenBundle:
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": redirect_uri(base_url),
                "grant_type": "authorization_code",
            },
        )
    if response.status_code >= 400:
        raise MailSyncError(
            "Gmail refused the connection. Check GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET "
            "and that the redirect URI in Google Cloud matches APP_PUBLIC_URL exactly."
        )
    return _token_from_response(response.json())


async def refresh_access_token(refresh_token: str) -> TokenBundle:
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            TOKEN_URL,
            data={
                "refresh_token": refresh_token,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "grant_type": "refresh_token",
            },
        )
    if response.status_code >= 400:
        raise MailSyncError("Gmail login expired. Use Disconnect, then Connect again.")
    bundle = _token_from_response(response.json())
    if bundle.refresh_token is None:
        bundle.refresh_token = refresh_token
    return bundle


async def fetch_address(access_token: str) -> str:
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(PROFILE_URL, headers={"Authorization": f"Bearer {access_token}"})
    if response.status_code >= 400:
        raise MailSyncError("Gmail didn't accept the connection. Try Connect again.")
    address = response.json().get("emailAddress")
    return address if isinstance(address, str) else ""


def message_to_inbound(data: dict[str, object]) -> InboundEmail:
    raw_text = data.get("raw") if isinstance(data.get("raw"), str) else ""
    padding = "=" * (-len(raw_text) % 4)
    raw = base64.urlsafe_b64decode(raw_text + padding)
    internal = data.get("internalDate")
    fallback = datetime.now(UTC)
    if isinstance(internal, str) and internal.isdigit():
        fallback = datetime.fromtimestamp(int(internal) / 1000, tz=UTC)
    message_id = str(data.get("id") or "")
    return inbound_from_rfc822(
        provider="gmail",
        message_id=message_id,
        raw=raw,
        source_url=f"https://mail.google.com/mail/u/0/#all/{message_id}",
        received_fallback=fallback,
    )


async def fetch_messages(access_token: str, since: datetime) -> list[InboundEmail]:
    if since.tzinfo is None:
        since = since.replace(tzinfo=UTC)
    after = int(since.timestamp()) - 60
    headers = {"Authorization": f"Bearer {access_token}"}
    emails: list[InboundEmail] = []
    async with httpx.AsyncClient(timeout=20) as client:
        ids: list[str] = []
        page: str | None = None
        while len(ids) < MAX_MESSAGES:
            params: dict[str, str | int] = {
                "q": f"after:{after} -in:spam -in:trash",
                "maxResults": 25,
            }
            if page:
                params["pageToken"] = page
            listed = await client.get(LIST_URL, headers=headers, params=params)
            if listed.status_code == 429:
                raise MailSyncError("Gmail is rate limiting. HomeOS will try again later.")
            if listed.status_code == 401:
                raise MailSyncError("Gmail login expired. Use Disconnect, then Connect again.")
            if listed.status_code >= 400:
                raise MailSyncError("Couldn't read Gmail. HomeOS will try again later.")
            body = listed.json()
            ids.extend(str(item["id"]) for item in body.get("messages", []) if item.get("id"))
            page = body.get("nextPageToken")
            if not page:
                break

        for message_id in ids[:MAX_MESSAGES]:
            detail = await client.get(
                f"{LIST_URL}/{message_id}",
                headers=headers,
                params={"format": "raw"},
            )
            if detail.status_code == 401:
                raise MailSyncError("Gmail login expired. Use Disconnect, then Connect again.")
            if detail.status_code >= 400:
                continue
            try:
                emails.append(message_to_inbound(detail.json()))
            except (ValueError, KeyError, TypeError):
                continue
    return emails
