/** Pure idle-timer and playlist rules. No DOM. */

export const DEFAULT_IDLE_TIMEOUT_MS = 30 * 1000;
export const SCENE_DURATION_MS = 5 * 60 * 1000;
export const MIN_IDLE_TIMEOUT_MS = 1000;
export const MAX_IDLE_TIMEOUT_MS = 60 * 60 * 1000;
export const SCENE_DURATION_OVERRIDE_KEY = "woodcote:idle-scene-ms";

export function sceneDurationMs(): number {
  if (typeof localStorage === "undefined") return SCENE_DURATION_MS;
  const raw = localStorage.getItem(SCENE_DURATION_OVERRIDE_KEY);
  if (!raw) return SCENE_DURATION_MS;
  const value = Number(raw);
  if (!Number.isFinite(value) || value < 1000) return SCENE_DURATION_MS;
  return Math.round(value);
}

export type IdleMode = "mix" | "only-mine";

export type IdleSettings = {
  timeoutMs: number;
  mode: IdleMode;
  customOrder: string[];
};

export type IdleClock = {
  running: boolean;
  deadline: number;
  remainingMs: number;
};

export function defaultIdleSettings(): IdleSettings {
  return {
    timeoutMs: DEFAULT_IDLE_TIMEOUT_MS,
    mode: "mix",
    customOrder: [],
  };
}

export function normalizeIdleSettings(raw: unknown): IdleSettings {
  const base = defaultIdleSettings();
  if (!raw || typeof raw !== "object") return base;
  const value = raw as Partial<IdleSettings>;
  const timeoutMs =
    typeof value.timeoutMs === "number" &&
    Number.isFinite(value.timeoutMs) &&
    value.timeoutMs >= MIN_IDLE_TIMEOUT_MS &&
    value.timeoutMs <= MAX_IDLE_TIMEOUT_MS
      ? Math.round(value.timeoutMs)
      : base.timeoutMs;
  const mode: IdleMode = value.mode === "only-mine" ? "only-mine" : "mix";
  const customOrder = Array.isArray(value.customOrder)
    ? value.customOrder.filter((id): id is string => typeof id === "string" && id.length > 0)
    : [];
  return { timeoutMs, mode, customOrder };
}

/** Wait choices offered in settings, in milliseconds. */
export const IDLE_TIMEOUT_PRESETS_MS = [
  30 * 1000,
  60 * 1000,
  2 * 60 * 1000,
  4 * 60 * 1000,
  10 * 60 * 1000,
  30 * 60 * 1000,
] as const;

/** Short label for a wait, e.g. "30 sec", "4 min", "1 min 30 sec". */
export function formatIdleTimeout(timeoutMs: number): string {
  const totalSeconds = Math.max(1, Math.round(timeoutMs / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  if (minutes === 0) return `${seconds} sec`;
  if (seconds === 0) return `${minutes} min`;
  return `${minutes} min ${seconds} sec`;
}

export function startClock(now: number, timeoutMs: number): IdleClock {
  return {
    running: true,
    deadline: now + timeoutMs,
    remainingMs: timeoutMs,
  };
}

export function noteActivity(clock: IdleClock, now: number, timeoutMs: number): IdleClock {
  if (!clock.running) return clock;
  return startClock(now, timeoutMs);
}

export function pauseClock(clock: IdleClock, now: number): IdleClock {
  if (!clock.running) return clock;
  const remainingMs = Math.max(0, clock.deadline - now);
  return { running: false, deadline: now, remainingMs };
}

export function resumeClock(clock: IdleClock, now: number): IdleClock {
  if (clock.running) return clock;
  return {
    running: true,
    deadline: now + clock.remainingMs,
    remainingMs: clock.remainingMs,
  };
}

export function isIdleDue(clock: IdleClock, now: number): boolean {
  return clock.running && now >= clock.deadline;
}

export function nextSceneIndex(current: number, length: number): number {
  if (length <= 0) return 0;
  return (current + 1) % length;
}

export function buildPlaylistIds(
  defaultIds: string[],
  customOrder: string[],
  mode: IdleMode,
): string[] {
  if (mode === "only-mine") return customOrder.slice();
  return [...defaultIds, ...customOrder];
}

export function moveItem(ids: string[], index: number, direction: -1 | 1): string[] {
  const next = index + direction;
  if (index < 0 || index >= ids.length || next < 0 || next >= ids.length) {
    return ids;
  }
  const copy = ids.slice();
  const [item] = copy.splice(index, 1);
  if (item === undefined) return ids;
  copy.splice(next, 0, item);
  return copy;
}

export function removeItem(ids: string[], id: string): string[] {
  return ids.filter((item) => item !== id);
}

export function isIdleExitEvent(type: string): boolean {
  return (
    type === "pointerdown" ||
    type === "keydown" ||
    type === "wheel" ||
    type === "touchstart"
  );
}

export const ACCEPTED_UPLOAD_TYPES = ["image/jpeg", "image/png", "image/webp"] as const;

export function isAcceptedUpload(type: string): boolean {
  return (ACCEPTED_UPLOAD_TYPES as readonly string[]).includes(type);
}

export function newIdleUploadId(): string {
  return `idle_${crypto.randomUUID()}`;
}