"use client";

import { useState } from "react";
import { Camera, Smartphone } from "lucide-react";
import { Button } from "@/components/ui";
import { createViewsJob, type FourViews } from "@/lib/api";
import { FourViewPanel, type FourViewPanelProps } from "../FourViewPanel";
import { PhoneCaptureDialog } from "../PhoneCaptureDialog";
import { GuidedCapture } from "./GuidedCapture";

export function GuidedCapturePanel({ disabled, foregroundPreview, detailViews, onJob }: FourViewPanelProps) {
  const [mode, setMode] = useState<"intro" | "guide" | "own">("intro");
  const [phoneOpen, setPhoneOpen] = useState(false);
  const [views, setViews] = useState<FourViews>({});

  async function submit(photos: FourViews) {
    const job = await createViewsJob(photos);
    setMode("intro");
    setViews({});
    onJob(job.job_id);
  }

  if (mode === "own") {
    return <FourViewPanel disabled={disabled} foregroundPreview={foregroundPreview}
      detailViews={detailViews} initialViews={views} onJob={onJob} />;
  }

  return (
    <div className="mt-4 space-y-4">
      {mode === "guide" ? (
        <GuidedCapture views={views} onChange={setViews} onUseOwn={() => setMode("own")} onSubmit={submit}
          foregroundPreview={foregroundPreview} detailViews={detailViews} submitDisabled={disabled} />
      ) : (
        <>
          <p className="text-sm leading-relaxed text-ink-secondary">Follow a shot-by-shot guide for a bottle, can, box or package.</p>
          <div className="grid gap-2">
            <Button size="lg" variant="primary" disabled={disabled} onClick={() => setPhoneOpen(true)}>
              <Smartphone aria-hidden="true" className="size-4" /> Open on phone
            </Button>
            <Button size="lg" disabled={disabled} onClick={() => setMode("guide")}>
              <Camera aria-hidden="true" className="size-4" /> Use this camera
            </Button>
            <Button size="lg" variant="ghost" disabled={disabled} onClick={() => setMode("own")}>Use my own photos</Button>
            <a href="/guided-capture-turntable.html" target="_blank" rel="noreferrer"
              className="inline-flex min-h-11 items-center justify-center text-sm font-medium text-copper underline underline-offset-4">
              Printable turntable sheet
            </a>
          </div>
        </>
      )}
      <PhoneCaptureDialog open={phoneOpen} guided onClose={() => setPhoneOpen(false)}
        onJob={(jobId) => { setPhoneOpen(false); onJob(jobId); }} />
    </div>
  );
}
