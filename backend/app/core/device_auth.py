"""Signed device cookie and cron bearer checks.

The real gate is the Vercel Routing Middleware in ``/middleware.ts``. This module
repeats the same checks inside FastAPI as defence in depth, so the API still
refuses strangers if the middleware is ever bypassed or misconfigured.

Cookie value: ``v1.<issued-at unix seconds>.<base64url HMAC-SHA256>`` where the
MAC is over ``v1.<issued-at>`` with DEVICE_COOKIE_SECRET. Keep this in step with
middleware.ts. Rotating the secret invalidates every device.
"""

import base64
import hashlib
import hmac
import time

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import settings

COOKIE_NAME = "__Host-woodcote-device"
COOKIE_VERSION = "v1"
COOKIE_MAX_AGE = 400 * 24 * 60 * 60
CLOCK_SKEW = 5 * 60

# Paths that Vercel cron / pg_cron call with `Authorization: Bearer <CRON_SECRET>`.
CRON_PATHS = frozenset({"/api/cron/tick", "/api/health"})
ROBOTS_HEADER = "noindex, nofollow"


def _mac(secret: str, payload: str) -> str:
    digest = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def sign_device_cookie(secret: str, issued_at: int | None = None) -> str:
    issued = int(time.time()) if issued_at is None else issued_at
    payload = f"{COOKIE_VERSION}.{issued}"
    return f"{payload}.{_mac(secret, payload)}"


def verify_device_cookie(secret: str, value: str | None, now: int | None = None) -> bool:
    if not secret or not value:
        return False
    parts = value.split(".")
    if len(parts) != 3 or parts[0] != COOKIE_VERSION or not parts[1].isdigit():
        return False
    expected = _mac(secret, f"{parts[0]}.{parts[1]}")
    if not hmac.compare_digest(expected.encode(), parts[2].encode()):
        return False
    current = int(time.time()) if now is None else now
    issued = int(parts[1])
    return issued <= current + CLOCK_SKEW and current - issued <= COOKIE_MAX_AGE


def bearer_matches(header: str | None, secret: str) -> bool:
    """Constant-time check of an ``Authorization: Bearer <secret>`` header."""
    if not secret or not header:
        return False
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer":
        return False
    return hmac.compare_digest(token.strip().encode(), secret.encode())


class DeviceGateMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = self._refusal(request) or await call_next(request)
        response.headers["X-Robots-Tag"] = ROBOTS_HEADER
        return response

    @staticmethod
    def _refusal(request: Request) -> Response | None:
        if request.method == "OPTIONS":
            return None
        secret = settings.DEVICE_COOKIE_SECRET
        if not secret:
            if settings.on_vercel:
                # Fail closed: a cloud deployment without the secret must not be open.
                return JSONResponse(
                    {"error": "Access gate is not configured (DEVICE_COOKIE_SECRET)"},
                    status_code=503,
                )
            return None  # local development / Docker on the home network
        if request.url.path in CRON_PATHS and bearer_matches(
            request.headers.get("authorization"), settings.CRON_SECRET
        ):
            return None
        if verify_device_cookie(secret, request.cookies.get(COOKIE_NAME)):
            return None
        return JSONResponse({"error": "Unauthorised"}, status_code=401)
