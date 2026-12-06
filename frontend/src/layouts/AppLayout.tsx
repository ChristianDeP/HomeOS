import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import { usePrayerTimes } from "../hooks/usePrayerTimes";
import {
  HomeIcon,
  CheckCircleIcon,
  CloudSunIcon,
  NewspaperIcon,
  NotepadIcon,
  SettingsIcon,
} from "../components";
import { TAP_SPRING } from "../constants";
import { formatLondonDate } from "../lib/time";
import UkClock from "../features/clocks/UkClock";

const navItems = [
  { to: "/", label: "Dashboard", icon: HomeIcon },
  { to: "/tasks", label: "Tasks", icon: CheckCircleIcon },
  { to: "/weather", label: "Weather", icon: CloudSunIcon },
  { to: "/news", label: "News", icon: NewspaperIcon },
  { to: "/notes", label: "Notes", icon: NotepadIcon },
  { to: "/settings", label: "Settings", icon: SettingsIcon },
];

export default function AppLayout() {
  const location = useLocation();
  const [now, setNow] = useState(new Date());
  const { data: prayerData } = usePrayerTimes();

  useEffect(() => {
    const interval = setInterval(() => setNow(new Date()), 1_000);
    return () => clearInterval(interval);
  }, []);

  return (
    <div className="flex flex-col h-dvh bg-background text-text transition-colors">
      <header className="px-4 py-3 shrink-0 border-b border-border">
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <span className="text-lg font-bold text-text">HomeOS</span>
            <div className="text-xs sm:text-sm text-text-muted truncate">
              {prayerData?.hijri_date && <span>{prayerData.hijri_date}</span>}
              {prayerData?.hijri_date && <span> | </span>}
              <span>{formatLondonDate(now)}</span>
            </div>
          </div>
          <UkClock now={now} />
        </div>
      </header>

      <main className="flex-1 overflow-y-auto p-4">
        <AnimatePresence mode="wait">
          <motion.div
            key={location.pathname}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.15 }}
          >
            <Outlet />
          </motion.div>
        </AnimatePresence>
      </main>

      <div className="shrink-0 px-1 pb-1 pt-1">
        <nav className="flex rounded-2xl bg-nav px-1 py-1 shadow-lg">
          {navItems.map((item) => (
            <motion.div
              key={item.to}
              whileTap={{ scale: 0.8 }}
              transition={TAP_SPRING}
              className="flex-1"
            >
              <NavLink
                to={item.to}
                end={item.to === "/"}
                className={({ isActive }) =>
                  `flex flex-col items-center gap-0.5 sm:gap-1 py-2 sm:py-3 text-[10px] sm:text-xs transition-colors rounded-xl mx-0.5 ${
                    isActive
                      ? "text-primary font-semibold"
                      : "text-surface/60"
                  }`
                }
              >
                <item.icon size={20} />
                <span>{item.label}</span>
              </NavLink>
            </motion.div>
          ))}
        </nav>
      </div>
    </div>
  );
}
