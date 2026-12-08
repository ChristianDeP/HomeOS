import os
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def _clean_secret(value: object) -> str:
    text = "" if value is None else str(value).strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {"'", '"'}:
        text = text[1:-1].strip()
    return text


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    APP_NAME: str = "HomeOS"
    # Verbose logging and SQL echo. Off by default on Vercel.
    DEBUG: bool = not bool(os.environ.get("VERCEL"))
    VERSION: str = "1.5"

    # SQLite for local development and tests. In the cloud this is the Supabase
    # pooler URL (postgres://... on port 6543); see app.core.database.
    DATABASE_URL: str = f"sqlite+aiosqlite:///{BASE_DIR / 'homeos.db'}"

    CORS_ORIGINS: list[str] = ["http://localhost:5173"]

    API_V1_PREFIX: str = "/api/v1"

    # Woodcote, St Martin, Guernsey (GY4 6SA). Prayer times use the same coordinates.
    # The home time zone is Europe/London and is fixed in app.core.time.
    WEATHER_LATITUDE: float = 49.4371
    WEATHER_LONGITUDE: float = -2.5561
    WEATHER_LOCATION_NAME: str = "Woodcote, Guernsey"
    WEATHER_CACHE_MINUTES: int = 30
    NEWS_CACHE_MINUTES: int = 15

    # Cloud deployment (Vercel + Supabase). All optional for local development.
    # Bearer secret for POST /api/cron/tick (and accepted on GET /api/health).
    CRON_SECRET: str = ""
    # HMAC key for the signed device cookie. When set, every API request must
    # carry a valid cookie (or the cron bearer on the two cron paths).
    DEVICE_COOKIE_SECRET: str = ""
    # Supabase Storage for avatars. Server-side only; never exposed to the browser.
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    AVATAR_BUCKET: str = "avatars"

    # Optional email connector. Empty values leave the app fully usable.
    # Tokens from OAuth are stored in the local database, not here.
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    MICROSOFT_CLIENT_ID: str = ""
    MICROSOFT_CLIENT_SECRET: str = ""
    # Origin you open in the browser, with no path. Docker (port 80): http://localhost
    APP_PUBLIC_URL: str = "http://localhost"

    @field_validator(
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "MICROSOFT_CLIENT_ID",
        "MICROSOFT_CLIENT_SECRET",
        "APP_PUBLIC_URL",
        "CRON_SECRET",
        "DEVICE_COOKIE_SECRET",
        "SUPABASE_URL",
        "SUPABASE_SERVICE_ROLE_KEY",
        mode="before",
    )
    @classmethod
    def strip_env_noise(cls, value: object) -> str:
        return _clean_secret(value)


    @property
    def on_vercel(self) -> bool:
        return bool(os.environ.get("VERCEL"))


settings = Settings()
