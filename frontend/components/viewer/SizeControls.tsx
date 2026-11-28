"use client";

import { Ruler } from "lucide-react";
import { Checkbox, Select, TextInput } from "@/components/ui";
import type { MeasuredAxis, ModelAsset, SizeUnit } from "@/lib/api";
import { AXES, SIZE_UNITS, formatLength } from "@/lib/placement";

export type SideLengths = Record<MeasuredAxis, string>;

const AXIS_LABEL: Record<MeasuredAxis, string> = { width: "Width", height: "Height", depth: "Depth" };
const MIN_METRES = 0.002;
const MAX_METRES = 50;

export interface SizeControlsProps {
  model: ModelAsset;
  unit: SizeUnit;
  lengths: SideLengths;
  stretch: boolean;
  showDimensions: boolean;
  disabled: boolean;
  errors: Partial<Record<MeasuredAxis, string>>;
  countError: string | null;
  onUnitChange: (unit: SizeUnit) => void;
  onLengthChange: (axis: MeasuredAxis, text: string) => void;
  onStretchChange: (on: boolean) => void;
  onShowDimensionsChange: (on: boolean) => void;
}

/** Validate typed side lengths (already converted to metres); NaN means unparseable. */
export function validateLengths(
  metres: Record<MeasuredAxis, number | null>,
  stretch: boolean,
): { errors: Partial<Record<MeasuredAxis, string>>; countError: string | null } {
  const errors: Partial<Record<MeasuredAxis, string>> = {};
  for (const axis of AXES) {
    const value = metres[axis];
    if (value === null) continue;
    if (!Number.isFinite(value)) errors[axis] = "Enter a positive number.";
    else if (value < MIN_METRES || value > MAX_METRES) errors[axis] = "Enter a size between 2 mm and 50 m.";
  }
  const filled = AXES.filter((axis) => metres[axis] !== null).length;
  const countError =
    filled > 1 && !stretch
      ? "One measured side scales the whole model evenly. To match several sides exactly, turn on independent sides."
      : null;
  return { errors, countError };
}

export function SizeControls({
  model,
  unit,
  lengths,
  stretch,
  showDimensions,
  disabled,
  errors,
  countError,
  onUnitChange,
  onLengthChange,
  onStretchChange,
  onShowDimensionsChange,
}: SizeControlsProps) {
  const measured = model.measured_dimensions_m;
  const measuredAxes = model.measured_axes ?? [];

  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-[160px_minmax(0,1fr)]">
        <Select
          label="Units"
          options={SIZE_UNITS.map(({ value, label }) => ({ value, label }))}
          value={unit}
          onChange={(event) => onUnitChange(event.target.value as SizeUnit)}
          disabled={disabled}
        />
        <p className="self-end pb-2 text-xs text-ink-secondary">
          Measure the real object and enter any side. Leave the others blank.
        </p>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {AXES.map((axis) => (
          <TextInput
            key={axis}
            label={`${AXIS_LABEL[axis]} (${unit})`}
            inputMode="decimal"
            placeholder="Not measured"
            value={lengths[axis]}
            onChange={(event) => onLengthChange(axis, event.target.value)}
            error={errors[axis] ?? null}
            disabled={disabled}
          />
        ))}
      </div>
      <Checkbox
        label="Match each measured side independently (stretches the model)"
        checked={stretch}
        onCheckedChange={onStretchChange}
        disabled={disabled}
        className="min-h-[44px] py-3"
      />
      {countError ? <p className="text-xs text-red-300">{countError}</p> : null}

      <div className="flex flex-col gap-1 text-xs text-ink-secondary" aria-live="polite">
        <p className="flex items-center gap-1.5 font-medium text-ink-primary">
          <Ruler aria-hidden="true" className="size-3.5" />
          Saved size
        </p>
        {measured ? (
          <dl className="grid grid-cols-3 gap-2 font-mono text-[11px]">
            {AXES.map((axis, index) => (
              <div key={axis}>
                <dt className="text-ink-muted">{AXIS_LABEL[axis]}</dt>
                <dd className="text-ink-primary">{formatLength(measured[index]!, model.placement?.unit ?? unit)}</dd>
                <dd className="text-ink-muted">{measuredAxes.includes(axis) ? "measured" : "estimated"}</dd>
              </div>
            ))}
          </dl>
        ) : (
          <p>Not measured. The model&apos;s units are not real sizes, so AR size will not match the object.</p>
        )}
      </div>
      <Checkbox
        label="Show dimensions in the viewer"
        checked={showDimensions}
        onCheckedChange={onShowDimensionsChange}
        className="min-h-[44px] py-3"
      />
    </div>
  );
}
