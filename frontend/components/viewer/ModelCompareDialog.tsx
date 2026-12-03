"use client";

import { useState } from "react";
import { Columns2 } from "lucide-react";
import { formatAppearanceLabel, type ModelAsset } from "@/lib/api";
import { servedGlbUrl, sharedSizeText } from "@/lib/placement";
import { formatBytes } from "@/lib/validation";
import { Badge, Button, Dialog } from "@/components/ui";
import { InteractiveModelCanvas } from "./InteractiveModelCanvas";
import {
  CAMERA_PRESETS,
  DEFAULT_FOV_DEG,
  type CameraPreset,
  type RenderMode,
} from "./viewerTypes";

export interface ModelCompareDialogProps {
  open: boolean;
  pair: [ModelAsset, ModelAsset] | null;
  onClose: () => void;
}

const COMPARE_SHADING: readonly { id: RenderMode; label: string }[] = [
  { id: "textured", label: "Textured" },
  { id: "unlit", label: "Unlit" },
  { id: "geometry", label: "Geometry" },
  { id: "wireframe", label: "Wireframe" },
];

export function ModelCompareDialog({ open, pair, onClose }: ModelCompareDialogProps) {
  const [preset, setPreset] = useState<CameraPreset>("perspective");
  const [presetVersion, setPresetVersion] = useState(0);
  const [renderMode, setRenderMode] = useState<RenderMode>("textured");

  if (!pair) return null;

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Side-by-Side 3D Comparison"
      eyebrow={
        <>
          <Columns2 className="h-3.5 w-3.5" />
          <span>Mesh &amp; Texture Inspection</span>
        </>
      }
      description="Inspect geometry, surface shading, and reconstruction statistics across shared camera angles."
      className="!max-w-[min(1040px,calc(100vw-24px))]"
      footer={
        <Button variant="primary" size="md" onClick={onClose}>
          Close Comparison
        </Button>
      }
    >
      <div className="space-y-3.5">
        {/* Shared Angle & Shading Controls */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-border-subtle bg-obsidian/60 p-2.5">
          <div role="group" aria-label="Comparison camera angle" className="flex flex-wrap gap-1">
            {CAMERA_PRESETS.map((item) => {
              const active = preset === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => {
                    setPreset(item.id);
                    setPresetVersion((v) => v + 1);
                  }}
                  className={`min-h-[32px] rounded-[7px] px-2.5 py-1 text-[11px] font-medium transition-colors ${
                    active
                      ? "border border-copper/55 bg-copper/15 text-copper"
                      : "border border-transparent text-ink-secondary hover:text-ink-primary"
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </div>

          <div
            role="group"
            aria-label="Comparison shading mode"
            className="inline-flex rounded-[8px] border border-border-subtle bg-panel p-0.5"
          >
            {COMPARE_SHADING.map((item) => {
              const active = renderMode === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setRenderMode(item.id)}
                  className={`min-h-[30px] rounded-[6px] px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                    active
                      ? "bg-ink-primary text-ink-on-copper"
                      : "text-ink-secondary hover:text-ink-primary"
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* Side-by-Side 3D Viewports */}
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {pair.map((item, idx) => {
            const surface = formatAppearanceLabel(item.appearance);
            return (
              <section
                key={`${item.id}-${idx}`}
                aria-label={`Model ${idx + 1}: ${item.name}`}
                className="flex flex-col overflow-hidden rounded-[12px] border border-border-subtle bg-[#131315]"
              >
                <div className="flex items-center justify-between gap-2 border-b border-border-subtle/70 bg-panel px-3.5 py-2.5">
                  <h3 className="truncate text-xs font-semibold text-ink-primary">
                    {item.name}
                  </h3>
                  {surface ? <Badge tone="neutral">{surface}</Badge> : null}
                </div>

                <div className="h-[260px] w-full sm:h-[330px]">
                  {open ? (
                    <InteractiveModelCanvas
                      modelKey={`cmp-${item.id}-${idx}`}
                      src={servedGlbUrl(item)}
                      alt={`Comparison 3D view of ${item.name}`}
                      renderMode={renderMode}
                      interactionMode="orbit"
                      cameraPreset={preset}
                      presetVersion={presetVersion}
                      fov={DEFAULT_FOV_DEG}
                      autoRotate={false}
                      showFloorRing={false}
                    />
                  ) : null}
                </div>

                <dl className="grid grid-cols-3 gap-2 border-t border-border-subtle/70 bg-obsidian/70 px-3.5 py-2.5 font-mono text-[11px]">
                  <div>
                    <dt className="text-ink-muted">Triangles</dt>
                    <dd className="text-ink-primary">
                      {typeof item.triangles === "number" ? item.triangles.toLocaleString() : "—"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-ink-muted">File Size</dt>
                    <dd className="text-ink-primary">
                      {item.byte_size ? formatBytes(item.byte_size) : "—"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-ink-muted">Engine</dt>
                    <dd className="truncate text-ink-primary">{item.provider ?? "sample"}</dd>
                  </div>
                </dl>
                <p className="border-t border-border-subtle/50 bg-obsidian/50 px-3.5 py-1.5 text-[11px] text-ink-secondary">
                  {sharedSizeText(
                    item.measured_dimensions_m ?? null,
                    item.measured_axes ?? [],
                    item.placement?.unit ?? "cm",
                  )}
                </p>
              </section>
            );
          })}
        </div>
      </div>
    </Dialog>
  );
}
