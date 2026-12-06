import type { ScheduleEvent } from "../../types";

export default function ScheduleEventList({ events }: { events: ScheduleEvent[] }) {
  return (
    <div className="space-y-2 mb-3">
      {events.map((event) => (
        <a
          key={event.id}
          href={event.source_url}
          target="_blank"
          rel="noopener noreferrer"
          className="block rounded-lg px-1 py-1.5 active:bg-surface-dim"
        >
          <div className="flex items-baseline gap-2">
            {event.time && (
              <span className="text-sm font-semibold tabular-nums text-text shrink-0">
                {event.time}
              </span>
            )}
            <span className="text-sm text-primary">{event.title}</span>
          </div>
          {event.location && (
            <p className="text-xs text-text-muted mt-0.5">{event.location}</p>
          )}
        </a>
      ))}
    </div>
  );
}
