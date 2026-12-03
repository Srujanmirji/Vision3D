"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Film } from "lucide-react";
import { AlertBanner, Button } from "@/components/ui";
import { formatUserError, type FourViews } from "@/lib/api";
import { extractWalkaroundKeyframes } from "@/lib/videoFrames";

interface FourViewVideoPickerProps {
  disabled?: boolean;
  onExtract: (views: FourViews) => void;
  onExtractingChange: (extracting: boolean) => void;
}

export function FourViewVideoPicker({ disabled, onExtract, onExtractingChange }: FourViewVideoPickerProps) {
  const instructionId = useId();
  const input = useRef<HTMLInputElement>(null);
  const operation = useRef<AbortController | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [message, setMessage] = useState<{ error: boolean; text: string } | null>(null);
  useEffect(() => () => operation.current?.abort(), []);

  async function extract(file?: File) {
    if (!file || operation.current || disabled) return;
    const controller = new AbortController();
    operation.current = controller;
    setExtracting(true);
    onExtractingChange(true);
    setMessage(null);
    try {
      const { files: [front, right, back, left] } = await extractWalkaroundKeyframes(file, 4, {
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      if (!front || !right || !back || !left) throw new Error("Could not extract all four views. Try another video.");
      onExtract({ front, right, back, left });
      setMessage({ error: false, text: "Four frames added. Check each side and replace any frame that shows the wrong angle." });
    } catch (failure) {
      if (!controller.signal.aborted) setMessage({ error: true, text: formatUserError(failure).message });
    } finally {
      operation.current = null;
      if (!controller.signal.aborted) {
        setExtracting(false);
        onExtractingChange(false);
      }
    }
  }

  return (
    <div className="grid gap-2">
      <input
        ref={input}
        type="file"
        accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm"
        className="sr-only"
        aria-label="Choose a walk-around video"
        tabIndex={-1}
        disabled={disabled || extracting}
        onChange={(event) => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = "";
          void extract(file);
        }}
      />
      <Button
        size="lg"
        variant="secondary"
        loading={extracting}
        disabled={disabled}
        aria-describedby={instructionId}
        onClick={() => input.current?.click()}
      >
        <Film aria-hidden="true" className="size-4 text-copper" />
        {extracting ? "Extracting video frames…" : "Extract 4 views from video"}
      </Button>
      <p id={instructionId} className="text-xs leading-relaxed text-ink-secondary">
        Choose a clip that starts at the front and follows Front, Right, Back, Left at a steady pace.
      </p>
      {message?.error ? <AlertBanner tone="error">{message.text}</AlertBanner> : message ? (
        <p role="status" className="text-xs text-ink-secondary">{message.text}</p>
      ) : null}
    </div>
  );
}
