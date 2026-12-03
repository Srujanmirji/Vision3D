"use client";

import { useEffect, useRef, useState } from "react";
import { Camera, Check, Copy, Download, FileBox, Film, Layers } from "lucide-react";
import {
  downloadModel,
  exportModelFormat,
  formatAppearanceLabel,
  formatUserError,
  getModelDownloadUrl,
  type ModelAsset,
} from "@/lib/api";
import { captureViewportSnapshot, recordTurntableVideo } from "@/lib/mediaCapture";
import { glbToObj, glbToStl } from "@/lib/meshExport";
import { glbToUsdz } from "@/lib/usdz";
import { formatBytes } from "@/lib/validation";
import { AlertBanner, Badge, Button, Dialog } from "@/components/ui";

function saveBlob(blob: Blob, filename: string): void {
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(objectUrl), 30_000);
}

type TaskState = "idle" | "working" | "done";
export type LodChoice = "original" | "50000" | "15000" | "5000";

const LOD_OPTIONS: readonly { id: LodChoice; label: string; hint: string; triangles?: number }[] = [
  { id: "original", label: "Original", hint: "Full mesh detail" },
  { id: "50000", label: "Standard (50k)", hint: "Desktop & DCC", triangles: 50_000 },
  { id: "15000", label: "Mobile AR (15k)", hint: "Fast cellular AR", triangles: 15_000 },
  { id: "5000", label: "Web Low-Poly (5k)", hint: "Lightweight embeds", triangles: 5_000 },
];

export interface ExportDialogProps {
  open: boolean;
  onClose: () => void;
  model: ModelAsset | null;
  /** Optional reference to the active 3D stage for PNG snapshot and 360° turntable recording. */
  stageElement?: HTMLElement | null;
}

export function ExportDialog({ open, onClose, model, stageElement = null }: ExportDialogProps) {
  const [downloaded, setDownloaded] = useState(false);
  const [copiedUrl, setCopiedUrl] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [usdzState, setUsdzState] = useState<TaskState>("idle");
  const [objState, setObjState] = useState<TaskState>("idle");
  const [stlState, setStlState] = useState<TaskState>("idle");
  const [stlWatertight, setStlWatertight] = useState<boolean | null>(null);
  const [snapshotState, setSnapshotState] = useState<TaskState>("idle");
  const [videoState, setVideoState] = useState<TaskState>("idle");
  const [videoProgress, setVideoProgress] = useState(0);
  const [lod, setLod] = useState<LodChoice>("original");
  const requestRef = useRef<AbortController | null>(null);

  useEffect(() => {
    setDownloaded(false);
    setCopiedUrl(false);
    setDownloading(false);
    setDownloadError(null);
    setUsdzState("idle");
    setObjState("idle");
    setStlState("idle");
    setStlWatertight(null);
    setSnapshotState("idle");
    setVideoState("idle");
    setVideoProgress(0);
    setLod("original");
    return () => requestRef.current?.abort();
  }, [open, model?.id]);

  if (!model) {
    return (
      <Dialog open={open} onClose={onClose} title="Export 3D Model">
        <p className="text-xs text-ink-secondary">No 3D model is currently selected.</p>
      </Dialog>
    );
  }

  const downloadUrl = getModelDownloadUrl(model);
  const safeFilename =
    model.name
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "") || "vision3d-model";
  const appearanceLabel = formatAppearanceLabel(model.appearance);
  const selectedLod = LOD_OPTIONS.find((item) => item.id === lod) ?? LOD_OPTIONS[0]!;
  const targetTriangles = !model.is_sample ? selectedLod.triangles : undefined;
  const lodSuffix = targetTriangles ? `-${targetTriangles / 1000}k` : "";

  const startController = () => {
    const controller = new AbortController();
    requestRef.current?.abort();
    requestRef.current = controller;
    return controller;
  };

  const fetchSelectedGlb = async (signal: AbortSignal): Promise<Blob> => {
    if (!model.is_sample && targetTriangles) {
      const res = await exportModelFormat(model, "glb", targetTriangles, signal);
      return res.blob;
    }
    return downloadModel(model, signal);
  };

  const handleDownloadGlb = async () => {
    const controller = startController();
    setDownloading(true);
    setDownloaded(false);
    setDownloadError(null);
    try {
      const blob = await fetchSelectedGlb(controller.signal);
      if (controller.signal.aborted) return;
      saveBlob(blob, `${safeFilename}${lodSuffix}.glb`);
      setDownloaded(true);
    } catch (err) {
      if (!controller.signal.aborted) setDownloadError(formatUserError(err).message);
    } finally {
      if (!controller.signal.aborted) setDownloading(false);
    }
  };

  const handleDownloadUsdz = async () => {
    const controller = startController();
    setUsdzState("working");
    setDownloadError(null);
    try {
      const glb = await fetchSelectedGlb(controller.signal);
      if (controller.signal.aborted) return;
      const usdz = await glbToUsdz(glb);
      if (controller.signal.aborted) return;
      saveBlob(usdz, `${safeFilename}${lodSuffix}.usdz`);
      setUsdzState("done");
    } catch (err) {
      if (controller.signal.aborted) return;
      setUsdzState("idle");
      setDownloadError(`USDZ conversion failed. ${formatUserError(err).message}`);
    }
  };

  const handleDownloadObj = async () => {
    const controller = startController();
    setObjState("working");
    setDownloadError(null);
    try {
      if (model.is_sample) {
        const glb = await downloadModel(model, controller.signal);
        if (controller.signal.aborted) return;
        const obj = await glbToObj(glb);
        if (controller.signal.aborted) return;
        saveBlob(obj, `${safeFilename}.obj`);
      } else {
        const res = await exportModelFormat(model, "obj", targetTriangles, controller.signal);
        if (controller.signal.aborted) return;
        saveBlob(res.blob, `${safeFilename}${lodSuffix}-obj.zip`);
      }
      setObjState("done");
    } catch (err) {
      if (controller.signal.aborted) return;
      setObjState("idle");
      setDownloadError(`OBJ export failed. ${formatUserError(err).message}`);
    }
  };

  const handleDownloadStl = async () => {
    const controller = startController();
    setStlState("working");
    setDownloadError(null);
    try {
      if (model.is_sample) {
        const glb = await downloadModel(model, controller.signal);
        if (controller.signal.aborted) return;
        const stl = await glbToStl(glb);
        if (controller.signal.aborted) return;
        saveBlob(stl, `${safeFilename}.stl`);
      } else {
        const res = await exportModelFormat(model, "stl", targetTriangles, controller.signal);
        if (controller.signal.aborted) return;
        if (typeof res.watertight === "boolean") setStlWatertight(res.watertight);
        saveBlob(res.blob, `${safeFilename}${lodSuffix}.stl`);
      }
      setStlState("done");
    } catch (err) {
      if (controller.signal.aborted) return;
      setStlState("idle");
      setDownloadError(`STL export failed. ${formatUserError(err).message}`);
    }
  };

  const handleSnapshot = async () => {
    setSnapshotState("working");
    setDownloadError(null);
    try {
      const png = await captureViewportSnapshot(stageElement);
      saveBlob(png, `${safeFilename}-snapshot.png`);
      setSnapshotState("done");
    } catch (err) {
      setSnapshotState("idle");
      setDownloadError(formatUserError(err).message);
    }
  };

  const handleTurntableVideo = async () => {
    const controller = startController();
    setVideoState("working");
    setVideoProgress(0);
    setDownloadError(null);
    try {
      const webm = await recordTurntableVideo(stageElement, {
        durationMs: 4800,
        onProgress: setVideoProgress,
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      saveBlob(webm, `${safeFilename}-360.webm`);
      setVideoState("done");
    } catch (err) {
      if (controller.signal.aborted) return;
      setVideoState("idle");
      setDownloadError(formatUserError(err).message);
    }
  };

  const handleCopyUrl = async () => {
    try {
      const fullUrl =
        downloadUrl.startsWith("http") || typeof window === "undefined"
          ? downloadUrl
          : `${window.location.origin}${downloadUrl}`;
      await navigator.clipboard.writeText(fullUrl);
      setCopiedUrl(true);
      setTimeout(() => setCopiedUrl(false), 2000);
    } catch {
      // Ignore clipboard errors
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Export 3D Model"
      eyebrow={
        <>
          <FileBox className="h-3.5 w-3.5" />
          <span>Asset &amp; Media Export</span>
        </>
      }
      description="Download GLB, USDZ, Wavefront OBJ+MTL, 3D-printable STL, or capture studio renders."
      footer={
        <>
          <Button variant="secondary" size="md" onClick={handleCopyUrl}>
            {copiedUrl ? (
              <>
                <Check className="h-3.5 w-3.5 text-emerald-400" />
                <span>Copied URL</span>
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5 text-ink-secondary" />
                <span>Copy Asset URL</span>
              </>
            )}
          </Button>
          <Button variant="primary" size="md" loading={downloading} onClick={() => void handleDownloadGlb()}>
            {downloaded ? (
              <>
                <Check className="h-4 w-4" />
                <span>Download Started</span>
              </>
            ) : (
              <>
                <Download className="h-4 w-4" />
                <span>{downloading ? "Preparing Download…" : "Download GLB"}</span>
              </>
            )}
          </Button>
        </>
      }
    >
      {downloadError && (
        <AlertBanner tone="error" title="Export failed" className="mb-3">
          {downloadError}
        </AlertBanner>
      )}

      {/* Asset Summary */}
      <div className="rounded-[12px] border border-border-subtle bg-obsidian/60 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="truncate text-xs font-semibold text-ink-primary">
            {model.name}
          </span>
          <Badge tone={model.is_sample ? "copper" : "success"} dot>
            {model.is_sample ? "Sample GLB" : "Generated GLB"}
          </Badge>
        </div>

        <dl className="mt-3 grid grid-cols-2 gap-2.5 text-xs">
          <div className="rounded-[8px] border border-border-subtle/80 bg-panel px-3 py-2">
            <dt className="text-[10px] uppercase tracking-wider text-ink-muted">
              Primary Format
            </dt>
            <dd className="mt-0.5 font-mono text-ink-primary">.glb (glTF 2.0)</dd>
          </div>
          <div className="rounded-[8px] border border-border-subtle/80 bg-panel px-3 py-2">
            <dt className="text-[10px] uppercase tracking-wider text-ink-muted">
              File Size
            </dt>
            <dd className="mt-0.5 text-ink-primary">
              {model.byte_size ? formatBytes(model.byte_size) : "Unknown"}
            </dd>
          </div>
          {appearanceLabel ? (
            <div className="rounded-[8px] border border-border-subtle/80 bg-panel px-3 py-2">
              <dt className="text-[10px] uppercase tracking-wider text-ink-muted">
                Surface
              </dt>
              <dd className="mt-0.5 text-ink-primary">{appearanceLabel}</dd>
            </div>
          ) : null}
          {typeof model.triangles === "number" ? (
            <div className="rounded-[8px] border border-border-subtle/80 bg-panel px-3 py-2">
              <dt className="text-[10px] uppercase tracking-wider text-ink-muted">
                Triangles
              </dt>
              <dd className="mt-0.5 text-ink-primary">
                {model.triangles.toLocaleString()}
              </dd>
            </div>
          ) : null}
        </dl>
      </div>

      {/* Mesh Detail / LOD Decimation Selector (for generated models) */}
      {!model.is_sample ? (
        <div className="mt-3 rounded-[10px] border border-border-subtle bg-obsidian/50 p-3">
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-primary">
              <Layers className="h-3.5 w-3.5 text-copper" />
              <span>Polygon Budget (LOD)</span>
            </span>
            <span className="text-[11px] text-ink-muted">{selectedLod.hint}</span>
          </div>
          <div
            role="group"
            aria-label="Polygon budget preset"
            className="mt-2 grid grid-cols-2 gap-1.5 sm:grid-cols-4"
          >
            {LOD_OPTIONS.map((option) => {
              const active = lod === option.id;
              return (
                <button
                  key={option.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setLod(option.id)}
                  className={`min-h-[36px] rounded-[8px] border px-2 py-1 text-[11px] font-medium transition-colors ${
                    active
                      ? "border-copper/60 bg-copper/15 text-copper"
                      : "border-border-subtle bg-panel text-ink-secondary hover:text-ink-primary"
                  }`}
                >
                  {option.label}
                </button>
              );
            })}
          </div>
        </div>
      ) : null}

      {/* Additional 3D Formats */}
      <div className="mt-3 space-y-2">
        {model.usdz_url ? (
          <div className="flex items-center justify-between gap-3 rounded-[10px] border border-border-subtle bg-obsidian/50 px-3.5 py-2.5">
            <div>
              <p className="text-xs font-medium text-ink-primary">Apple USDZ</p>
              <p className="text-[11px] text-ink-secondary">Native iOS Quick Look package</p>
            </div>
            <a
              href={model.usdz_url}
              download={`${safeFilename}.usdz`}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-[8px] border border-border-subtle bg-raised px-3 py-1.5 text-xs font-medium text-ink-primary hover:border-copper/50"
            >
              <Download className="h-3.5 w-3.5 text-copper" />
              Download USDZ
            </a>
          </div>
        ) : (
          <div className="flex items-center justify-between gap-3 rounded-[10px] border border-border-subtle bg-obsidian/50 px-3.5 py-2.5">
            <div className="min-w-0">
              <p className="text-xs font-medium text-ink-primary">Apple USDZ</p>
              <p className="text-[11px] text-ink-secondary">
                For iPhone and iPad Quick Look. Converted in your browser from the GLB.
              </p>
            </div>
            <Button
              variant="secondary"
              size="md"
              className="shrink-0 whitespace-nowrap"
              loading={usdzState === "working"}
              onClick={() => void handleDownloadUsdz()}
            >
              {usdzState === "done" ? (
                <>
                  <Check className="h-3.5 w-3.5 text-emerald-400" />
                  <span>USDZ Saved</span>
                </>
              ) : (
                <>
                  <Download className="h-3.5 w-3.5 text-copper" />
                  <span>{usdzState === "working" ? "Converting…" : "Download USDZ"}</span>
                </>
              )}
            </Button>
          </div>
        )}

        <div className="flex items-center justify-between gap-3 rounded-[10px] border border-border-subtle bg-obsidian/50 px-3.5 py-2.5">
          <div className="min-w-0">
            <p className="text-xs font-medium text-ink-primary">
              {model.is_sample ? "Wavefront OBJ (.obj)" : "Wavefront OBJ + MTL + Texture (.zip)"}
            </p>
            <p className="text-[11px] text-ink-secondary">
              For Blender, Maya, Cinema 4D, Rhino, and CAD workflows.
            </p>
          </div>
          <Button
            variant="secondary"
            size="md"
            className="shrink-0 whitespace-nowrap"
            loading={objState === "working"}
            onClick={() => void handleDownloadObj()}
          >
            {objState === "done" ? (
              <>
                <Check className="h-3.5 w-3.5 text-emerald-400" />
                <span>OBJ Saved</span>
              </>
            ) : (
              <>
                <Download className="h-3.5 w-3.5 text-copper" />
                <span>{objState === "working" ? "Packaging…" : "Download OBJ"}</span>
              </>
            )}
          </Button>
        </div>

        <div className="flex items-center justify-between gap-3 rounded-[10px] border border-border-subtle bg-obsidian/50 px-3.5 py-2.5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <p className="text-xs font-medium text-ink-primary">3D Print Binary STL (.stl)</p>
              {stlWatertight !== null ? (
                <Badge tone={stlWatertight ? "success" : "neutral"}>
                  {stlWatertight ? "Watertight" : "Surface Mesh"}
                </Badge>
              ) : null}
            </div>
            <p className="text-[11px] text-ink-secondary">
              {model.measured_dimensions_m
                ? "Hole-repaired and scaled to exact measured millimetres (mm)."
                : "Hole-repaired and normalized to 100 mm longest side (set real size for exact mm)."}
            </p>
          </div>
          <Button
            variant="secondary"
            size="md"
            className="shrink-0 whitespace-nowrap"
            loading={stlState === "working"}
            onClick={() => void handleDownloadStl()}
          >
            {stlState === "done" ? (
              <>
                <Check className="h-3.5 w-3.5 text-emerald-400" />
                <span>STL Saved</span>
              </>
            ) : (
              <>
                <Download className="h-3.5 w-3.5 text-copper" />
                <span>{stlState === "working" ? "Repairing…" : "Download STL"}</span>
              </>
            )}
          </Button>
        </div>
      </div>

      {/* Studio Media Captures (active when opened from a live 3D viewport) */}
      {stageElement ? (
        <div className="mt-3 rounded-[10px] border border-border-subtle bg-obsidian/50 p-3">
          <p className="text-xs font-medium text-ink-primary">Studio Media Captures</p>
          <p className="mt-0.5 text-[11px] text-ink-secondary">
            Capture a transparent PNG product render or a smooth 360° turntable WebM video.
          </p>
          <div className="mt-2.5 flex flex-wrap gap-2">
            <Button
              variant="secondary"
              size="md"
              loading={snapshotState === "working"}
              onClick={() => void handleSnapshot()}
            >
              {snapshotState === "done" ? (
                <>
                  <Check className="h-3.5 w-3.5 text-emerald-400" />
                  <span>PNG Saved</span>
                </>
              ) : (
                <>
                  <Camera className="h-3.5 w-3.5 text-copper" />
                  <span>Poster Snapshot (.png)</span>
                </>
              )}
            </Button>

            <Button
              variant="secondary"
              size="md"
              loading={videoState === "working"}
              onClick={() => void handleTurntableVideo()}
            >
              {videoState === "done" ? (
                <>
                  <Check className="h-3.5 w-3.5 text-emerald-400" />
                  <span>360° Video Saved</span>
                </>
              ) : (
                <>
                  <Film className="h-3.5 w-3.5 text-copper" />
                  <span>
                    {videoState === "working"
                      ? `Recording 360° (${videoProgress}%)…`
                      : "360° Turntable (.webm)"}
                  </span>
                </>
              )}
            </Button>
          </div>
        </div>
      ) : null}
    </Dialog>
  );
}
