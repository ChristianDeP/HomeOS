from datetime import date, datetime

from sqlalchemy import and_, extract, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.core.time import london_today, utcnow
from app.core.utils import reorder_items, verify_member_exists
from app.modules.tasks.models import Task
from app.modules.tasks.schemas import TaskCreate, TaskUpdate


async def get_all_tasks(db: AsyncSession, assigned_to: int | None = None) -> list[Task]:
    query = select(Task).order_by(Task.sort_order, Task.created_at)
    if assigned_to is not None:
        query = query.where(Task.assigned_to == assigned_to)
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_tasks_by_date(db: AsyncSession, target_date: date) -> list[Task]:
    today = london_today()
    day_of_month = target_date.day

    start_of_day = datetime(target_date.year, target_date.month, target_date.day)
    end_of_day = datetime(target_date.year, target_date.month, target_date.day, 23, 59, 59)

    conditions = [
        and_(Task.reminder_at >= start_of_day, Task.reminder_at <= end_of_day),
        Task.recurrence == "daily",
    ]

    conditions.append(
        and_(Task.recurrence == "weekly", extract("dow", Task.created_at) == target_date.isoweekday() % 7)
    )

    conditions.append(
        and_(Task.recurrence == "monthly", extract("day", Task.created_at) == day_of_month)
    )

    if target_date == today:
        conditions.append(
            and_(Task.recurrence == "none", Task.reminder_at.is_(None))
        )

    result = await db.execute(
        select(Task).where(or_(*conditions)).order_by(Task.sort_order, Task.created_at)
    )
    return list(result.scalars().all())


async def create_task(db: AsyncSession, data: TaskCreate) -> Task:
    if data.assigned_to is not None:
        await verify_member_exists(db, data.assigned_to)

    task = Task(title=data.title, assigned_to=data.assigned_to, reminder_at=data.reminder_at, recurrence=data.recurrence.value)
    db.add(task)
    await db.flush()
    await db.refresh(task)
    return task


async def update_task(db: AsyncSession, task_id: int, data: TaskUpdate) -> Task:
    result = await db.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundError("Task", task_id)

    if data.assigned_to is not None:
        await verify_member_exists(db, data.assigned_to)

    task.title = data.title
    task.assigned_to = data.assigned_to
    task.reminder_at = data.reminder_at
    task.recurrence = data.recurrence.value
    await db.flush()
    await db.refresh(task)
    return task


async def toggle_task(db: AsyncSession, task_id: int) -> Task:
    result = await db.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundError("Task", task_id)

    task.is_completed = not task.is_completed
    task.completed_at = utcnow() if task.is_completed else None
    await db.flush()
    await db.refresh(task)
    return task


async def reorder_tasks(db: AsyncSession, ids: list[int]) -> None:
    await reorder_items(db, Task, ids)


async def delete_task(db: AsyncSession, task_id: int) -> None:
    result = await db.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise NotFoundError("Task", task_id)
    await db.delete(task)
