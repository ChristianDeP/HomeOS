"""Avatar storage.

Cloud: a private Supabase Storage bucket, reached server-side over the Storage
REST API with the service-role key. The key never leaves the backend; browsers
get avatars through the API, which proxies the bytes.

Local development and Docker: files under ``data/avatars``.
"""

from pathlib import Path
from typing import Protocol

import httpx

from app.core.config import settings
from app.core.exceptions import HomeOSException
from app.core.logging import get_logger

logger = get_logger(__name__)

AVATAR_DIR = Path("data/avatars")


class AvatarStorageError(HomeOSException):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message=message, status_code=status_code)


class AvatarStore(Protocol):
    async def save(self, key: str, data: bytes) -> None: ...

    async def load(self, key: str) -> bytes | None: ...

    async def delete(self, key: str) -> None: ...


class FilesystemAvatarStore:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    async def save(self, key: str, data: bytes) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        (self.directory / key).write_bytes(data)

    async def load(self, key: str) -> bytes | None:
        path = self.directory / key
        return path.read_bytes() if path.is_file() else None

    async def delete(self, key: str) -> None:
        path = self.directory / key
        if path.is_file():
            path.unlink()


class SupabaseAvatarStore:
    """Thin client for the Supabase Storage object endpoints."""

    def __init__(
        self,
        url: str,
        service_key: str,
        bucket: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base = f"{url.rstrip('/')}/storage/v1"
        self.bucket = bucket
        self._headers = {"Authorization": f"Bearer {service_key}", "apikey": service_key}
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=15, headers=self._headers, transport=self._transport)

    def _object_url(self, key: str) -> str:
        return f"{self.base}/object/{self.bucket}/{key}"

    async def _send(self, method: str, url: str, **kwargs) -> httpx.Response:
        try:
            async with self._client() as client:
                return await client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            logger.warning("Avatar storage request failed: %s", type(exc).__name__)
            raise AvatarStorageError("Avatar storage is unreachable") from exc

    async def ensure_bucket(self) -> None:
        """Create the private bucket if it is missing. Used by the migration script."""
        response = await self._send(
            "POST",
            f"{self.base}/bucket",
            json={"id": self.bucket, "name": self.bucket, "public": False},
        )
        already_exists = response.status_code in (400, 409) and "exist" in response.text.lower()
        if response.status_code >= 300 and not already_exists:
            raise AvatarStorageError(
                f"Could not create storage bucket (HTTP {response.status_code})"
            )

    async def save(self, key: str, data: bytes) -> None:
        response = await self._send(
            "POST",
            self._object_url(key),
            content=data,
            headers={"Content-Type": "image/jpeg", "x-upsert": "true"},
        )
        if response.status_code >= 300:
            logger.warning("Avatar upload failed with HTTP %d", response.status_code)
            raise AvatarStorageError(f"Avatar upload failed (HTTP {response.status_code})")

    async def load(self, key: str) -> bytes | None:
        response = await self._send("GET", self._object_url(key))
        if response.status_code in (400, 404):
            return None
        if response.status_code >= 300:
            raise AvatarStorageError(f"Avatar download failed (HTTP {response.status_code})")
        return response.content

    async def delete(self, key: str) -> None:
        response = await self._send("DELETE", self._object_url(key))
        if response.status_code >= 300 and response.status_code not in (400, 404):
            raise AvatarStorageError(f"Avatar delete failed (HTTP {response.status_code})")


def get_avatar_store() -> AvatarStore:
    if settings.SUPABASE_URL and settings.SUPABASE_SERVICE_ROLE_KEY:
        return SupabaseAvatarStore(
            settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY, settings.AVATAR_BUCKET
        )
    if settings.on_vercel:
        # Serverless filesystems are read-only and ephemeral: fail clearly.
        raise AvatarStorageError(
            "Avatar storage is not configured. Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.",
            status_code=503,
        )
    return FilesystemAvatarStore(AVATAR_DIR)
