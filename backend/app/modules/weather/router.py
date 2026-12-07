from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.modules.weather.schemas import WeatherResponse
from app.modules.weather.service import get_weather

router = APIRouter(prefix="/weather", tags=["weather"])


@router.get("", response_model=WeatherResponse)
async def weather(db: AsyncSession = Depends(get_db)):
    return await get_weather(db)
