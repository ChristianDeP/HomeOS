from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.modules.prayer.schemas import PrayerTimesResponse
from app.modules.prayer.service import get_prayer_times

router = APIRouter(prefix="/prayer-times", tags=["prayer"])


@router.get("", response_model=PrayerTimesResponse)
async def prayer_times(db: AsyncSession = Depends(get_db)):
    return await get_prayer_times(db)
