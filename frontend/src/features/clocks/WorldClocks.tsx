import { WORLD_CLOCKS, formatTimeInZone } from "../../lib/time";

export default function WorldClocks({ now }: { now: Date }) {
  return (
    <div
      className="grid grid-cols-4 gap-x-2 w-full sm:w-[22rem] shrink-0"
      role="group"
      aria-label="World clocks"
    >
      {WORLD_CLOCKS.map((clock) => {
        const time = formatTimeInZone(now, clock.timeZone);
        return (
          <div key={clock.timeZone} className="text-center min-w-0" title={clock.timeZone}>
            <div className="text-[10px] sm:text-xs text-text-muted leading-tight">
              {clock.label}
            </div>
            <div
              className="text-sm sm:text-base font-semibold tabular-nums text-text"
              aria-label={`${clock.label} ${time}`}
            >
              {time}
            </div>
          </div>
        );
      })}
    </div>
  );
}
