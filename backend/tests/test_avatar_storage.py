"""Avatars in Supabase Storage (mocked REST API) and the unconfigured cloud case."""

import io

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image

from app.core import storage
from app.core.config import settings
from app.core.database import Base, engine
from app.core.storage import SupabaseAvatarStore
from app.main import app

SERVICE_KEY = "service-role-key-for-tests"


@pytest.fixture(autouse=True)
async def setup_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


class FakeSupabase:
    """Just enough of the Storage REST API: private bucket, bearer + apikey required."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if (
            request.headers.get("authorization") != f"Bearer {SERVICE_KEY}"
            or request.headers.get("apikey") != SERVICE_KEY
        ):
            return httpx.Response(401, json={"message": "unauthorised"})
        prefix = "/storage/v1/object/avatars/"
        assert request.url.path.startswith(prefix), request.url.path
        key = request.url.path[len(prefix) :]
        if request.method == "POST":
            assert request.headers["x-upsert"] == "true"
            assert request.headers["content-type"] == "image/jpeg"
            self.objects[key] = request.content
            return httpx.Response(200, json={"Key": f"avatars/{key}"})
        if request.method == "GET":
            if key not in self.objects:
                return httpx.Response(400, json={"error": "not_found"})
            return httpx.Response(200, content=self.objects[key])
        if request.method == "DELETE":
            self.objects.pop(key, None)
            return httpx.Response(200, json={})
        return httpx.Response(405)


@pytest.fixture
def supabase(monkeypatch):
    fake = FakeSupabase()
    store = SupabaseAvatarStore(
        "https://ref.supabase.co/", SERVICE_KEY, "avatars", transport=httpx.MockTransport(fake)
    )
    monkeypatch.setattr("app.modules.members.service.get_avatar_store", lambda: store)
    return fake


def _png() -> io.BytesIO:
    buffer = io.BytesIO()
    Image.new("RGB", (600, 400), color="blue").save(buffer, format="PNG")
    buffer.seek(0)
    return buffer


async def _member(client) -> dict:
    return (await client.post("/api/v1/members", json={"name": "Ada", "colour": "#111111"})).json()


async def test_upload_goes_to_the_private_bucket_and_is_proxied_back(client, supabase):
    member = await _member(client)
    upload = await client.post(
        f"/api/v1/members/{member['id']}/avatar", files={"file": ("a.png", _png(), "image/png")}
    )
    assert upload.status_code == 200
    assert upload.json()["avatar_url"] == f"/api/v1/members/{member['id']}/avatar"
    assert list(supabase.objects) == [f"{member['id']}.jpg"]

    listed = (await client.get("/api/v1/members")).json()
    assert listed[0]["avatar_url"] == f"/api/v1/members/{member['id']}/avatar"

    served = await client.get(f"/api/v1/members/{member['id']}/avatar")
    assert served.status_code == 200
    assert served.headers["content-type"] == "image/jpeg"
    assert served.headers["cache-control"] == "private, max-age=300"
    assert Image.open(io.BytesIO(served.content)).size == (256, 256)


async def test_nothing_in_api_responses_reveals_storage_or_the_key(client, supabase):
    member = await _member(client)
    await client.post(
        f"/api/v1/members/{member['id']}/avatar", files={"file": ("a.png", _png(), "image/png")}
    )
    body = (await client.get("/api/v1/members")).text
    assert "supabase" not in body
    assert SERVICE_KEY not in body


async def test_listing_members_makes_no_storage_calls(client, supabase):
    member = await _member(client)
    await client.post(
        f"/api/v1/members/{member['id']}/avatar", files={"file": ("a.png", _png(), "image/png")}
    )
    before = len(supabase.requests)
    await client.get("/api/v1/members")
    await client.get("/api/v1/tasks")
    assert len(supabase.requests) == before


async def test_delete_avatar_and_delete_member_remove_the_object(client, supabase):
    member = await _member(client)
    path = f"/api/v1/members/{member['id']}/avatar"
    await client.post(path, files={"file": ("a.png", _png(), "image/png")})
    assert (await client.delete(path)).status_code == 200
    assert supabase.objects == {}
    assert (await client.get(path)).status_code == 404
    assert (await client.get("/api/v1/members")).json()[0]["avatar_url"] is None

    await client.post(path, files={"file": ("a.png", _png(), "image/png")})
    await client.delete(f"/api/v1/members/{member['id']}")
    assert supabase.objects == {}


async def test_storage_failure_is_a_clear_error(client, monkeypatch):
    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"message": "nope"})

    store = SupabaseAvatarStore("https://ref.supabase.co", "bad", "avatars", transport=httpx.MockTransport(refuse))
    monkeypatch.setattr("app.modules.members.service.get_avatar_store", lambda: store)
    member = await _member(client)
    response = await client.post(
        f"/api/v1/members/{member['id']}/avatar", files={"file": ("a.png", _png(), "image/png")}
    )
    assert response.status_code == 502
    assert "Avatar upload failed" in response.json()["error"]
    assert (await client.get("/api/v1/members")).json()[0]["avatar_url"] is None


async def test_on_vercel_without_keys_upload_fails_clearly_but_the_app_works(client, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(settings, "DEVICE_COOKIE_SECRET", "")
    monkeypatch.setattr(settings, "SUPABASE_URL", "")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "")
    # The device gate fails closed on Vercel without its secret; that is covered in
    # test_device_auth. Here the gate is satisfied so the storage path is what is tested.
    from app.core.device_auth import COOKIE_NAME, sign_device_cookie

    monkeypatch.setattr(settings, "DEVICE_COOKIE_SECRET", "s")
    client.cookies.set(COOKIE_NAME, sign_device_cookie("s"))

    member = await _member(client)
    response = await client.post(
        f"/api/v1/members/{member['id']}/avatar", files={"file": ("a.png", _png(), "image/png")}
    )
    assert response.status_code == 503
    assert "SUPABASE_URL" in response.json()["error"]
    assert "SUPABASE_SERVICE_ROLE_KEY" in response.json()["error"]

    assert (await client.get("/api/v1/members")).status_code == 200
    assert (await client.delete(f"/api/v1/members/{member['id']}")).status_code == 200


def test_store_selection(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setattr(settings, "SUPABASE_URL", "")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "")
    assert isinstance(storage.get_avatar_store(), storage.FilesystemAvatarStore)

    monkeypatch.setattr(settings, "SUPABASE_URL", "https://ref.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "k")
    assert isinstance(storage.get_avatar_store(), SupabaseAvatarStore)
