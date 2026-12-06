import { useEffect, useState } from "react";
import { Card } from "../../components";
import { useCalendarDate } from "../../hooks/useCalendar";
import { londonDateKey } from "../../lib/time";
import ScheduleEventList from "../calendar/ScheduleEventList";

export default function ScheduleCard() {
  const [today, setToday] = useState(() => londonDateKey());

  useEffect(() => {
    const interval = setInterval(() => setToday(londonDateKey()), 60_000);
    return () => clearInterval(interval);
  }, []);

  const { data } = useCalendarDate(today);
  const events = data?.events ?? [];

  return (
    <div className="h-full min-h-[11rem]">
      <Card title="Schedule">
        {events.length === 0 ? (
          <p className="text-sm text-text-muted">Nothing on the schedule today</p>
        ) : (
          <ScheduleEventList events={events} />
        )}
      </Card>
    </div>
  );
}
