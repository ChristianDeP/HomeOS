import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { Card, Button } from "../../components";
import { TAP_SPRING } from "../../constants";
import { clearUploads, deleteUpload, listUploads, putUpload, type IdleUpload } from "../../lib/idle/idleDb";
import {
  defaultIdleSettings,
  isAcceptedUpload,
  moveItem,
  removeItem,
  newIdleUploadId,
  type IdleMode,
} from "../../lib/idle/idleLogic";
import { loadIdleSettings, resetIdleSettings, saveIdleSettings } from "../../lib/idle/idleSettings";

const PRESETS = [1, 2, 4, 10, 30];

export default function IdleSettings() {
  const [timeoutMinutes, setTimeoutMinutes] = useState(4);
  const [mode, setMode] = useState<IdleMode>("mix");
  const [order, setOrder] = useState<string[]>([]);
  const [uploads, setUploads] = useState<IdleUpload[]>([]);
  const [previewUrls, setPreviewUrls] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const settings = loadIdleSettings();
    setTimeoutMinutes(Math.max(1, Math.round(settings.timeoutMs / 60000)));
    setMode(settings.mode);
    setOrder(settings.customOrder);
  }, []);

  useEffect(() => {
    let cancelled = false;
    const urls: string[] = [];
    void listUploads()
      .then((records) => {
        if (cancelled) return;
        const next: Record<string, string> = {};
        for (const record of records) {
          const url = URL.createObjectURL(record.blob);
          urls.push(url);
          next[record.id] = url;
        }
        setUploads(records);
        setPreviewUrls(next);
      })
      .catch(() => {
        if (!cancelled) setNotice("This browser could not open the image store.");
      });
    return () => {
      cancelled = true;
      urls.forEach((url) => URL.revokeObjectURL(url));
    };
  }, [order.join("|")]);

  function persist(next: { timeoutMinutes?: number; mode?: IdleMode; order?: string[] }) {
    const minutes = next.timeoutMinutes ?? timeoutMinutes;
    const nextMode = next.mode ?? mode;
    const nextOrder = next.order ?? order;
    saveIdleSettings({
      timeoutMs: minutes * 60 * 1000,
      mode: nextMode,
      customOrder: nextOrder,
    });
    setTimeoutMinutes(minutes);
    setMode(nextMode);
    setOrder(nextOrder);
  }

  async function onUpload(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) return;
    const added: string[] = [];
    for (const file of Array.from(fileList)) {
      if (!isAcceptedUpload(file.type)) {
        setNotice("Use a JPG, PNG or WebP image.");
        continue;
      }
      const id = newIdleUploadId();
      await putUpload({
        id,
        name: file.name,
        type: file.type,
        blob: file,
        createdAt: new Date().toISOString(),
      });
      added.push(id);
    }
    if (added.length > 0) {
      persist({ order: [...order, ...added] });
      setNotice("");
    }
  }

  async function onRemove(id: string) {
    await deleteUpload(id);
    persist({ order: removeItem(order, id) });
  }

  async function onReset() {
    await clearUploads();
    const fresh = resetIdleSettings();
    setTimeoutMinutes(Math.round(fresh.timeoutMs / 60000));
    setMode(fresh.mode);
    setOrder(fresh.customOrder);
    setNotice("");
  }

  const known = new Map(uploads.map((item) => [item.id, item]));

  return (
    <Card title="Idle screen">
      <p className="text-sm text-text-muted mb-4 font-weather leading-relaxed">
        After you stop touching the display, a full-screen nature scene takes over with no
        chrome. Tap, press a key or scroll to return. The timer pauses when the app is hidden.
        Default wait is {defaultIdleSettings().timeoutMs / 60000} minutes; scenes change every 5
        minutes. Image credits:{" "}
        <a href="/idle/CREDITS.md" className="text-primary underline-offset-2 hover:underline">
          bundled scenes
        </a>
        .
      </p>

      <p className="text-sm font-medium text-text-muted mb-2">Wait before the idle screen</p>
      <div className="flex flex-wrap gap-2 mb-4" role="group" aria-label="Timeout">
        {PRESETS.map((minutes) => {
          const selected = timeoutMinutes === minutes;
          return (
            <motion.button
              key={minutes}
              type="button"
              whileTap={{ scale: 0.92 }}
              transition={TAP_SPRING}
              onClick={() => persist({ timeoutMinutes: minutes })}
              className={`min-h-[44px] px-4 rounded-xl border text-sm font-medium ${
                selected
                  ? "border-primary bg-primary text-white"
                  : "border-border text-text-muted"
              }`}
            >
              {minutes} min
            </motion.button>
          );
        })}
      </div>

      <fieldset className="mb-4 space-y-2 border-0 p-0">
        <legend className="text-sm font-medium text-text-muted mb-2">Your photos</legend>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="radio"
            name="idle-mode"
            checked={mode === "mix"}
            onChange={() => persist({ mode: "mix" })}
          />
          Mix with the built-in scenes
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="radio"
            name="idle-mode"
            checked={mode === "only-mine"}
            onChange={() => persist({ mode: "only-mine" })}
          />
          Use only my images
        </label>
      </fieldset>

      <label className="mb-4 flex min-h-[48px] w-full cursor-pointer items-center justify-center rounded-xl border border-border bg-accent-pale px-6 text-base font-semibold text-primary">
        Add photos
        <input
          type="file"
          accept="image/jpeg,image/png,image/webp"
          multiple
          className="sr-only"
          onChange={(event) => {
            void onUpload(event.target.files);
            event.target.value = "";
          }}
        />
      </label>

      {mode === "only-mine" && order.length === 0 ? (
        <p className="text-sm text-text-muted mb-3">
          Add at least one photo to use only your images. Until then the idle screen stays off.
        </p>
      ) : null}

      {order.length > 0 ? (
        <ul className="space-y-3 mb-4">
          {order.map((id, index) => {
            const record = known.get(id);
            return (
              <li
                key={id}
                className="flex items-center gap-3 rounded-xl border border-border bg-surface-dim p-2"
              >
                {previewUrls[id] ? (
                  <img
                    src={previewUrls[id]}
                    alt=""
                    className="w-16 h-12 object-cover rounded-lg shrink-0"
                  />
                ) : (
                  <span className="w-16 h-12 rounded-lg bg-border shrink-0" />
                )}
                <span className="text-sm flex-1 min-w-0 truncate">{record?.name ?? "Photo"}</span>
                <div className="flex flex-col gap-1 shrink-0">
                  <button
                    type="button"
                    className="text-xs text-primary min-h-[36px] px-2"
                    onClick={() => persist({ order: moveItem(order, index, -1) })}
                    disabled={index === 0}
                  >
                    Up
                  </button>
                  <button
                    type="button"
                    className="text-xs text-primary min-h-[36px] px-2"
                    onClick={() => persist({ order: moveItem(order, index, 1) })}
                    disabled={index === order.length - 1}
                  >
                    Down
                  </button>
                  <button
                    type="button"
                    className="text-xs text-danger min-h-[36px] px-2"
                    onClick={() => void onRemove(id)}
                  >
                    Remove
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}

      {notice ? <p className="text-sm text-danger mb-3">{notice}</p> : null}

      <Button variant="secondary" fullWidth onClick={() => void onReset()}>
        Reset to defaults
      </Button>
    </Card>
  );
}