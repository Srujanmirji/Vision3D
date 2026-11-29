import type { ViewName } from "./api";
import { BLUR_THRESHOLD, laplacianVariance } from "./sharpness";

// Looking down at a counter-clockwise turn, a fixed camera sees the model's -X side first.
export const GUIDED_SIDES = ["front", "right", "back", "left"] as const;
export type GuidedObject = "round" | "box";

export const VIEW_LABELS: Record<ViewName, string> = {
  front: "Front", right: "Right", back: "Back", left: "Left", top: "Top", bottom: "Bottom",
};

export function shotInstruction(view: ViewName, object: GuidedObject): string {
  if (view === "top") return "Aim straight down. Keep the front edge at the bottom of the frame.";
  if (view === "bottom") return "Aim straight at the underside. Keep the front edge at the bottom and your hands out of the frame.";
  if (view === "front") {
    return object === "round" ? "Face the label towards the camera and centre the bottle."
      : "Aim squarely at the front panel. Keep all four corners inside the frame.";
  }
  const turn = `Turn the sheet counter-clockwise one quarter until ${VIEW_LABELS[view]} reaches the fixed pointer.`;
  return object === "box" ? `${turn} Keep the camera square to the panel.` : turn;
}

export interface SceneFrame {
  fingerprint: Float32Array;
  sharpness: number;
}

interface Settling {
  reference: Float32Array;
  since: number;
  sampledAt: number;
}

export type CaptureCue = "steady" | "sharp" | 3 | 2 | 1 | "capture";

export function sceneChanged(reference: Float32Array, next: Float32Array): boolean {
  if (!reference.length || reference.length !== next.length) return true;
  let shift = 0;
  for (let i = 0; i < reference.length; i++) shift += next[i]! - reference[i]!;
  shift /= reference.length;
  let changed = 0;
  for (let i = 0; i < reference.length; i++) {
    if (Math.abs(next[i]! - reference[i]! - shift) > 12) changed++;
  }
  return changed / reference.length > 0.02;
}

export function advanceCapture(previous: Settling | null, sample: SceneFrame, now: number): {
  memory: Settling | null;
  cue: CaptureCue;
} {
  if (sample.sharpness < BLUR_THRESHOLD) return { memory: null, cue: "sharp" };
  if (!previous || now - previous.sampledAt > 500 || sceneChanged(previous.reference, sample.fingerprint)) {
    return { memory: { reference: sample.fingerprint, since: now, sampledAt: now }, cue: "steady" };
  }
  const elapsed = now - previous.since;
  const cue = elapsed < 1000 ? "steady" : elapsed < 2000 ? 3 : elapsed < 3000 ? 2 : elapsed < 4000 ? 1 : "capture";
  return { memory: { ...previous, sampledAt: now }, cue };
}

export function sampleScene(video: HTMLVideoElement, canvas: HTMLCanvasElement): SceneFrame | null {
  if (!video.videoWidth || !video.videoHeight || video.readyState < 2) return null;
  const scale = 512 / Math.max(video.videoWidth, video.videoHeight);
  const width = Math.round(video.videoWidth * scale);
  const height = Math.round(video.videoHeight * scale);
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return null;
  ctx.drawImage(video, 0, 0, width, height);
  const { data } = ctx.getImageData(0, 0, width, height);
  const gray = new Float32Array(width * height);
  for (let i = 0; i < gray.length; i++) {
    gray[i] = 0.2126 * data[4 * i]! + 0.7152 * data[4 * i + 1]! + 0.0722 * data[4 * i + 2]!;
  }
  // Downsample temporal samples over the full frame to catch a hand entering from any edge.
  const fingerprint = new Float32Array(64 * 48);
  for (let y = 0; y < 48; y++) for (let x = 0; x < 64; x++) {
    const row = Math.floor((y + 0.5) * height / 48);
    const col = Math.floor((x + 0.5) * width / 64);
    fingerprint[y * 64 + x] = gray[row * width + col]!;
  }
  const sharpness = laplacianVariance(gray, width, height);
  return sharpness === null ? null : { fingerprint, sharpness };
}

export async function captureFrame(video: HTMLVideoElement, view: ViewName): Promise<File> {
  const canvas = document.createElement("canvas");
  const scale = Math.min(1, 1600 / Math.max(video.videoWidth, video.videoHeight));
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  const ctx = canvas.getContext("2d");
  if (!ctx || !canvas.width || !canvas.height || video.readyState < 2) throw new Error("Wait for the camera preview.");
  ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.92));
  if (!blob) throw new Error("The camera photo could not be saved. Try again.");
  return new File([blob], `${view}.jpg`, { type: "image/jpeg" });
}

export function cameraRoll(beta: number, gamma: number, screenAngle: number): number | null {
  const x = -Math.cos(beta * Math.PI / 180) * Math.sin(gamma * Math.PI / 180);
  const y = Math.sin(beta * Math.PI / 180);
  if (Math.hypot(x, y) < 0.2) return null;
  const roll = Math.atan2(x, y) * 180 / Math.PI;
  // A horizon line has the same tilt when the device is held upside down.
  return ((roll + screenAngle + 270) % 180) - 90;
}
