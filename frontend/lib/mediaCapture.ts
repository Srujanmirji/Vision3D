import type { ModelViewerElement } from "@/types/model-viewer";

function findRenderCanvas(stage: HTMLElement | null): {
  viewer: ModelViewerElement | null;
  canvas: HTMLCanvasElement | null;
} {
  if (!stage) return { viewer: null, canvas: null };
  const viewer = (
    stage.tagName.toLowerCase() === "model-viewer"
      ? stage
      : stage.querySelector("model-viewer")
  ) as ModelViewerElement | null;
  if (viewer?.shadowRoot) {
    const shadowCanvas = viewer.shadowRoot.querySelector("canvas");
    if (shadowCanvas) return { viewer, canvas: shadowCanvas };
  }
  return { viewer, canvas: stage.querySelector("canvas") };
}

/** Capture a high-resolution PNG snapshot of the currently rendered 3D viewport. */
export async function captureViewportSnapshot(stage: HTMLElement | null): Promise<Blob> {
  const { viewer, canvas } = findRenderCanvas(stage);
  const viewerWithBlob = viewer as (ModelViewerElement & {
    toBlob?: (options?: { idealAspect?: boolean; mimeType?: string }) => Promise<Blob>;
  }) | null;
  if (viewerWithBlob?.toBlob) {
    return viewerWithBlob.toBlob({ idealAspect: true, mimeType: "image/png" });
  }
  if (!canvas) {
    throw new Error("Switch to an active 3D view before capturing a snapshot.");
  }
  return new Promise<Blob>((resolve, reject) => {
    canvas.toBlob((blob) => {
      if (blob) resolve(blob);
      else reject(new Error("Could not encode the viewport canvas as PNG."));
    }, "image/png");
  });
}

function supportedRecorderMime(): string {
  if (typeof MediaRecorder === "undefined") return "";
  for (const candidate of [
    "video/webm;codecs=vp9",
    "video/webm;codecs=vp8",
    "video/webm",
  ]) {
    if (MediaRecorder.isTypeSupported(candidate)) return candidate;
  }
  return "";
}

/** Record a smooth 360° turntable spin (.webm) directly from the live 3D WebGL canvas. */
export async function recordTurntableVideo(
  stage: HTMLElement | null,
  options?: {
    durationMs?: number;
    fps?: number;
    onProgress?: (percent: number) => void;
    signal?: AbortSignal;
  },
): Promise<Blob> {
  const durationMs = options?.durationMs ?? 4800;
  const fps = options?.fps ?? 30;
  const { viewer, canvas } = findRenderCanvas(stage);
  if (!canvas || typeof canvas.captureStream !== "function" || typeof MediaRecorder === "undefined") {
    throw new Error("360° video recording is not supported in this browser.");
  }

  const mimeType = supportedRecorderMime();
  const stream = canvas.captureStream(fps);
  const recorder = mimeType
    ? new MediaRecorder(stream, { mimeType, videoBitsPerSecond: 4_500_000 })
    : new MediaRecorder(stream);
  const chunks: BlobPart[] = [];

  recorder.ondataavailable = (event) => {
    if (event.data && event.data.size > 0) chunks.push(event.data);
  };

  const initialOrbit = viewer?.getCameraOrbit?.();
  const prevOrbitAttr = viewer?.cameraOrbit;
  const prevDecay = viewer?.interpolationDecay;
  if (viewer && initialOrbit) {
    viewer.interpolationDecay = 1;
  }

  return new Promise<Blob>((resolve, reject) => {
    let rafId = 0;
    let settled = false;

    const cleanup = () => {
      cancelAnimationFrame(rafId);
      for (const track of stream.getTracks()) track.stop();
      if (viewer) {
        if (typeof prevDecay === "number") viewer.interpolationDecay = prevDecay;
        if (prevOrbitAttr) viewer.cameraOrbit = prevOrbitAttr;
      }
    };

    const onAbort = () => {
      if (settled) return;
      settled = true;
      if (recorder.state !== "inactive") recorder.stop();
      cleanup();
      reject(new DOMException("Recording cancelled.", "AbortError"));
    };

    options?.signal?.addEventListener("abort", onAbort, { once: true });

    recorder.onerror = () => {
      if (settled) return;
      settled = true;
      options?.signal?.removeEventListener("abort", onAbort);
      cleanup();
      reject(new Error("Browser video recorder encountered an error."));
    };

    recorder.onstop = () => {
      options?.signal?.removeEventListener("abort", onAbort);
      cleanup();
      if (settled) return;
      settled = true;
      const blob = new Blob(chunks, { type: mimeType || "video/webm" });
      if (blob.size === 0) {
        reject(new Error("Recorded turntable video was empty."));
        return;
      }
      options?.onProgress?.(100);
      resolve(blob);
    };

    recorder.start(200);
    const startedAt = performance.now();

    const step = (now: number) => {
      if (settled) return;
      const elapsed = now - startedAt;
      const progress = Math.min(1, elapsed / durationMs);
      options?.onProgress?.(Math.round(progress * 100));
      if (viewer && initialOrbit) {
        const theta = initialOrbit.theta + progress * Math.PI * 2;
        viewer.cameraOrbit = `${theta.toFixed(4)}rad ${initialOrbit.phi.toFixed(4)}rad ${initialOrbit.radius.toFixed(4)}m`;
        viewer.jumpCameraToGoal?.();
      }
      if (progress >= 1) {
        if (recorder.state !== "inactive") recorder.stop();
        return;
      }
      rafId = requestAnimationFrame(step);
    };

    rafId = requestAnimationFrame(step);
  });
}
