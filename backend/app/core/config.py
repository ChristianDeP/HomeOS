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
    DEBUG: bool = True
    VERSION: str = "1.5"

    DATABASE_URL: str = f"sqlite+aiosqlite:///{BASE_DIR / 'homeos.db'}"

    CORS_ORIGINS: list[str] = ["http://localhost:5173"]

    API_V1_PREFIX: str = "/api/v1"

    # St Peter Port, Guernsey. Prayer times use the same coordinates.
    # The home time zone is Europe/London and is fixed in app.core.time.
    WEATHER_LATITUDE: float = 49.4542
    WEATHER_LONGITUDE: float = -2.5361
    WEATHER_LOCATION_NAME: str = "Guernsey"
    WEATHER_CACHE_MINUTES: int = 30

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
        mode="before",
    )
    @classmethod
    def strip_env_noise(cls, value: object) -> str:
        return _clean_secret(value)


settings = Settings()
