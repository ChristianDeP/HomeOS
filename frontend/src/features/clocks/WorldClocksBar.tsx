import { WORLD_CLOCK_ZONES, formatZoneTime } from "../../lib/time";

export default function WorldClocksBar({ now }: { now: Date }) {
  return (
    <div className="rounded-2xl border border-border bg-surface p-4 shadow-sm h-full">
      <h3 className="font-clock text-lg font-semibold mb-3 text-text">World clocks</h3>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {WORLD_CLOCK_ZONES.map((clock) => (
          <div
            key={clock.zone}
            className="text-center rounded-xl bg-surface-dim border border-divider px-2 py-3"
            title={clock.zone}
          >
            <p className="text-xs text-text-muted leading-tight mb-1">{clock.label}</p>
            <p className="font-clock text-xl sm:text-2xl font-semibold tabular-nums text-text">
              {formatZoneTime(now, clock.zone)}
            </p>
          </div>
        ))}
      </div>
    </div>
  );
}