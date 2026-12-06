from datetime import date, datetime

from pydantic import BaseModel


class EmailEventResponse(BaseModel):
    id: int
    title: str
    event_date: date
    time: str | None
    location: str | None
    source_url: str
    needs_review: bool
    provider: str


class EmailProviderStatus(BaseModel):
    configured: bool
    connected: bool
    email: str | None = None
    last_error: str | None = None
    last_synced_at: datetime | None = None


class EmailStatusResponse(BaseModel):
    gmail: EmailProviderStatus
    outlook: EmailProviderStatus
    public_url: str
    gmail_redirect_uri: str
    outlook_redirect_uri: str
