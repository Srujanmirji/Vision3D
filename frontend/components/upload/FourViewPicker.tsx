"use client";

import { useEffect, useId, useMemo, useState, type DragEvent } from "react";
import { ImagePlus, X } from "lucide-react";
import type { FourViews, ViewName } from "@/lib/api";
import { BLUR_THRESHOLD, photoSharpness } from "@/lib/sharpness";

interface ViewSlot { view: ViewName; label: string; hint: string }

const SIDE_SLOTS: readonly ViewSlot[] = [
  { view: "front", label: "Front", hint: "Straight on, at mid-height. Required." },
  { view: "left", label: "Left", hint: "A quarter turn to your left (shows its right side)." },
  { view: "back", label: "Back", hint: "Directly behind." },
  { view: "right", label: "Right", hint: "A quarter turn to your right." },
];
const DETAIL_SLOTS: readonly ViewSlot[] = [
  { view: "top", label: "Top", hint: "Shoot straight down. Keep the front edge at the bottom of the photo." },
  { view: "bottom", label: "Bottom", hint: "Shoot straight at the underside. Keep the front edge at the bottom of the photo." },
];
export const VIEW_SLOTS = [...SIDE_SLOTS, ...DETAIL_SLOTS];
const ACCEPTED = "image/jpeg,image/png,image/webp";

export interface FourViewPickerProps {
  value: FourViews;
  onChange: (next: FourViews) => void;
  disabled?: boolean;
  detailViews?: boolean;
}

export function FourViewPicker({ value, onChange, disabled = false, detailViews = false }: FourViewPickerProps) {
  const baseId = useId();
  const [dragging, setDragging] = useState<ViewName | null>(null);
  const [blurry, setBlurry] = useState<FourViews>({});
  const previews = useMemo(() => {
    const urls: Partial<Record<ViewName, string>> = {};
    for (const { view } of VIEW_SLOTS) {
      const file = value[view];
      if (file) urls[view] = URL.createObjectURL(file);
    }
    return urls;
  }, [value]);
  useEffect(() => () => Object.values(previews).forEach((url) => url && URL.revokeObjectURL(url)), [previews]);
  useEffect(() => {
    let active = true;
    async function checkPhotos() {
      const warnings: FourViews = {};
      for (const { view } of VIEW_SLOTS) {
        if (!active) return;
        const file = value[view];
        if (!file) continue;
        const score = await photoSharpness(file);
        if (score !== null && score < BLUR_THRESHOLD) warnings[view] = file;
      }
      if (active) setBlurry(warnings);
    }
    void checkPhotos();
    return () => { active = false; };
  }, [value]);

  function set(view: ViewName, file: File | undefined) {
    const next = { ...value };
    if (file && file.type.startsWith("image/")) next[view] = file;
    else delete next[view];
    onChange(next);
  }

  function drop(view: ViewName, event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    setDragging(null);
    if (!disabled) set(view, event.dataTransfer.files[0]);
  }

  function renderTiles(slots: readonly ViewSlot[]) {
    return slots.map(({ view, label, hint }) => {
        const id = `${baseId}-${view}`;
        const preview = previews[view];
        const warn = Boolean(value[view]) && blurry[view] === value[view];
        const tile = preview
          ? "border-solid border-copper/50 bg-obsidian"
          : dragging === view
            ? "border-dashed border-copper bg-copper/10"
            : "border-dashed border-border-subtle bg-obsidian/60 hover:border-copper/60";
        return (
          <li key={view} className="flex min-w-0 flex-col gap-1.5">
            <div className="relative">
              <label
                htmlFor={id}
                onDragOver={(event) => {
                  event.preventDefault();
                  setDragging(view);
                }}
                onDragLeave={() => setDragging(null)}
                onDrop={(event) => drop(view, event)}
                className={`flex aspect-square cursor-pointer flex-col items-center justify-center gap-1.5 overflow-hidden rounded-[12px] border text-ink-secondary transition-colors focus-within:ring-2 focus-within:ring-copper focus-within:ring-offset-2 focus-within:ring-offset-panel ${tile} ${disabled ? "pointer-events-none opacity-60" : ""}`}
              >
                {preview ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={preview} alt={`${label} photo`} className="absolute inset-0 h-full w-full object-contain p-2" />
                ) : (
                  <>
                    <ImagePlus aria-hidden="true" className="size-5" />
                    <span className="text-xs">Add photo</span>
                  </>
                )}
                <span className="absolute bottom-2 left-2 rounded-[6px] bg-obsidian/85 px-2 py-0.5 text-[11px] font-medium text-ink-primary">
                  {label}
                  {view === "front" ? " · required" : ""}
                </span>
                <input
                  id={id}
                  type="file"
                  accept={ACCEPTED}
                  className="sr-only"
                  aria-label={`${label} photo${view === "front" ? " (required)" : ""}`}
                  aria-describedby={warn ? `${id}-hint ${id}-blur` : `${id}-hint`}
                  disabled={disabled}
                  onChange={(event) => {
                    set(view, event.target.files?.[0]);
                    event.target.value = "";
                  }}
                />
              </label>
              {preview ? (
                <button
                  type="button"
                  onClick={() => set(view, undefined)}
                  disabled={disabled}
                  aria-label={`Remove ${label.toLowerCase()} photo`}
                  className="absolute top-1 right-1 flex size-11 items-center justify-center rounded-full text-ink-primary focus-visible:outline-2 focus-visible:outline-copper"
                >
                  <span className="flex size-7 items-center justify-center rounded-full bg-obsidian/85">
                    <X aria-hidden="true" className="size-4" />
                  </span>
                </button>
              ) : null}
            </div>
            <p id={`${id}-hint`} className="text-[11px] leading-snug text-ink-secondary">
              {hint}
            </p>
            {warn ? (
              <p id={`${id}-blur`} role="status" className="text-xs leading-snug text-copper">
                Looks blurry - retake?
              </p>
            ) : null}
          </li>
        );
    });
  }

  return (
    <>
      <ul className="grid grid-cols-2 gap-3" aria-label="Side photos">
        {renderTiles(SIDE_SLOTS)}
      </ul>
      {detailViews && (
        <details className="rounded-xl border border-border-subtle bg-obsidian/60">
          <summary className="min-h-11 cursor-pointer rounded-xl px-3 py-3 text-sm font-medium text-ink-primary focus-visible:outline-2 focus-visible:outline-copper">
            Add more angles <span className="text-xs font-normal text-ink-secondary">(optional)</span>
          </summary>
          <div className="space-y-3 px-3 pb-3">
            <p className="text-xs leading-relaxed text-ink-secondary">Add top or bottom photos for more detailed surface colour.</p>
            <ul className="grid grid-cols-2 gap-3" aria-label="Optional top and bottom photos">
              {renderTiles(DETAIL_SLOTS)}
            </ul>
          </div>
        </details>
      )}
    </>
  );
}
