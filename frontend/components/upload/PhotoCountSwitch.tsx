"use client";

export type PhotoCount = "one" | "four" | "guided";

const OPTIONS: readonly { id: PhotoCount; label: string }[] = [
  { id: "one", label: "One photo" },
  { id: "four", label: "Four photos" },
  { id: "guided", label: "Guided Capture" },
];

export interface PhotoCountSwitchProps {
  value: PhotoCount;
  onChange: (value: PhotoCount) => void;
  disabled?: boolean;
}

/** Choose how to supply the reconstruction photos. */
export function PhotoCountSwitch({ value, onChange, disabled = false }: PhotoCountSwitchProps) {
  return (
    <div
      role="group"
      aria-label="Photos to generate from"
      className="mt-3 grid grid-cols-3 rounded-[10px] border border-border-subtle bg-obsidian/60 p-0.5"
    >
      {OPTIONS.map((option) => {
        const active = value === option.id;
        return (
          <button
            key={option.id}
            type="button"
            aria-pressed={active}
            disabled={disabled}
            onClick={() => onChange(option.id)}
            className="min-h-11 rounded-lg px-1.5 py-1 text-xs font-medium text-ink-secondary transition-colors hover:text-ink-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-copper disabled:opacity-50 aria-pressed:bg-copper aria-pressed:text-ink-on-copper"
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
