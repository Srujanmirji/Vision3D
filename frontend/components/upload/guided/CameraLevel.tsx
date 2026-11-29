"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui";
import { cameraRoll } from "@/lib/guidedCapture";

type OrientationWithPermission = typeof DeviceOrientationEvent & {
  requestPermission?: () => Promise<"granted" | "denied">;
};

export function CameraLevel() {
  const [enabled, setEnabled] = useState(false);
  const [roll, setRoll] = useState<number | null>(null);
  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => {
    if (!enabled) return;
    const timeout = window.setTimeout(() => setUnavailable(true), 3000);
    function update(event: DeviceOrientationEvent) {
      if (event.beta === null || event.gamma === null) return;
      window.clearTimeout(timeout);
      const angle = window.screen.orientation?.angle ?? window.orientation ?? 0;
      setRoll(cameraRoll(event.beta, event.gamma, angle));
    }
    window.addEventListener("deviceorientation", update);
    return () => {
      window.clearTimeout(timeout);
      window.removeEventListener("deviceorientation", update);
    };
  }, [enabled]);

  async function enable() {
    try {
      if (typeof DeviceOrientationEvent === "undefined") {
        setUnavailable(true);
        return;
      }
      const Device = DeviceOrientationEvent as OrientationWithPermission;
      if (Device.requestPermission && await Device.requestPermission() !== "granted") {
        setUnavailable(true);
        return;
      }
      setEnabled(true);
    } catch {
      setUnavailable(true);
    }
  }

  if (unavailable) return <p className="text-xs text-ink-secondary">Level unavailable. Use the framing lines to align your shot.</p>;
  if (!enabled) return <Button size="lg" variant="ghost" onClick={() => void enable()}>Enable level</Button>;
  if (roll === null) return <p className="text-xs text-ink-secondary">Hold the phone upright for the level indicator.</p>;
  const level = Math.abs(roll) <= 3;
  return (
    <div className="flex items-center gap-3 text-xs text-ink-primary">
      <span className="relative grid h-7 w-16 place-items-center" aria-hidden="true">
        <span className="absolute h-px w-full bg-ink-secondary" />
        <span className="absolute h-0.5 w-10 bg-copper" style={{ transform: `rotate(${-roll}deg)` }} />
      </span>
      <span>{level ? "Level" : `${Math.round(Math.abs(roll))}° tilt`}</span>
    </div>
  );
}
