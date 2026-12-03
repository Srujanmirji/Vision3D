"use client";

import { useEffect, useRef, useState } from "react";
import { Images } from "lucide-react";
import { FourViewPicker } from "@/components/upload/FourViewPicker";
import { AlertBanner, Button, CopperSwitch, Dialog } from "@/components/ui";
import {
  cancelJob,
  discardTexture,
  formatUserError,
  hasShapePhotos,
  jobStageLabel,
  pollJobUntilDone,
  rebuildTexture,
  saveTexture,
  texturePreviewUrl,
  type FourViews,
  type ModelAsset,
} from "@/lib/api";
import { InteractiveModelCanvas } from "./InteractiveModelCanvas";
import { CAMERA_PRESETS, DEFAULT_FOV_DEG, type CameraPreset } from "./viewerTypes";

export function RebuildTexture({ model, onSaved }: { model: ModelAsset; onSaved: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const [photos, setPhotos] = useState<FourViews>({});
  const [delight, setDelight] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const [preview, setPreview] = useState(false);
  const [working, setWorking] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [camera, setCamera] = useState<{ preset: CameraPreset; version: number }>({
    preset: "front", version: 0,
  });
  const operation = useRef<AbortController | null>(null);
  const frontAngle = useRef<HTMLDivElement>(null);
  useEffect(() => () => operation.current?.abort(), []);
  useEffect(() => {
    if (open && preview) frontAngle.current?.querySelector<HTMLButtonElement>('[aria-pressed="true"]')?.focus();
  }, [open, preview]);

  async function build() {
    const controller = new AbortController();
    operation.current = controller;
    setWorking(true);
    setError("");
    try {
      let id = jobId;
      if (!id) {
        setStatus("Uploading replacement photos");
        id = (
          delight
            ? await rebuildTexture(model.id, photos, controller.signal, true)
            : await rebuildTexture(model.id, photos, controller.signal)
        ).job_id;
        setJobId(id);
      }
      const result = await pollJobUntilDone(
        id, (job) => setStatus(jobStageLabel(job.stage) ?? "Rebuilding texture"), controller.signal,
      );
      if (result.status === "succeeded") {
        setPreview(true);
      } else {
        setJobId(null);
        setError(result.error?.message ?? "Texture rebuilding failed.");
      }
    } catch (err) {
      if (!controller.signal.aborted) setError(formatUserError(err).message);
    } finally {
      if (operation.current === controller) {
        operation.current = null;
        setWorking(false);
      }
    }
  }

  async function stop() {
    if (!jobId) return;
    setStopping(true);
    setError("");
    try {
      if (!preview) {
        try {
          await cancelJob(jobId);
        } catch (err) {
          if (formatUserError(err).code !== "JOB_FINISHED") throw err;
        }
      }
      await discardTexture(jobId);
      operation.current?.abort();
      operation.current = null;
      setJobId(null);
      setWorking(false);
      setPreview(false);
      setError("");
    } catch (err) {
      setError(formatUserError(err).message);
    } finally {
      setStopping(false);
    }
  }

  async function save() {
    if (!jobId) return;
    setSaving(true);
    setError("");
    try {
      const saved = await saveTexture(jobId);
      setOpen(false);
      onSaved(saved.id);
    } catch (err) {
      setError(formatUserError(err).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <Button variant="secondary" size="lg" onClick={() => setOpen(true)}>
        <Images aria-hidden="true" className="size-4" />
        Rebuild texture
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={preview ? "Compare textures" : "Rebuild texture"}
        description={preview
          ? "Both previews use Unlit colour. Save the new texture as a separate model."
          : "Add a front photo and at least one side photo of the same object. Use the original front angle."}
        className={preview ? "texture-comparison" : undefined}
        lightDismiss={false}
        footer={preview ? (
          <>
            <Button variant="secondary" size="lg" loading={stopping} disabled={saving}
              onClick={() => void stop()}>Discard preview</Button>
            <Button variant="primary" size="lg" loading={saving} disabled={stopping}
              onClick={() => void save()}>Save as new model</Button>
          </>
        ) : (
          <>
            {jobId && (
              <Button variant="secondary" size="lg" loading={stopping}
                onClick={() => void stop()}>Cancel rebuild</Button>
            )}
            <Button variant="primary" size="lg" loading={working}
              disabled={stopping || (!jobId && !hasShapePhotos(photos))}
              onClick={() => void build()}>{jobId && !working ? "Check status" : "Build preview"}</Button>
          </>
        )}
      >
        <div className="space-y-4">
          {error && <AlertBanner tone="error">{error}</AlertBanner>}
          {preview && jobId ? (
            <>
              <div ref={frontAngle} role="group" aria-label="Comparison viewing angle" className="flex flex-wrap gap-2">
                {CAMERA_PRESETS.filter(({ id }) => id !== "perspective").map(({ id, label }) => (
                  <Button key={id} variant="secondary" size="sm" className="texture-angle"
                    aria-pressed={camera.preset === id}
                    onClick={() => setCamera({ preset: id, version: camera.version + 1 })}>
                    {label}
                  </Button>
                ))}
              </div>
              {open && (
                <div className="grid grid-cols-2 gap-3">
                  {[
                    { id: model.id, src: model.glb_url, label: "Original" },
                    { id: jobId, src: texturePreviewUrl(jobId), label: "New texture" },
                  ].map(({ id, src, label }) => (
                    <section key={id} className="overflow-hidden rounded-xl border border-border-subtle bg-obsidian">
                      <h2 className="px-3 py-2 text-sm font-medium text-ink-primary">{label}</h2>
                      <div className="h-48 sm:h-80">
                        <InteractiveModelCanvas modelKey={id} src={src} alt={label} renderMode="unlit"
                          interactionMode="orbit" cameraPreset={camera.preset} presetVersion={camera.version}
                          fov={DEFAULT_FOV_DEG} autoRotate={false} showFloorRing={false} shadows={false} />
                      </div>
                    </section>
                  ))}
                </div>
              )}
            </>
          ) : (
            <>
              {working && <p role="status" className="text-sm text-ink-primary">{status}</p>}
              {open && (
                <>
                  <FourViewPicker value={photos} onChange={setPhotos} disabled={working || Boolean(jobId)} detailViews />
                  <div className="rounded-[10px] border border-border-subtle bg-obsidian/55 px-3.5 py-2.5">
                    <CopperSwitch
                      id="rebuild-delight-switch"
                      label="Suppress specular glare"
                      labelClassName="text-xs font-medium text-ink-primary"
                      checked={delight}
                      disabled={working || Boolean(jobId)}
                      onCheckedChange={setDelight}
                    />
                  </div>
                </>
              )}
            </>
          )}
        </div>
      </Dialog>
    </>
  );
}
