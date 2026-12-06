from fastapi import APIRouter

from app.modules.news.schemas import NewsFeedResponse
from app.modules.news.service import get_news

router = APIRouter(prefix="/news", tags=["news"])


@router.get("", response_model=NewsFeedResponse)
async def news_feed():
    return await get_news()
