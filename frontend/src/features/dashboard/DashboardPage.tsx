import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";
import { PullToRefresh } from "../../components";
import WeatherCard from "./WeatherCard";
import NewsHeadlinesCard from "./NewsHeadlinesCard";
import ScheduleCard from "./ScheduleCard";
import CalendarWidget from "../calendar/CalendarWidget";
import CalendarModal from "../calendar/CalendarModal";
import WorldClocksBar from "../clocks/WorldClocksBar";
import BinCollectionCard from "./BinCollectionCard";
import TasksCard from "./TasksCard";
import NotesCard from "./NotesCard";
import BirthdayCard from "../calendar/BirthdayCard";

export default function DashboardPage() {
  const queryClient = useQueryClient();
  const [calendarOpen, setCalendarOpen] = useState(false);
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const interval = setInterval(() => setNow(new Date()), 1_000);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    const interval = setInterval(() => {
      queryClient.invalidateQueries({ queryKey: ["tasks"] });
      queryClient.invalidateQueries({ queryKey: ["notes"] });
      queryClient.invalidateQueries({ queryKey: ["birthdays"] });
      queryClient.invalidateQueries({ queryKey: ["bins"] });
      queryClient.invalidateQueries({ queryKey: ["calendar"] });
      queryClient.invalidateQueries({ queryKey: ["news"] });
      queryClient.invalidateQueries({ queryKey: ["weather"] });
    }, 5 * 60 * 1000);
    return () => clearInterval(interval);
  }, [queryClient]);

  const handleRefresh = useCallback(async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["weather"] }),
      queryClient.invalidateQueries({ queryKey: ["news"] }),
      queryClient.invalidateQueries({ queryKey: ["tasks"] }),
      queryClient.invalidateQueries({ queryKey: ["notes"] }),
      queryClient.invalidateQueries({ queryKey: ["birthdays"] }),
      queryClient.invalidateQueries({ queryKey: ["bins"] }),
      queryClient.invalidateQueries({ queryKey: ["calendar"] }),
    ]);
  }, [queryClient]);

  return (
    <PullToRefresh onRefresh={handleRefresh}>
      <div className="space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <WeatherCard />
          <NewsHeadlinesCard />
          <ScheduleCard />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <CalendarWidget onExpand={() => setCalendarOpen(true)} />
          <WorldClocksBar now={now} />
        </div>
        <BinCollectionCard />
        <BirthdayCard />
        <TasksCard />
        <NotesCard />
      </div>

      <CalendarModal
        open={calendarOpen}
        onClose={() => setCalendarOpen(false)}
      />
    </PullToRefresh>
  );
}