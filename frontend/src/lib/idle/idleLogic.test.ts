import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  DEFAULT_IDLE_TIMEOUT_MS,
  IDLE_TIMEOUT_PRESETS_MS,
  buildPlaylistIds,
  defaultIdleSettings,
  formatIdleTimeout,
  isIdleDue,
  isIdleExitEvent,
  moveItem,
  normalizeIdleSettings,
  noteActivity,
  pauseClock,
  resumeClock,
  startClock,
} from "./idleLogic";
import {
  IDLE_SETTINGS_KEY,
  loadIdleSettings,
  resetIdleSettingsCache,
  saveIdleSettings,
} from "./idleSettings";

describe("idle clock", () => {
  it("is due only after the timeout while running", () => {
    const clock = startClock(1_000, 4_000);
    expect(isIdleDue(clock, 4_999)).toBe(false);
    expect(isIdleDue(clock, 5_000)).toBe(true);
  });

  it("restarts the countdown on activity", () => {
    const started = startClock(0, 4_000);
    const moved = noteActivity(started, 1_500, 4_000);
    expect(isIdleDue(moved, 5_499)).toBe(false);
    expect(isIdleDue(moved, 5_500)).toBe(true);
  });

  it("pauses while hidden and resumes with the time that was left", () => {
    let clock = startClock(0, 10_000);
    clock = pauseClock(clock, 4_000);
    expect(clock.running).toBe(false);
    expect(clock.remainingMs).toBe(6_000);
    expect(isIdleDue(clock, 100_000)).toBe(false);
    clock = resumeClock(clock, 100_000);
    expect(clock.deadline).toBe(106_000);
    expect(isIdleDue(clock, 105_999)).toBe(false);
    expect(isIdleDue(clock, 106_000)).toBe(true);
  });
});

describe("idle playlist and settings", () => {
  it("uses defaults and mix mode", () => {
    expect(DEFAULT_IDLE_TIMEOUT_MS).toBe(30 * 1000);
    expect(IDLE_TIMEOUT_PRESETS_MS).toContain(DEFAULT_IDLE_TIMEOUT_MS);
    expect(formatIdleTimeout(30 * 1000)).toBe("30 sec");
    expect(formatIdleTimeout(4 * 60 * 1000)).toBe("4 min");
    expect(formatIdleTimeout(90 * 1000)).toBe("1 min 30 sec");
    expect(defaultIdleSettings().mode).toBe("mix");
    expect(buildPlaylistIds(["a", "b"], ["c"], "mix")).toEqual(["a", "b", "c"]);
    expect(buildPlaylistIds(["a"], ["c"], "only-mine")).toEqual(["c"]);
  });

  it("normalises settings", () => {
    expect(normalizeIdleSettings({ mode: "nope", timeoutMs: 50 }).mode).toBe("mix");
    expect(normalizeIdleSettings({ timeoutMs: 90_000 }).timeoutMs).toBe(90_000);
    expect(normalizeIdleSettings({ timeoutMs: 500 }).timeoutMs).toBe(DEFAULT_IDLE_TIMEOUT_MS);
    expect(normalizeIdleSettings(null)).toEqual(defaultIdleSettings());
  });

  it("recognises exit events", () => {
    expect(isIdleExitEvent("pointerdown")).toBe(true);
    expect(isIdleExitEvent("keydown")).toBe(true);
    expect(isIdleExitEvent("wheel")).toBe(true);
    expect(isIdleExitEvent("touchstart")).toBe(true);
    expect(isIdleExitEvent("pointermove")).toBe(false);
  });

  it("reorders custom items", () => {
    expect(moveItem(["a", "b", "c"], 1, -1)).toEqual(["b", "a", "c"]);
    expect(moveItem(["a", "b"], 0, -1)).toEqual(["a", "b"]);
  });
});

describe("idle settings storage", () => {
  const storage = new Map<string, string>();

  beforeEach(() => {
    storage.clear();
    resetIdleSettingsCache();
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => {
        storage.set(key, value);
      },
      removeItem: (key: string) => {
        storage.delete(key);
      },
    });
  });

  afterEach(() => {
    resetIdleSettingsCache();
    vi.unstubAllGlobals();
  });

  it("loads and saves settings", () => {
    expect(loadIdleSettings().timeoutMs).toBe(DEFAULT_IDLE_TIMEOUT_MS);
    saveIdleSettings({
      timeoutMs: 60_000,
      mode: "only-mine",
      customOrder: ["idle_1"],
    });
    resetIdleSettingsCache();
    expect(localStorage.getItem(IDLE_SETTINGS_KEY)).toContain("only-mine");
    expect(loadIdleSettings()).toEqual({
      timeoutMs: 60_000,
      mode: "only-mine",
      customOrder: ["idle_1"],
    });
  });
});