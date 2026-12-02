"use client";

import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { Camera, Film, ScanLine, Smartphone } from "lucide-react";
import { AlertBanner, Button, CopperSwitch, Dialog } from "@/components/ui";
import { createViewsJob, formatUserError, hasShapePhotos, previewForeground, type FourViews, type ViewName } from "@/lib/api";
import { askToNotify } from "@/lib/notify";
import { extractWalkaroundKeyframes } from "@/lib/videoFrames";
import { FourViewPicker, VIEW_SLOTS } from "./FourViewPicker";
import { PhoneCaptureDialog } from "./PhoneCaptureDialog";

export interface FourViewPanelProps {
  disabled?: boolean;
  foregroundPreview?: boolean;
  detailViews?: boolean;
  initialViews?: FourViews;
  onJob: (jobId: string) => void;
}

type PreviewResult = { png: string } | { error: string };

function CutoutPreview({ views, onClose }: { views: FourViews; onClose: () => void }) {
  const [results, setResults] = useState<Partial<Record<ViewName, PreviewResult>>>({});

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      // The endpoint processes one preview at a time.
      for (const { view } of VIEW_SLOTS) {
        if (controller.signal.aborted) return;
        const photo = views[view];
        if (!photo) continue;
        let result: PreviewResult;
        try {
          result = { png: (await previewForeground(photo, controller.signal)).cutout_png };
        } catch (failure) {
          result = { error: formatUserError(failure).message };
        }
        if (!controller.signal.aborted) setResults((previous) => ({ ...previous, [view]: result }));
      }
    }
    // Let any React development-mode effect cleanup run before starting a request.
    void Promise.resolve().then(load);
    return () => controller.abort();
  }, [views]);

  return (
    <Dialog
      open
      onClose={onClose}
      title="Preview cut-outs"
      description="Check for hands, background fragments or missing details. The final cut-out may differ slightly."
    >
      <ul className="grid grid-cols-2 gap-3" aria-label="Background removal previews">
        {VIEW_SLOTS.filter(({ view }) => views[view]).map(({ view, label }) => {
          const result = results[view];
          return (
            <li key={view} className="min-w-0">
              <p className="mb-1.5 text-xs font-medium text-ink-primary">{label}</p>
              <div className="flex aspect-square items-center justify-center rounded-xl border border-border-subtle bg-raised p-2 text-center">
                {result && "png" in result ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={`data:image/png;base64,${result.png}`} alt={`${label} cut-out`} className="h-full w-full object-contain" />
                ) : (
                  <p role="status" className="text-xs leading-snug text-ink-secondary">
                    {result && "error" in result ? result.error : `Preparing ${label.toLowerCase()} cut-out…`}
                  </p>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </Dialog>
  );
}

export function FourViewPanel({ disabled = false, foregroundPreview = false, detailViews = false, initialViews = {}, onJob }: FourViewPanelProps) {
  const videoInputRef = useRef<HTMLInputElement>(null);
  const [views, setViews] = useState<FourViews>(initialViews);
  const [delight, setDelight] = useState(false);
  const [extractingVideo, setExtractingVideo] = useState(false);
  const [videoNotice, setVideoNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [phoneOpen, setPhoneOpen] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const count = Object.keys(views).length;
  const ready = hasShapePhotos(views);

  async function handleVideoExtract(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setExtractingVideo(true);
    setError(null);
    setVideoNotice(null);
    try {
      const { files, sharpnessScores } = await extractWalkaroundKeyframes(file, 4);
      const order: readonly ViewName[] = ["front", "right", "back", "left"];
      const extracted: FourViews = {};
      order.forEach((slot, idx) => {
        if (files[idx]) extracted[slot] = files[idx];
      });
      setViews((prev) => ({ ...prev, ...extracted }));
      const minSharp = sharpnessScores.length ? Math.min(...sharpnessScores) : 0;
      setVideoNotice(`Extracted 4 sharp quarter-turn keyframes (min sharpness ${minSharp}). Review slots below.`);
    } catch (failure) {
      setError(formatUserError(failure).message);
    } finally {
      setExtractingVideo(false);
    }
  }

  async function submit() {
    askToNotify();
    setBusy(true);
    setError(null);
    try {
      const job = delight ? await createViewsJob(views, undefined, true) : await createViewsJob(views);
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
        detailViews={detailViews}
      />
      {count > 0 && !ready ? (
        <p className="text-xs text-red-300">Add the front photo and at least one more side.</p>
      ) : null}
      <div className="rounded-[10px] border border-border-subtle bg-obsidian/55 px-3.5 py-2.5">
        <CopperSwitch
          id="four-view-delight"
          label="Suppress specular glare"
          labelClassName="text-xs font-medium text-ink-primary"
          checked={delight}
          disabled={disabled || busy}
          onCheckedChange={setDelight}
        />
        <p className="mt-1 text-[11px] text-ink-secondary">
          Reduces shiny highlights on glossy bottles, cans, and lacquered packaging.
        </p>
      </div>
      {videoNotice ? (
        <p role="status" className="text-xs text-emerald-300">
          {videoNotice}
        </p>
      ) : null}
      <input
        ref={videoInputRef}
        type="file"
        accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm"
        className="sr-only"
        aria-label="Extract 4 views from walk-around video"
        disabled={disabled || busy || extractingVideo}
        onChange={(e) => void handleVideoExtract(e)}
      />
      <div className="grid grid-cols-1 gap-2">
        <Button size="lg" variant="primary" onClick={() => void submit()} disabled={disabled || busy || extractingVideo || !ready} loading={busy}>
          <Camera aria-hidden="true" className="size-4" />
          {busy ? "Uploading photos…" : count ? `Build from ${count} photo${count === 1 ? "" : "s"}` : "Build from photos"}
        </Button>
        <Button
          size="lg"
          variant="secondary"
          loading={extractingVideo}
          disabled={disabled || busy || extractingVideo}
          onClick={() => videoInputRef.current?.click()}
        >
          <Film aria-hidden="true" className="size-4 text-copper" />
          {extractingVideo ? "Scoring video frames…" : "Extract 4 views from video"}
        </Button>
        {foregroundPreview ? (
          <Button size="lg" variant="secondary" onClick={() => setPreviewOpen(true)} disabled={disabled || busy || !count}>
            <ScanLine aria-hidden="true" className="size-4" />
            Preview cut-outs
          </Button>
        ) : null}
        <Button size="lg" variant="secondary" onClick={() => setPhoneOpen(true)} disabled={disabled || busy}>
          <Smartphone aria-hidden="true" className="size-4" />
          Use phone
        </Button>
      </div>
      {foregroundPreview && previewOpen ? <CutoutPreview views={views} onClose={() => setPreviewOpen(false)} /> : null}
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
