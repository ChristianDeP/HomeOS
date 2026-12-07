import {
  defaultIdleSettings,
  normalizeIdleSettings,
  type IdleSettings,
} from "./idleLogic";

export const IDLE_SETTINGS_KEY = "woodcote:idle-settings";
export const IDLE_SETTINGS_EVENT = "woodcote-idle-settings";

let cachedRaw: string | null | undefined;
let cachedSettings: IdleSettings = defaultIdleSettings();

function readRaw(): string | null {
  if (typeof localStorage === "undefined") return null;
  return localStorage.getItem(IDLE_SETTINGS_KEY);
}

export function loadIdleSettings(): IdleSettings {
  const raw = readRaw();
  if (raw === cachedRaw) return cachedSettings;
  cachedRaw = raw;
  if (!raw) {
    cachedSettings = defaultIdleSettings();
    return cachedSettings;
  }
  try {
    cachedSettings = normalizeIdleSettings(JSON.parse(raw));
  } catch {
    cachedSettings = defaultIdleSettings();
  }
  return cachedSettings;
}

export function saveIdleSettings(next: IdleSettings): IdleSettings {
  const normalized = normalizeIdleSettings(next);
  const raw = JSON.stringify(normalized);
  cachedRaw = raw;
  cachedSettings = normalized;
  if (typeof localStorage !== "undefined") {
    localStorage.setItem(IDLE_SETTINGS_KEY, raw);
  }
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(IDLE_SETTINGS_EVENT));
  }
  return normalized;
}

export function resetIdleSettings(): IdleSettings {
  return saveIdleSettings(defaultIdleSettings());
}

export function resetIdleSettingsCache(): void {
  cachedRaw = undefined;
  cachedSettings = defaultIdleSettings();
}