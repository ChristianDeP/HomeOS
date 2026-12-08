import pytest
from httpx import ASGITransport, AsyncClient

from app.core.database import Base, engine
from app.main import app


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


@pytest.mark.asyncio
async def test_news_response_shape(client):
    response = await client.get("/api/v1/news")
    assert response.status_code == 200
    data = response.json()
    assert "stories" in data
    assert "source_note" in data
    assert "BBC" in data["source_note"]
    assert "Guardian" in data["source_note"]
    assert isinstance(data["stories"], list)
    assert "Independent" in data["source_note"] or "Sky" in data["source_note"]
    if data["stories"]:
        story = data["stories"][0]
        assert story["title"]
        assert story["summary"]
        assert story["body"]
        assert "\n" in story["body"] or len(story["body"]) > 80
        assert story["sources"]
        assert story["sources"][0]["name"]
        assert story["sources"][0]["url"].startswith("http")
