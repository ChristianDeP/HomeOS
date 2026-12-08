from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.modules.news.schemas import NewsFeedResponse
from app.modules.news.service import get_news

router = APIRouter(prefix="/news", tags=["news"])


@router.get("", response_model=NewsFeedResponse)
async def news_feed(db: AsyncSession = Depends(get_db)):
    return await get_news(db)
