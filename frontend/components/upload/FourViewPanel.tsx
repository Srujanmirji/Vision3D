"use client";

import { useId, useState, type ChangeEvent } from "react";
import { Camera } from "lucide-react";
import { AlertBanner, Button } from "@/components/ui";
import { createViewsJob, formatUserError, type FourViews, type ViewName } from "@/lib/api";

export interface FourViewPanelProps {
  disabled?: boolean;
  onJob: (jobId: string) => void;
}

const SLOTS: readonly { view: ViewName; label: string; hint: string }[] = [
  { view: "front", label: "Front", hint: "Required. Straight on, at the object's middle height." },
  { view: "left", label: "Left", hint: "Move a quarter turn to your left; you see the object's right side." },
  { view: "back", label: "Back", hint: "Directly behind." },
  { view: "right", label: "Right", hint: "A quarter turn to your right from the front." },
];
const ACCEPTED = "image/jpeg,image/png,image/webp";

export function FourViewPanel({ disabled = false, onJob }: FourViewPanelProps) {
  const baseId = useId();
  const [views, setViews] = useState<FourViews>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const count = Object.keys(views).length;
  const ready = Boolean(views.front) && count >= 2;

  function choose(view: ViewName, event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    setError(null);
    setViews((current) => {
      const next = { ...current };
      if (file) next[view] = file;
      else delete next[view];
      return next;
    });
  }

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      const job = await createViewsJob(views);
      onJob(job.job_id);
      setViews({});
    } catch (failure) {
      setError(formatUserError(failure).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-2 border-t border-border-subtle/60 pt-3">
      <p className="text-xs font-semibold text-ink-primary">Four photos: front, left, back and right</p>
      <p className="text-xs leading-relaxed text-ink-secondary">
        Every side you photograph is coloured from your photo instead of being guessed. Keep the same height and
        distance, turn a quarter between shots, and use a plain background. The top and bottom are still estimated.
      </p>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {SLOTS.map(({ view, label, hint }) => (
          <div key={view} className="flex flex-col gap-1">
            <label htmlFor={`${baseId}-${view}`} className="text-xs font-medium text-ink-primary">
              {label} photo{view === "front" ? " (required)" : ""}
            </label>
            <input
              id={`${baseId}-${view}`}
              type="file"
              accept={ACCEPTED}
              onChange={(event) => choose(view, event)}
              disabled={disabled || busy}
              aria-describedby={`${baseId}-${view}-hint`}
              className="min-h-[44px] text-xs text-ink-secondary file:mr-3 file:min-h-[44px] file:rounded-[10px] file:border file:border-border-subtle file:bg-raised file:px-3 file:text-xs file:font-medium file:text-ink-primary"
            />
            <p id={`${baseId}-${view}-hint`} className="text-[11px] text-ink-muted">
              {hint}
            </p>
          </div>
        ))}
      </div>
      {count > 0 && !ready ? (
        <p className="text-xs text-red-300">Add the front photo and at least one more side.</p>
      ) : null}
      <Button
        size="lg"
        variant="secondary"
        onClick={() => void submit()}
        disabled={disabled || busy || !ready}
        loading={busy}
      >
        <Camera aria-hidden="true" className="size-4" />
        {busy ? "Uploading photos…" : count ? `Build from ${count} photo${count === 1 ? "" : "s"}` : "Build from photos"}
      </Button>
      {error ? <AlertBanner tone="error">{error}</AlertBanner> : null}
    </div>
  );
}
