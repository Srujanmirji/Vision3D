"use client";

import { useId, useRef, useState, type ChangeEvent } from "react";
import { Box, Film, Images } from "lucide-react";
import { AlertBanner, Button } from "@/components/ui";
import { createScanJob, formatUserError, importModel } from "@/lib/api";
import { extractWalkaroundKeyframes } from "@/lib/videoFrames";

export interface ScanImportPanelProps {
  scanAvailable: boolean;
  photoRange: [number, number];
  disabled?: boolean;
  onJob: (jobId: string) => void;
}

const ACCEPTED_PHOTOS = "image/jpeg,image/png,image/webp";

export function ScanImportPanel({
  scanAvailable,
  photoRange,
  disabled = false,
  onJob,
}: ScanImportPanelProps) {
  const headingId = useId();
  const photosId = useId();
  const modelId = useId();
  const photosRef = useRef<HTMLInputElement>(null);
  const videoRef = useRef<HTMLInputElement>(null);
  const modelRef = useRef<HTMLInputElement>(null);
  const [photos, setPhotos] = useState<File[]>([]);
  const [busy, setBusy] = useState<"scan" | "import" | "video" | null>(null);
  const [videoSummary, setVideoSummary] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [min, max] = photoRange;
  const countError =
    photos.length && (photos.length < min || photos.length > max)
      ? `Choose between ${min} and ${max} photos; ${photos.length} selected.`
      : null;

  function handlePhotos(event: ChangeEvent<HTMLInputElement>) {
    setError(null);
    setVideoSummary(null);
    setPhotos(Array.from(event.target.files ?? []));
  }

  async function handleScanVideo(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setBusy("video");
    setError(null);
    setVideoSummary(null);
    try {
      const targetFrames = Math.min(max, Math.max(min, 28));
      const { files } = await extractWalkaroundKeyframes(file, targetFrames, { oversample: 2 });
      setPhotos(files);
      setVideoSummary(`Extracted ${files.length} sharp walk-around keyframes ready for Scan.`);
    } catch (failure) {
      setError(formatUserError(failure).message);
    } finally {
      setBusy(null);
    }
  }

  async function run(kind: "scan" | "import", start: () => Promise<{ job_id: string }>) {
    setBusy(kind);
    setError(null);
    try {
      const job = await start();
      onJob(job.job_id);
      setPhotos([]);
      if (photosRef.current) photosRef.current.value = "";
      if (modelRef.current) modelRef.current.value = "";
    } catch (failure) {
      setError(formatUserError(failure).message);
    } finally {
      setBusy(null);
    }
  }

  function handleModel(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".glb")) {
      setError("Choose a binary glTF file ending in .glb.");
      return;
    }
    void run("import", () => importModel(file));
  }

  return (
    <section
      aria-labelledby={headingId}
      className="flex flex-col gap-4 rounded-[14px] border border-border-subtle bg-panel/80 p-4"
    >
      <div>
        <h2 id={headingId} className="text-sm font-semibold text-ink-primary">
          Closer to the real object
        </h2>
        <p className="mt-1 text-xs leading-relaxed text-ink-secondary">
          One photo shows one side, so the rest is estimated. Scanning many photos measures every side, and
          an existing exact model needs no reconstruction.
        </p>
      </div>

      {scanAvailable ? (
        <div className="flex flex-col gap-2">
          <label htmlFor={photosId} className="text-xs font-semibold text-ink-primary">
            Scan from {min}–{max} photos
          </label>
          <p className="text-xs leading-relaxed text-ink-secondary">
            Walk around the object and take overlapping photos from low, middle and high angles, about every
            15–20°. Keep it in sharp focus with even light. Plain single-colour surfaces cannot be scanned.
            Size is not measured, so enter a real dimension afterwards.
          </p>
          <input
            ref={photosRef}
            id={photosId}
            type="file"
            accept={ACCEPTED_PHOTOS}
            multiple
            onChange={handlePhotos}
            disabled={disabled || busy !== null}
            className="min-h-[44px] text-xs text-ink-secondary file:mr-3 file:min-h-[44px] file:rounded-[10px] file:border file:border-border-subtle file:bg-raised file:px-3 file:text-xs file:font-medium file:text-ink-primary"
          />
          {countError ? <p className="text-xs text-red-300">{countError}</p> : null}
          {videoSummary ? <p role="status" className="text-xs text-emerald-300">{videoSummary}</p> : null}
          <input
            ref={videoRef}
            type="file"
            accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm"
            className="sr-only"
            aria-label="Extract scan keyframes from walk-around video"
            disabled={disabled || busy !== null}
            onChange={(e) => void handleScanVideo(e)}
          />
          <div className="flex flex-col gap-2">
            <Button
              size="lg"
              variant="secondary"
              onClick={() => void run("scan", () => createScanJob(photos))}
              disabled={disabled || busy !== null || !photos.length || Boolean(countError)}
              loading={busy === "scan"}
            >
              <Images aria-hidden="true" className="size-4" />
              {busy === "scan" ? "Uploading photos…" : photos.length ? `Scan ${photos.length} photos` : "Scan photos"}
            </Button>
            <Button
              size="lg"
              variant="ghost"
              loading={busy === "video"}
              disabled={disabled || busy !== null}
              onClick={() => videoRef.current?.click()}
            >
              <Film aria-hidden="true" className="size-4 text-copper" />
              {busy === "video" ? "Extracting sharp frames…" : "Or extract frames from walk-around video"}
            </Button>
          </div>
        </div>
      ) : (
        <p className="text-xs text-ink-secondary">
          Scan mode is not installed on this server. It needs Apple Object Capture on an Apple-silicon Mac
          (scripts/setup-local-scan.sh).
        </p>
      )}

      <div className="flex flex-col gap-2 border-t border-border-subtle/60 pt-3">
        <label htmlFor={modelId} className="text-xs font-semibold text-ink-primary">
          Import an exact model (.glb)
        </label>
        <p className="text-xs leading-relaxed text-ink-secondary">
          For a product with an existing CAD or 3D model. Export it as binary glTF in metres, under 100,000
          triangles and 10 MB.
        </p>
        <input
          ref={modelRef}
          id={modelId}
          type="file"
          accept=".glb,model/gltf-binary"
          onChange={handleModel}
          disabled={disabled || busy !== null}
          className="min-h-[44px] text-xs text-ink-secondary file:mr-3 file:min-h-[44px] file:rounded-[10px] file:border file:border-border-subtle file:bg-raised file:px-3 file:text-xs file:font-medium file:text-ink-primary"
        />
        {busy === "import" ? (
          <p role="status" className="flex items-center gap-2 text-xs text-ink-secondary">
            <Box aria-hidden="true" className="size-3.5" /> Uploading model…
          </p>
        ) : null}
      </div>

      {error ? <AlertBanner tone="error">{error}</AlertBanner> : null}
    </section>
  );
}
