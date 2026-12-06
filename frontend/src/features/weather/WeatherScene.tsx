import "./weatherVisuals.css";

export default function WeatherScene({
  icon,
  isDay,
  windSpeed,
}: {
  icon: string;
  isDay: boolean;
  windSpeed: number;
}) {
  const windy = windSpeed >= 25;
  const sunny = icon === "sunny" || icon === "partly-cloudy";
  const cloudy = icon === "cloudy" || icon === "partly-cloudy" || icon === "rainy" || icon === "stormy";

  let stage = "wx-cloudy";
  if (!isDay) stage = "wx-night";
  else if (windy && !["rainy", "stormy", "snowy"].includes(icon)) stage = "wx-windy";
  else if (icon === "sunny") stage = "wx-sunny";
  else if (icon === "partly-cloudy") stage = "wx-partly";
  else if (icon === "rainy" || icon === "stormy") stage = "wx-rainy";

  return (
    <div className={`wx-stage ${stage}`} aria-hidden>
      {isDay && sunny && <div className="wx-sun" />}
      {cloudy && (
        <>
          <div className="wx-cloud wx-cloud-a" />
          <div className="wx-cloud wx-cloud-b" />
        </>
      )}
      {windy && (
        <>
          <div className="wx-wind-line wx-wind-1" />
          <div className="wx-wind-line wx-wind-2" />
          <div className="wx-wind-line wx-wind-3" />
        </>
      )}
    </div>
  );
}
