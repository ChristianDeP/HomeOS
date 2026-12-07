from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, field_validator


class Recurrence(str, Enum):
    none = "none"
    daily = "daily"
    weekly = "weekly"
    monthly = "monthly"


class MemberSummary(BaseModel):
    id: int
    name: str
    colour: str
    avatar_url: str | None = None

    model_config = {"from_attributes": True}


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    assigned_to: int | None = None
    reminder_at: datetime | None = None
    recurrence: Recurrence = Recurrence.none

    @field_validator("reminder_at")
    @classmethod
    def naive_reminder(cls, value: datetime | None) -> datetime | None:
        # Columns are TIMESTAMP WITHOUT TIME ZONE. Keep the wall-clock value the
        # client sent; Postgres (asyncpg) rejects offset-aware datetimes here.
        if value is not None and value.tzinfo is not None:
            return value.replace(tzinfo=None)
        return value


TaskUpdate = TaskCreate


class TaskResponse(BaseModel):
    id: int
    title: str
    assigned_to: int | None
    is_completed: bool
    completed_at: datetime | None
    reminder_at: datetime | None
    recurrence: str
    created_at: datetime
    member: MemberSummary | None = None

    model_config = {"from_attributes": True}
