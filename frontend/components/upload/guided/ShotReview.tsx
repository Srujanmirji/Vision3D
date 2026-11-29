"use client";

import { useEffect, useRef, useState } from "react";
import { AlertBanner, Button } from "@/components/ui";
import { formatUserError, previewForeground, type ForegroundPreview } from "@/lib/api";

interface Props {
  file: File;
  label: string;
  canPreview: boolean;
  onRetake: () => void;
  onAccept: (preview: ForegroundPreview | null) => void;
}

export function ShotReview({ file, label, canPreview, onRetake, onAccept }: Props) {
  const [raw, setRaw] = useState("");
  const [result, setResult] = useState<ForegroundPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const review = useRef<HTMLElement>(null);

  useEffect(() => {
    const url = URL.createObjectURL(file);
    setRaw(url);
    review.current?.focus();
    return () => URL.revokeObjectURL(url);
  }, [file]);

  useEffect(() => {
    if (!canPreview) return;
    const controller = new AbortController();
    void Promise.resolve().then(async () => {
      if (controller.signal.aborted) return;
      try {
        const preview = await previewForeground(file, controller.signal);
        if (!controller.signal.aborted) setResult(preview);
      } catch (failure) {
        if (!controller.signal.aborted) setError(formatUserError(failure).message);
      }
    });
    return () => controller.abort();
  }, [attempt, canPreview, file]);

  const pending = canPreview && !result && !error;
  const src = result ? `data:image/png;base64,${result.cutout_png}` : raw;

  return (
    <section ref={review} tabIndex={-1} className="space-y-3" aria-label={`Review ${label.toLowerCase()} photo`}>
      <div className="rounded-xl border border-border-subtle bg-raised p-2">
        {src && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={src} alt={`${label} ${result ? "cut-out" : "photo"}`} className="mx-auto max-h-72 w-full object-contain" />
        )}
      </div>
      <p className="text-sm text-ink-secondary">
        {result ? "Check that the cut-out keeps the whole object and removes any hands or background. The final cut-out may differ slightly."
          : canPreview ? "Check that the whole object is visible and your hands are out of the frame."
          : "Cut-out preview is unavailable on this server. Check the original photo for hands, glare, and cropped edges."}
      </p>
      {pending && <p role="status" className="text-xs text-ink-secondary">Preparing the cut-out…</p>}
      {error && <AlertBanner tone="error">Couldn’t preview the cut-out. {error}</AlertBanner>}
      <div className="flex flex-wrap gap-2">
        <Button size="lg" variant="primary" disabled={pending} onClick={() => onAccept(result)}>Use photo</Button>
        <Button size="lg" onClick={onRetake}>Retake</Button>
        {error && <Button size="lg" onClick={() => { setError(null); setAttempt(attempt + 1); }}>Retry cut-out</Button>}
      </div>
    </section>
  );
}
