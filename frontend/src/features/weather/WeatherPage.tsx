import { PageHeader, LoadingSpinner } from "../../components";
import { useWeather } from "../../hooks/useWeather";
import { useSwipeTabs } from "../../hooks/useSwipeTabs";
import WeatherScene from "./WeatherScene";

export default function WeatherPage() {
  const { data: weather, isLoading } = useWeather();
  const swipe = useSwipeTabs(null, "/news");

  return (
    <div {...swipe} className="space-y-4 touch-pan-y font-weather">
      <PageHeader title="Weather" />
      <p className="text-sm text-text-muted -mt-2">{weather?.location ?? "Woodcote, Guernsey"} · swipe for News</p>

      {isLoading && <LoadingSpinner />}
      {!isLoading && !weather && (
        <p className="text-text-muted">Weather unavailable.</p>
      )}

      {weather && (
        <>
          <WeatherScene icon={weather.icon} isDay={weather.is_day} windSpeed={weather.wind_speed} />

          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-2xl border border-border bg-surface p-4">
              <p className="text-xs text-text-muted">Outside</p>
              <p className="text-3xl font-bold tabular-nums">{weather.temperature}°C</p>
              <p className="text-sm text-text-muted">{weather.condition}</p>
              <p className="text-xs text-text-muted mt-1">
                Feels {weather.feels_like}° · ↑{weather.temp_high}° ↓{weather.temp_low}°
              </p>
            </div>
            <div className="rounded-2xl border border-border bg-surface p-4">
              <p className="text-xs text-text-muted">Wind</p>
              <p className="text-3xl font-bold tabular-nums">{weather.wind_speed}</p>
              <p className="text-sm text-text-muted">km/h {weather.wind_compass}</p>
              <p className="text-xs text-text-muted mt-1">{weather.wind_direction}°</p>
            </div>
          </div>

          <section className="rounded-2xl border border-border bg-surface p-4">
            <h2 className="text-lg font-semibold mb-3">Chance of rain</h2>
            <div className="space-y-2 max-h-64 overflow-y-auto">
              {weather.hourly.map((hour) => (
                <div key={hour.time} className="flex items-center gap-3">
                  <span className="w-12 text-sm tabular-nums text-text-muted">{hour.time}</span>
                  <div className="flex-1 h-2 rounded-full bg-surface-dim overflow-hidden">
                    <div
                      className="h-full rounded-full bg-primary/70"
                      style={{ width: `${Math.min(100, hour.rain_chance)}%` }}
                    />
                  </div>
                  <span className="w-10 text-right text-sm tabular-nums">{hour.rain_chance}%</span>
                </div>
              ))}
            </div>
          </section>

          <section className="rounded-2xl border border-border bg-surface p-4">
            <h2 className="text-lg font-semibold mb-1">Tides</h2>
            <p className="text-xs text-text-muted mb-3">{weather.tide_source}</p>
            {weather.tides.length === 0 ? (
              <p className="text-sm text-text-muted">Tide times unavailable right now.</p>
            ) : (
              <div className="space-y-2">
                {weather.tides.map((tide) => (
                  <div key={`${tide.type}-${tide.time}`} className="flex items-center justify-between py-1">
                    <span className="text-base capitalize">{tide.type} tide</span>
                    <span className="text-base tabular-nums font-semibold">
                      {tide.time} · {tide.height_m.toFixed(2)} m MSL
                    </span>
                  </div>
                ))}
              </div>
            )}
            <p className="text-xs text-text-muted mt-3">{weather.tide_note}</p>
          </section>
        </>
      )}
    </div>
  );
}
