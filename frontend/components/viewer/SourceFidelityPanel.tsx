"use client";

import { useId, useState } from "react";
import { Camera, RotateCcw } from "lucide-react";
import { AlertBanner, Button, Checkbox } from "@/components/ui";
import {
  formatUserError,
  improveModel,
  savePlacement,
  type MaterialPreset,
  type MeasuredAxis,
  type ModelAsset,
  type Placement,
  type SizeUnit,
} from "@/lib/api";
import {
  AXES,
  IDENTITY_PLACEMENT,
  axisAngle,
  lengthText,
  multiply,
  parseLength,
  photoCameraRolled,
  setFrontFromView,
  type Quaternion,
} from "@/lib/placement";
import { SizeControls, validateLengths, type SideLengths } from "./SizeControls";
import { askToNotify } from "@/lib/notify";

export interface SourceFidelityPanelProps {
  model: ModelAsset;
  matchPhoto: boolean;
  overlayOpacity: number;
  photoError?: string | null;
  onMatchPhotoChange: (on: boolean) => void;
  onOverlayOpacityChange: (opacity: number) => void;
  onModelChange: (model: ModelAsset) => void;
  readAzimuth: () => number | null;
  showDimensions: boolean;
  onShowDimensionsChange: (on: boolean) => void;
  /** Set when the server can re-run this model with the slower hybrid shape step. */
  onImproveJob?: (jobId: string) => void;
}

const TURNS: readonly { label: string; axis: [number, number, number]; degrees: number }[] = [
  { label: "Tip forward", axis: [1, 0, 0], degrees: 90 },
  { label: "Tip back", axis: [1, 0, 0], degrees: -90 },
  { label: "Roll left", axis: [0, 0, 1], degrees: 90 },
  { label: "Roll right", axis: [0, 0, 1], degrees: -90 },
];

const MATERIAL_OPTIONS: readonly { id: MaterialPreset; label: string }[] = [
  { id: "default", label: "Original" },
  { id: "matte", label: "Matte" },
  { id: "plastic", label: "Glossy Plastic" },
  { id: "ceramic", label: "Glazed Ceramic" },
  { id: "metal", label: "Brushed Metal" },
  { id: "frosted_glass", label: "Frosted Glass" },
];

function savedLengths(placement: Placement): SideLengths {
  const lengths: SideLengths = { width: "", height: "", depth: "" };
  for (const { axis, meters } of placement.measurements) lengths[axis] = lengthText(meters, placement.unit);
  return lengths;
}

export function SourceFidelityPanel({
  model,
  matchPhoto,
  overlayOpacity,
  photoError,
  onMatchPhotoChange,
  onOverlayOpacityChange,
  onModelChange,
  readAzimuth,
  showDimensions,
  onShowDimensionsChange,
  onImproveJob,
}: SourceFidelityPanelProps) {
  const opacityId = useId();
  const saved = model.placement ?? IDENTITY_PLACEMENT;
  const [rotation, setRotation] = useState<Quaternion>(saved.rotation);
  const [onFloor, setOnFloor] = useState(saved.on_floor);
  const [unit, setUnit] = useState<SizeUnit>(saved.unit);
  const [lengths, setLengths] = useState<SideLengths>(() => savedLengths(saved));
  const [stretch, setStretch] = useState(saved.stretch);
  const [material, setMaterial] = useState<MaterialPreset>(saved.material ?? "default");
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState<{ tone: "error" | "info"; text: string } | null>(null);

  const canMatch = Boolean(model.photo_camera && model.photo_url);
  const fidelity = model.fidelity;
  const metres = Object.fromEntries(AXES.map((axis) => [axis, parseLength(lengths[axis], unit)])) as Record<
    MeasuredAxis,
    number | null
  >;
  const { errors, countError } = validateLengths(metres, stretch);
  const sizeError = Object.keys(errors).length > 0 || countError !== null;
  const textureMatch = model.texture_match;
  const canImprove = Boolean(onImproveJob && model.photo_camera && !model.hybrid && !model.multiview);
  const [improving, setImproving] = useState(false);
  const [improveError, setImproveError] = useState<string | null>(null);

  async function handleImprove() {
    if (!onImproveJob) return;
    askToNotify();
    setImproving(true);
    setImproveError(null);
    try {
      onImproveJob((await improveModel(model.id)).job_id);
    } catch (failure) {
      setImproveError(formatUserError(failure).message);
    } finally {
      setImproving(false);
    }
  }
  const turned = rotation.some((part, index) => part !== saved.rotation[index]);

  if (model.is_sample) return null;

  async function save(next: Placement) {
    setSaving(true);
    setStatus(null);
    try {
      const updated = await savePlacement(model.id, next);
      onModelChange(updated);
      setStatus({
        tone: "info",
        text: "Saved. The viewer, GLB download and AR link now use this placement.",
      });
    } catch (error) {
      setStatus({ tone: "error", text: formatUserError(error).message });
    } finally {
      setSaving(false);
    }
  }

  function handleSave() {
    if (sizeError) return;
    const measurements = AXES.flatMap((axis) => {
      const value = metres[axis];
      return value === null ? [] : [{ axis, meters: value }];
    });
    void save({
      rotation,
      on_floor: onFloor,
      measurements,
      stretch: stretch && measurements.length > 1,
      unit,
      material,
    });
  }

  function handleUnitChange(next: SizeUnit) {
    // Keep what was typed: convert valid lengths into the new unit.
    setLengths((current) => {
      const converted = { ...current };
      for (const axis of AXES) {
        const value = parseLength(current[axis], unit);
        if (value !== null && Number.isFinite(value)) converted[axis] = lengthText(value, next);
      }
      return converted;
    });
    setUnit(next);
  }

  function handleReset() {
    setRotation(IDENTITY_PLACEMENT.rotation);
    setOnFloor(false);
    setLengths(savedLengths(IDENTITY_PLACEMENT));
    setStretch(false);
    setUnit(IDENTITY_PLACEMENT.unit);
    setMaterial("default");
    void save(IDENTITY_PLACEMENT);
  }

  function handleSetFront() {
    const azimuth = readAzimuth();
    if (azimuth === null) {
      setStatus({ tone: "error", text: "Switch to the Textured view, then try Set Front again." });
      return;
    }
    setRotation((current) => setFrontFromView(current, azimuth));
    setStatus({ tone: "info", text: "Front set from the current view. Save to apply it." });
  }

  return (
    <section
      aria-labelledby="source-fidelity-heading"
      className="flex flex-col gap-5 border-t border-border-subtle/60 bg-obsidian/30 px-4 py-4 sm:px-5"
    >
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 id="source-fidelity-heading" className="text-sm font-semibold text-ink-primary">
            Compare with your photo
          </h3>
          <p className="text-[11px] text-ink-muted">
            Hidden sides and unmeasured sizes are estimates.
          </p>
        </div>

        {canMatch ? (
          <div className="flex flex-wrap items-center gap-3">
            <Button
              size="lg"
              variant={matchPhoto ? "primary" : "secondary"}
              aria-pressed={matchPhoto}
              onClick={() => onMatchPhotoChange(!matchPhoto)}
            >
              <Camera aria-hidden="true" className="size-4" />
              Match Photo View
            </Button>
            {matchPhoto ? (
              <div className="flex min-h-[44px] items-center gap-2">
                <label htmlFor={opacityId} className="text-xs text-ink-secondary">
                  Photo overlay
                </label>
                <input
                  id={opacityId}
                  type="range"
                  min={0}
                  max={100}
                  step={5}
                  value={Math.round(overlayOpacity * 100)}
                  onChange={(event) => onOverlayOpacityChange(Number(event.target.value) / 100)}
                  className="h-11 w-32 accent-copper"
                />
                <span className="w-9 font-mono text-[11px] text-ink-muted">
                  {Math.round(overlayOpacity * 100)}%
                </span>
              </div>
            ) : null}
          </div>
        ) : (
          <p className="text-xs text-ink-secondary">
            Match Photo View needs the camera the model was made from. It is available for models
            generated by Stable Fast 3D from a cut-out photo.
          </p>
        )}
        {matchPhoto && model.photo_camera && photoCameraRolled(model.photo_camera) ? (
          <p className="text-xs text-ink-secondary">
            The saved roll tilts the photo camera, which this viewer cannot tilt. The overlay is close
            but not exact.
          </p>
        ) : null}
        {photoError ? <p className="text-xs text-red-300">{photoError}</p> : null}

        {canImprove ? (
          <div className="flex flex-col gap-2 rounded-[10px] border border-border-subtle bg-obsidian/55 p-3">
            <p className="text-xs text-ink-secondary">
              Made in quick mode. Improve the shape with a second AI for cleaner form and hidden sides. Takes about
              2–3 minutes and saves a new model; this one stays.
            </p>
            <Button size="lg" variant="secondary" onClick={() => void handleImprove()} loading={improving}>
              Improve shape
            </Button>
            {improveError ? <p className="text-xs text-red-300">{improveError}</p> : null}
          </div>
        ) : null}
        {model.multiview ? (
          <p className="text-xs text-ink-secondary">
            {model.multiview.views.every((fit) => fit.used_for_texture == null)
              ? `${model.multiview.views.length} photos uploaded.`
              : `${model.multiview.views.filter((fit) => fit.used_for_texture).length} photos contributed colours.`}
            {" "}Photo coverage was {Math.round(model.multiview.observed_fraction * 100)}%. The rest uses estimated colours.
            {" "}Outline match:{" "}
            {model.multiview.views.map((fit) => `${fit.view} ${fit.outline_iou.toFixed(2)}`).join(", ")}.
            {model.multiview.views.some((fit) => fit.azimuth_offset_deg != null) ? (
              <> Estimated angle offsets: {model.multiview.views
                .filter((fit) => fit.azimuth_offset_deg != null)
                .map((fit) => `${fit.view} ${(fit.azimuth_offset_deg ?? 0).toFixed(1)}°`).join(", ")}.</>
            ) : null}
          </p>
        ) : null}
        {model.hybrid ? (
          <p className="text-xs text-ink-secondary">
            Shape by Hunyuan3D-2mini, aligned to the Stable Fast 3D model; colours from your photo and Stable Fast
            3D.
          </p>
        ) : null}
        {textureMatch ? (
          <p className="text-xs text-ink-secondary">
            Colours come from your photo on the {Math.round(textureMatch.observed_fraction * 100)}% of the surface
            it shows. Hidden sides are generated, colour-matched to the photo, and are not observed.
          </p>
        ) : null}

        {fidelity ? (
          <div className="flex flex-col gap-2">
            <dl className="grid grid-cols-2 gap-x-4 gap-y-1 font-mono text-[11px] text-ink-secondary sm:grid-cols-4">
              <div>
                <dt className="text-ink-muted">Outline overlap</dt>
                <dd>{fidelity.silhouette_iou.toFixed(2)}</dd>
              </div>
              <div>
                <dt className="text-ink-muted">Width vs photo</dt>
                <dd>{fidelity.width_ratio.toFixed(2)}×</dd>
              </div>
              <div>
                <dt className="text-ink-muted">Height vs photo</dt>
                <dd>{fidelity.height_ratio.toFixed(2)}×</dd>
              </div>
              <div>
                <dt className="text-ink-muted">Depth ÷ width</dt>
                <dd>{fidelity.depth_to_width.toFixed(2)}</dd>
              </div>
            </dl>
            <p className="text-[11px] text-ink-muted">
              Measured from the photo&apos;s own viewpoint. It cannot check sides the photo does not show.
            </p>
            {fidelity.advice.length ? (
              <ul className="flex flex-col gap-1.5" aria-label="What would improve this model">
                {fidelity.advice.map((line) => (
                  <li key={line} className="border-l-2 border-copper/70 pl-3 text-xs text-ink-primary">
                    {line}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
      </div>

      <div className="flex flex-col gap-3">
        <h4 className="text-xs font-semibold uppercase tracking-wider text-ink-secondary">
          Placement and real size
        </h4>
        <div className="flex flex-wrap gap-2">
          <Button size="lg" onClick={handleSetFront} disabled={saving}>
            Set Front from view
          </Button>
          {TURNS.map((turn) => (
            <Button
              key={turn.label}
              size="lg"
              variant="ghost"
              disabled={saving}
              onClick={() => setRotation((current) => multiply(axisAngle(turn.axis, turn.degrees), current))}
            >
              {turn.label}
            </Button>
          ))}
        </div>
        <Checkbox
          label="Rest on the floor (for AR placement)"
          checked={onFloor}
          onCheckedChange={setOnFloor}
          disabled={saving}
          className="min-h-[44px] py-3"
        />
        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-medium text-ink-primary">
            PBR surface finish (applied to GLB, USDZ &amp; AR)
          </span>
          <div role="group" aria-label="PBR surface material preset" className="flex flex-wrap gap-1.5">
            {MATERIAL_OPTIONS.map((item) => {
              const active = material === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  disabled={saving}
                  aria-pressed={active}
                  onClick={() => setMaterial(item.id)}
                  className={`min-h-[34px] rounded-[8px] border px-2.5 py-1 text-xs font-medium transition-colors ${
                    active
                      ? "border-copper/60 bg-copper/15 text-copper"
                      : "border-border-subtle bg-obsidian/55 text-ink-secondary hover:text-ink-primary"
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </div>
        </div>
        <SizeControls
          model={model}
          unit={unit}
          lengths={lengths}
          stretch={stretch}
          showDimensions={showDimensions}
          disabled={saving}
          errors={errors}
          countError={countError}
          onUnitChange={handleUnitChange}
          onLengthChange={(axis, text) => setLengths((current) => ({ ...current, [axis]: text }))}
          onStretchChange={setStretch}
          onShowDimensionsChange={onShowDimensionsChange}
        />
        <div className="flex flex-wrap gap-2">
          <Button size="lg" variant="primary" onClick={handleSave} loading={saving} disabled={sizeError}>
            Save placement
          </Button>
          <Button size="lg" variant="ghost" onClick={handleReset} disabled={saving}>
            <RotateCcw aria-hidden="true" className="size-4" />
            Reset to original
          </Button>
          {turned ? <span className="self-center text-[11px] text-ink-muted">Unsaved turns apply on save.</span> : null}
        </div>
        {status ? (
          <div role="status">
            {status.tone === "error" ? (
              <AlertBanner tone="error">{status.text}</AlertBanner>
            ) : (
              <p className="text-xs text-emerald-300">{status.text}</p>
            )}
          </div>
        ) : null}
      </div>
    </section>
  );
}
