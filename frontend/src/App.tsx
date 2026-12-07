import { BrowserRouter, Routes, Route } from "react-router-dom";
import AppLayout from "./layouts/AppLayout";
import DashboardPage from "./features/dashboard/DashboardPage";
import TasksPage from "./features/tasks/TasksPage";
import WeatherPage from "./features/weather/WeatherPage";
import NewsPage from "./features/news/NewsPage";
import NotesPage from "./features/notes/NotesPage";
import SettingsPage from "./features/settings/SettingsPage";
import IdleHost from "./features/idle/IdleHost";

export default function App() {
  return (
    <BrowserRouter>
      <IdleHost />
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<DashboardPage />} />
          <Route path="tasks" element={<TasksPage />} />
          <Route path="weather" element={<WeatherPage />} />
          <Route path="news" element={<NewsPage />} />
          <Route path="notes" element={<NotesPage />} />
          <Route path="settings" element={<SettingsPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
