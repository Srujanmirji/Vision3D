"use client";

import { useState } from "react";
import { Camera, Smartphone } from "lucide-react";
import { AlertBanner, Button } from "@/components/ui";
import { createViewsJob, formatUserError, type FourViews } from "@/lib/api";
import { askToNotify } from "@/lib/notify";
import { FourViewPicker } from "./FourViewPicker";
import { PhoneCaptureDialog } from "./PhoneCaptureDialog";

export interface FourViewPanelProps {
  disabled?: boolean;
  onJob: (jobId: string) => void;
}

export function FourViewPanel({ disabled = false, onJob }: FourViewPanelProps) {
  const [views, setViews] = useState<FourViews>({});
  const [busy, setBusy] = useState(false);
  const [phoneOpen, setPhoneOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const count = Object.keys(views).length;
  const ready = Boolean(views.front) && count >= 2;

  async function submit() {
    askToNotify();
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
    <div className="mt-3 flex flex-col gap-4">
      <p className="text-xs leading-relaxed text-ink-secondary">
        Each side you photograph is coloured from your photo instead of being guessed. Keep the same height and
        distance, turn a quarter between shots, and use a plain background. Takes about 5–10 minutes.
      </p>
      <FourViewPicker
        value={views}
        onChange={(next) => {
          setError(null);
          setViews(next);
        }}
        disabled={disabled || busy}
      />
      {count > 0 && !ready ? (
        <p className="text-xs text-red-300">Add the front photo and at least one more side.</p>
      ) : null}
      <div className="grid grid-cols-1 gap-2">
        <Button size="lg" variant="primary" onClick={() => void submit()} disabled={disabled || busy || !ready} loading={busy}>
          <Camera aria-hidden="true" className="size-4" />
          {busy ? "Uploading photos…" : count ? `Build from ${count} photo${count === 1 ? "" : "s"}` : "Build from photos"}
        </Button>
        <Button size="lg" variant="secondary" onClick={() => setPhoneOpen(true)} disabled={disabled || busy}>
          <Smartphone aria-hidden="true" className="size-4" />
          Use phone
        </Button>
      </div>
      {error ? <AlertBanner tone="error">{error}</AlertBanner> : null}
      <PhoneCaptureDialog
        open={phoneOpen}
        onClose={() => setPhoneOpen(false)}
        onJob={(jobId) => {
          setPhoneOpen(false);
          onJob(jobId);
        }}
        views
      />
    </div>
  );
}
