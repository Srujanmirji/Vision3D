"use client";

export type PhotoCount = "one" | "four";

const OPTIONS: readonly { id: PhotoCount; label: string }[] = [
  { id: "one", label: "One photo" },
  { id: "four", label: "Four photos" },
];

export interface PhotoCountSwitchProps {
  value: PhotoCount;
  onChange: (value: PhotoCount) => void;
  disabled?: boolean;
}

/** Choose between generating from one photo or from front, left, back and right photos. */
export function PhotoCountSwitch({ value, onChange, disabled = false }: PhotoCountSwitchProps) {
  return (
    <div
      role="group"
      aria-label="Photos to generate from"
      className="mt-3 grid grid-cols-2 rounded-[10px] border border-border-subtle bg-obsidian/60 p-0.5"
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
            className={`min-h-[44px] rounded-[8px] px-3 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-copper disabled:opacity-50 ${
              active ? "bg-copper text-ink-on-copper" : "text-ink-secondary hover:text-ink-primary"
            }`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
