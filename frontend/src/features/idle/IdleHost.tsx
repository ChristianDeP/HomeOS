import { useEffect, useState } from "react";
import { DEFAULT_SCENES } from "../../assets/idle/scenes";
import { listUploads } from "../../lib/idle/idleDb";
import {
  buildPlaylistIds,
  isIdleDue,
  isIdleExitEvent,
  noteActivity,
  pauseClock,
  resumeClock,
  startClock,
  type IdleClock,
} from "../../lib/idle/idleLogic";
import { IDLE_SETTINGS_EVENT, loadIdleSettings } from "../../lib/idle/idleSettings";
import IdleScreen, { type IdleSlide } from "./IdleScreen";

const EXIT_MS = 420;

function useIdleSlides(): IdleSlide[] {
  const [slides, setSlides] = useState<IdleSlide[]>([]);

  useEffect(() => {
    let cancelled = false;
    let urls: string[] = [];

    async function refresh() {
      const previous = urls;
      urls = [];
      const settings = loadIdleSettings();
      let uploads: Awaited<ReturnType<typeof listUploads>> = [];
      try {
        uploads = await listUploads();
      } catch {
        uploads = [];
      }
      const byId = new Map(uploads.map((item) => [item.id, item]));
      const custom = new Map<string, string>();
      for (const id of settings.customOrder) {
        const record = byId.get(id);
        if (!record) continue;
        const url = URL.createObjectURL(record.blob);
        urls.push(url);
        custom.set(id, url);
      }
      const defaults = new Map(DEFAULT_SCENES.map((scene) => [scene.id, scene.src]));
      const ids = buildPlaylistIds(
        DEFAULT_SCENES.map((scene) => scene.id),
        settings.customOrder.filter((id) => custom.has(id)),
        settings.mode,
      );
      const next = ids
        .map((id) => ({
          id,
          src: defaults.get(id) ?? custom.get(id) ?? "",
        }))
        .filter((slide) => slide.src.length > 0);
      if (!cancelled) setSlides(next);
      previous.forEach((url) => URL.revokeObjectURL(url));
    }

    const onChange = () => {
      void refresh();
    };
    void refresh();
    window.addEventListener(IDLE_SETTINGS_EVENT, onChange);
    return () => {
      cancelled = true;
      urls.forEach((url) => URL.revokeObjectURL(url));
      window.removeEventListener(IDLE_SETTINGS_EVENT, onChange);
    };
  }, []);

  return slides;
}

export default function IdleHost() {
  const slides = useIdleSlides();
  const [phase, setPhase] = useState<"off" | "on" | "leaving">("off");
  const suspended = phase !== "off";

  useEffect(() => {
    if (suspended) return;
    if (slides.length === 0) return;

    let clock: IdleClock = startClock(Date.now(), loadIdleSettings().timeoutMs);
    let timer = 0;

    const clear = () => window.clearTimeout(timer);

    const schedule = () => {
      clear();
      if (!clock.running) return;
      const wait = Math.max(0, clock.deadline - Date.now());
      timer = window.setTimeout(() => {
        if (isIdleDue(clock, Date.now()) && slides.length > 0) {
          setPhase("on");
        }
      }, wait);
    };

    const onActivity = () => {
      if (document.hidden) return;
      const timeoutMs = loadIdleSettings().timeoutMs;
      clock = noteActivity(clock, Date.now(), timeoutMs);
      schedule();
    };

    const onVisibility = () => {
      if (document.hidden) {
        clock = pauseClock(clock, Date.now());
        clear();
        return;
      }
      clock = resumeClock(clock, Date.now());
      if (isIdleDue(clock, Date.now()) && slides.length > 0) setPhase("on");
      else schedule();
    };

    const onSettings = () => {
      if (document.hidden) {
        clock = {
          running: false,
          deadline: Date.now(),
          remainingMs: loadIdleSettings().timeoutMs,
        };
        clear();
        return;
      }
      clock = startClock(Date.now(), loadIdleSettings().timeoutMs);
      schedule();
    };

    const events = ["pointermove", "pointerdown", "keydown", "wheel", "touchstart"] as const;
    for (const eventName of events) {
      window.addEventListener(eventName, onActivity, { passive: true });
    }
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener(IDLE_SETTINGS_EVENT, onSettings);
    if (document.hidden) clock = pauseClock(clock, Date.now());
    else schedule();

    return () => {
      clear();
      for (const eventName of events) {
        window.removeEventListener(eventName, onActivity);
      }
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener(IDLE_SETTINGS_EVENT, onSettings);
    };
  }, [slides.length, suspended]);

  useEffect(() => {
    if (phase === "off") return;

    const onExit = (event: Event) => {
      const endsIdle =
        isIdleExitEvent(event.type) ||
        event.type === "click" ||
        event.type === "pointerup";
      if (!endsIdle) return;
      event.preventDefault();
      event.stopPropagation();
      if (isIdleExitEvent(event.type)) {
        setPhase((current) => (current === "on" ? "leaving" : current));
      }
    };

    const names = [
      "pointerdown",
      "keydown",
      "wheel",
      "touchstart",
      "pointerup",
      "click",
    ] as const;
    for (const name of names) {
      window.addEventListener(name, onExit, { capture: true, passive: false });
    }
    return () => {
      for (const name of names) {
        window.removeEventListener(name, onExit, { capture: true });
      }
    };
  }, [phase]);

  useEffect(() => {
    if (phase !== "leaving") return;
    const timer = window.setTimeout(() => setPhase("off"), EXIT_MS);
    return () => window.clearTimeout(timer);
  }, [phase]);

  if (phase === "off" || slides.length === 0) return null;

  return <IdleScreen slides={slides} leaving={phase === "leaving"} />;
}