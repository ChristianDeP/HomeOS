from pydantic import BaseModel, Field


class TideEvent(BaseModel):
    time: str
    height_m: float
    type: str  # high | low


class HourlyWeather(BaseModel):
    time: str
    temperature: float
    rain_chance: int
    weather_code: int
    wind_speed: float
    wind_direction: int


class WeatherResponse(BaseModel):
    temperature: float
    condition: str
    icon: str
    wind_speed: float = 0
    wind_direction: int = 0
    wind_compass: str = "N"
    feels_like: float = 0
    rain_chance: int = 0
    temp_high: float = 0
    temp_low: float = 0
    is_day: bool = True
    location: str = "Woodcote, Guernsey"
    latitude: float = 49.4371
    longitude: float = -2.5561
    hourly: list[HourlyWeather] = Field(default_factory=list)
    tides: list[TideEvent] = Field(default_factory=list)
    tide_source: str = "Open-Meteo Marine (Meteo-France SMOC sea_level_height_msl)"
    tide_note: str = (
        "Heights are metres above mean sea level from Open-Meteo's free marine forecast "
        "at the home coordinates (no API key). Times are interpolated from hourly "
        "model output, so they are a guide — not official harbour tide tables."
    )
