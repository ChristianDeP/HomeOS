from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Member(Base):
    __tablename__ = "members"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    colour: Mapped[str] = mapped_column(String(7), nullable=False)
    # Object key of the avatar in storage ("<id>.jpg"), or NULL when there is none.
    avatar_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    @property
    def avatar_url(self) -> str | None:
        """Stable API path; the backend proxies the bytes from storage."""
        if self.avatar_key:
            return f"/api/v1/members/{self.id}/avatar"
        return None
