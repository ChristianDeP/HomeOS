import { formatUkTime } from "../../lib/time";

export default function UkClock({ now }: { now: Date }) {
  const time = formatUkTime(now);
  return (
    <div className="text-right shrink-0 font-clock" title="Europe/London" aria-label={`UK ${time}`}>
      <div className="text-[10px] sm:text-xs text-text-muted leading-tight tracking-wide uppercase">UK</div>
      <div className="text-xl sm:text-2xl font-semibold tabular-nums text-text">{time}</div>
    </div>
  );
}
