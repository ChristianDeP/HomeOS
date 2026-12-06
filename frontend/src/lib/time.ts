/** Home time zone. Dates on the wall use this zone, not the browser zone. */
export const HOME_TIME_ZONE = "Europe/London";

export interface LondonDate {
  year: number;
  /** Month index, 0–11, matching the calendar widgets. */
  month: number;
  day: number;
}

function part(parts: Intl.DateTimeFormatPart[], type: Intl.DateTimeFormatPartTypes): string {
  return parts.find((item) => item.type === type)?.value ?? "";
}

export function londonToday(now: Date = new Date()): LondonDate {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: HOME_TIME_ZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(now);
  return {
    year: Number(part(parts, "year")),
    month: Number(part(parts, "month")) - 1,
    day: Number(part(parts, "day")),
  };
}

export function londonDateKey(now: Date = new Date()): string {
  const today = londonToday(now);
  const month = String(today.month + 1).padStart(2, "0");
  const day = String(today.day).padStart(2, "0");
  return `${today.year}-${month}-${day}`;
}

export function formatLondonDate(now: Date): string {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: HOME_TIME_ZONE,
    weekday: "long",
    day: "numeric",
    month: "long",
  }).format(now);
}

export function formatUkTime(now: Date): string {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: HOME_TIME_ZONE,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(now);
}
