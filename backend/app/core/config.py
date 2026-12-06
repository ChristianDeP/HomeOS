from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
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
    # Origin you open in the browser, with no path. Docker on port 80 uses http://localhost.
    APP_PUBLIC_URL: str = "http://localhost"


settings = Settings()
