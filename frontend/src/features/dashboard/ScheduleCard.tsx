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
  if (events.length === 0) {
    return null;
  }

  return (
    <Card title="Schedule">
      <ScheduleEventList events={events} />
    </Card>
  );
}
