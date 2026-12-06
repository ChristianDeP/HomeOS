from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.calendar.birthday_service import get_birthdays_by_date
from app.modules.calendar.calendar_schemas import CalendarDateResponse
from app.modules.email.service import get_events_for_date
from app.modules.tasks.service import get_tasks_by_date


async def get_calendar_by_date(db: AsyncSession, target_date: date) -> CalendarDateResponse:
    tasks = await get_tasks_by_date(db, target_date)
    birthdays = await get_birthdays_by_date(db, target_date.month, target_date.day)
    events = await get_events_for_date(db, target_date)

    return CalendarDateResponse(
        date=target_date.isoformat(),
        tasks=tasks,
        birthdays=birthdays,
        events=events,
    )
