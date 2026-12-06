"""Public URL and OAuth redirect helpers for the email connector.

Docker Compose puts nginx in front of the API on port 80. The redirect URI Google
or Microsoft sees must be the same string on authorize and on the token exchange.
APP_PUBLIC_URL is that origin. The request Host is used only when it matches.
"""

from fastapi import Request

from app.core.config import settings


def configured_public_url() -> str:
    return (settings.APP_PUBLIC_URL or "http://localhost").rstrip("/")


def public_url_from_request(request: Request) -> str:
    """Origin the browser used, preferring APP_PUBLIC_URL when the host matches."""
    configured = configured_public_url()
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "http").split(",")[0].strip()
    if not host:
        return configured
    request_origin = f"{proto}://{host}".rstrip("/")
    configured_host = configured.split("://", 1)[-1]
    if host == configured_host or host.split(":")[0] == configured_host.split(":")[0]:
        return configured
    return request_origin


def redirect_uri(provider: str, base_url: str | None = None) -> str:
    base = (base_url or configured_public_url()).rstrip("/")
    return f"{base}/api/v1/email/callback/{provider}"


def settings_url(base_url: str | None = None, notice: str | None = None) -> str:
    base = (base_url or configured_public_url()).rstrip("/")
    if notice:
        return f"{base}/settings?email={notice}"
    return f"{base}/settings"


def credential(value: str) -> str:
    """Strip accidental whitespace or wrapping quotes from .env values."""
    text = (value or "").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {"'", '"'}:
        return text[1:-1].strip()
    return text
