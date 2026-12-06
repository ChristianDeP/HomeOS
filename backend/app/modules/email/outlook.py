"""Outlook / Microsoft 365 read-only OAuth and message fetch. Tokens are not logged."""

import base64
from datetime import UTC, datetime
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.modules.email.errors import MailSyncError
from app.modules.email.parser import InboundEmail, html_to_text
from app.modules.email.types import TokenBundle
from app.modules.email.urls import redirect_uri as build_redirect_uri

OUTLOOK_SCOPES = "offline_access openid email https://graph.microsoft.com/Mail.Read"
AUTH_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
TOKEN_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/token"
GRAPH = "https://graph.microsoft.com/v1.0"
MAX_MESSAGES = 80


def redirect_uri(base_url: str | None = None) -> str:
    return build_redirect_uri("outlook", base_url)


def authorize_url(state: str, base_url: str | None = None) -> str:
    query = urlencode(
        {
            "client_id": settings.MICROSOFT_CLIENT_ID,
            "redirect_uri": redirect_uri(base_url),
            "response_type": "code",
            "scope": OUTLOOK_SCOPES,
            "response_mode": "query",
            "prompt": "consent",
            "state": state,
        }
    )
    return f"{AUTH_URL}?{query}"


def _token_from_response(payload: dict[str, object], previous_refresh: str | None = None) -> TokenBundle:
    access = payload.get("access_token")
    if not isinstance(access, str) or not access:
        raise MailSyncError("Outlook didn't return an access token. Try Connect again.")
    refresh = payload.get("refresh_token")
    expires = payload.get("expires_in")
    return TokenBundle(
        access_token=access,
        refresh_token=refresh if isinstance(refresh, str) else previous_refresh,
        expires_in=int(expires) if isinstance(expires, int) else 3600,
    )


async def exchange_code(code: str, base_url: str | None = None) -> TokenBundle:
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.MICROSOFT_CLIENT_ID,
                "client_secret": settings.MICROSOFT_CLIENT_SECRET,
                "redirect_uri": redirect_uri(base_url),
                "grant_type": "authorization_code",
                "scope": OUTLOOK_SCOPES,
            },
        )
    if response.status_code >= 400:
        raise MailSyncError("Outlook refused the connection. Check MICROSOFT_CLIENT_ID / MICROSOFT_CLIENT_SECRET and that the redirect URI in Entra matches APP_PUBLIC_URL exactly.")
    return _token_from_response(response.json())


async def refresh_access_token(refresh_token: str) -> TokenBundle:
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            TOKEN_URL,
            data={
                "refresh_token": refresh_token,
                "client_id": settings.MICROSOFT_CLIENT_ID,
                "client_secret": settings.MICROSOFT_CLIENT_SECRET,
                "grant_type": "refresh_token",
                "scope": OUTLOOK_SCOPES,
            },
        )
    if response.status_code >= 400:
        raise MailSyncError("Outlook login expired. Use Disconnect, then Connect again.")
    return _token_from_response(response.json(), previous_refresh=refresh_token)


async def fetch_address(access_token: str) -> str:
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            f"{GRAPH}/me",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"$select": "mail,userPrincipalName"},
        )
    if response.status_code >= 400:
        raise MailSyncError("Outlook didn't accept the connection. Try Connect again.")
    payload = response.json()
    mail = payload.get("mail") or payload.get("userPrincipalName") or ""
    return mail if isinstance(mail, str) else ""


def _is_ics(item: dict[str, object]) -> bool:
    name = str(item.get("name") or "").lower()
    content_type = str(item.get("contentType") or "").lower()
    return name.endswith(".ics") or "calendar" in content_type or content_type == "application/ics"


def message_to_inbound(message: dict[str, object], ics_parts: list[str]) -> InboundEmail:
    body = message.get("body") if isinstance(message.get("body"), dict) else {}
    content = str(body.get("content") or "") if isinstance(body, dict) else ""
    if isinstance(body, dict) and str(body.get("contentType") or "").lower() == "html":
        text = html_to_text(content)
    else:
        text = content
    headers: dict[str, str] = {}
    raw_headers = message.get("internetMessageHeaders")
    if isinstance(raw_headers, list):
        for item in raw_headers:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            value = item.get("value")
            if isinstance(name, str) and isinstance(value, str) and name not in headers:
                headers[name] = value
    received = datetime.now(UTC)
    raw_received = message.get("receivedDateTime")
    if isinstance(raw_received, str):
        received = datetime.fromisoformat(raw_received)
    sender = ""
    from_block = message.get("from")
    if isinstance(from_block, dict):
        address = from_block.get("emailAddress")
        if isinstance(address, dict) and isinstance(address.get("address"), str):
            sender = address["address"]
    message_id = str(message.get("id") or "")
    link = message.get("webLink")
    source = link if isinstance(link, str) and link else "https://outlook.office.com/mail/"
    return InboundEmail(
        provider="outlook",
        message_id=message_id,
        subject=str(message.get("subject") or ""),
        from_address=sender,
        received_at=received,
        body_text=text,
        ics_parts=ics_parts,
        headers=headers,
        source_url=source[:1000],
    )


async def _ics_from_attachments(client: httpx.AsyncClient, headers: dict[str, str], message_id: str) -> list[str]:
    response = await client.get(f"{GRAPH}/me/messages/{message_id}/attachments", headers=headers)
    if response.status_code >= 400:
        return []
    parts: list[str] = []
    for item in response.json().get("value", []):
        if not isinstance(item, dict) or not _is_ics(item):
            continue
        encoded = item.get("contentBytes")
        if not isinstance(encoded, str):
            continue
        try:
            parts.append(base64.b64decode(encoded).decode("utf-8", errors="replace"))
        except (ValueError, TypeError):
            continue
    return parts


async def fetch_messages(access_token: str, since: datetime) -> list[InboundEmail]:
    if since.tzinfo is None:
        since = since.replace(tzinfo=UTC)
    stamp = since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    headers = {"Authorization": f"Bearer {access_token}", "Prefer": 'outlook.timezone="Europe/London"'}
    emails: list[InboundEmail] = []
    url: str | None = f"{GRAPH}/me/messages"
    params: dict[str, str] | None = {
        "$filter": f"receivedDateTime ge {stamp}",
        "$orderby": "receivedDateTime desc",
        "$top": "25",
        "$select": "id,subject,from,receivedDateTime,body,webLink,hasAttachments,internetMessageHeaders",
    }
    async with httpx.AsyncClient(timeout=20) as client:
        seen = 0
        while url and seen < MAX_MESSAGES:
            response = await client.get(url, headers=headers, params=params)
            params = None
            if response.status_code == 401:
                raise MailSyncError("Outlook login expired. Use Disconnect, then Connect again.")
            if response.status_code == 429:
                raise MailSyncError("Outlook is rate limiting. HomeOS will try again later.")
            if response.status_code >= 400:
                raise MailSyncError("Couldn't read Outlook. HomeOS will try again later.")
            payload = response.json()
            for item in payload.get("value", []):
                if seen >= MAX_MESSAGES or not isinstance(item, dict):
                    break
                seen += 1
                ics_parts: list[str] = []
                if item.get("hasAttachments") and isinstance(item.get("id"), str):
                    ics_parts = await _ics_from_attachments(client, headers, item["id"])
                try:
                    emails.append(message_to_inbound(item, ics_parts))
                except (ValueError, TypeError, KeyError):
                    continue
            next_link = payload.get("@odata.nextLink")
            url = next_link if isinstance(next_link, str) else None
    return emails
