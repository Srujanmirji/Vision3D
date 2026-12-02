import { laplacianVariance } from "./sharpness";

export interface ScoredCandidate<T> {
  sector: number;
  sharpness: number;
  item: T;
}

/**
 * Deterministic angular/temporal sector selector: picks the highest-sharpness frame
 * inside each of `sectorCount` sectors along a walk-around video clip.
 */
export function selectSharpSectorFrames<T>(
  candidates: readonly ScoredCandidate<T>[],
  sectorCount: number,
): { item: T; sharpness: number }[] {
  const results: { item: T; sharpness: number }[] = [];
  for (let s = 0; s < sectorCount; s++) {
    let best: ScoredCandidate<T> | null = null;
    for (const entry of candidates) {
      if (entry.sector !== s) continue;
      if (!best || entry.sharpness > best.sharpness) {
        best = entry;
      }
    }
    if (best) {
      results.push({ item: best.item, sharpness: best.sharpness });
    }
  }
  return results;
}

const ACCEPTED_VIDEO_EXTENSIONS = [".mp4", ".mov", ".webm", ".m4v"];
const VIDEO_TYPES: Record<string, string> = {
  mov: "video/quicktime",
  mp4: "video/mp4",
  m4v: "video/mp4",
  webm: "video/webm",
};
const MAX_FRAME_EDGE = 1280;
const SCORE_EDGE = 448;

function isVideoFile(file: File): boolean {
  if (file.type.startsWith("video/")) return true;
  const lower = file.name.toLowerCase();
  return ACCEPTED_VIDEO_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

function videoSource(file: File): Blob {
  if (file.type.startsWith("video/") && file.type !== "video/x-quicktime") return file;
  const type = VIDEO_TYPES[file.name.toLowerCase().split(".").pop() ?? ""];
  return type ? file.slice(0, file.size, type) : file;
}

function waitForVideoFrame(
  video: HTMLVideoElement,
  ready: () => boolean,
  start: () => void,
  message: string,
  signal?: AbortSignal,
): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException("Cancelled", "AbortError"));
      return;
    }
    const events = ["loadeddata", "canplay", "seeked", "timeupdate"];
    const cleanup = () => {
      window.clearTimeout(timeout);
      window.clearInterval(poll);
      events.forEach((event) => video.removeEventListener(event, check));
      video.removeEventListener("error", onError);
      signal?.removeEventListener("abort", onAbort);
    };
    const check = () => {
      if (!ready()) return;
      cleanup();
      resolve();
    };
    const onError = () => {
      cleanup();
      reject(new Error(message));
    };
    const onAbort = () => {
      cleanup();
      reject(new DOMException("Cancelled", "AbortError"));
    };
    const timeout = window.setTimeout(onError, 15000);
    const poll = window.setInterval(check, 100);
    events.forEach((event) => video.addEventListener(event, check));
    video.addEventListener("error", onError, { once: true });
    signal?.addEventListener("abort", onAbort, { once: true });
    try {
      start();
      check();
    } catch (error) {
      cleanup();
      reject(error);
    }
  });
}

function canvasToJpegFile(canvas: HTMLCanvasElement, filename: string): Promise<File> {
  return new Promise<File>((resolve, reject) => {
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          reject(new Error("Could not encode extracted video frame."));
          return;
        }
        resolve(new File([blob], filename, { type: "image/jpeg" }));
      },
      "image/jpeg",
      0.92,
    );
  });
}

/**
 * Extract `targetCount` sharp, evenly spaced walk-around keyframes in the browser
 * (e.g. 4 quarter-turn views for Hunyuan3D-2mv, or 24–36 frames for Apple Object Capture).
 */
export async function extractWalkaroundKeyframes(
  videoFile: File,
  targetCount: number,
  options?: {
    oversample?: number;
    onProgress?: (completed: number, total: number) => void;
    signal?: AbortSignal;
  },
): Promise<{ files: File[]; sharpnessScores: number[] }> {
  if (!isVideoFile(videoFile)) {
    throw new Error("Choose an MP4, MOV, or WebM walk-around video clip.");
  }
  const oversample = options?.oversample ?? (targetCount <= 6 ? 3 : 2);
  const url = URL.createObjectURL(videoSource(videoFile));
  const video = document.createElement("video");
  video.muted = true;
  video.playsInline = true;
  video.preload = "auto";
  video.tabIndex = -1;
  video.setAttribute("aria-hidden", "true");
  // Keep the decoder attached to the document for WebKit without adding visible playback controls.
  video.style.cssText = "position:fixed;left:-2px;bottom:0;width:1px;height:1px;pointer-events:none";
  document.body.append(video);
  try {
    await waitForVideoFrame(
      video,
      () => video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA,
      () => {
        video.src = url;
        // On iOS, preloading can stop after metadata until playback is requested.
        void video.play().catch(() => {});
      },
      "This browser could not open the clip. Try an H.264 MP4 video, or add photos manually.",
      options?.signal,
    );
    video.pause();

    const duration = video.duration;
    if (!Number.isFinite(duration) || duration < 1.2) {
      throw new Error("Record at least a 2-second walk-around video around the object.");
    }
    if (video.videoWidth < 64 || video.videoHeight < 64) {
      throw new Error("Video dimensions are too small for 3D reconstruction.");
    }

    const exportScale = Math.min(1, MAX_FRAME_EDGE / Math.max(video.videoWidth, video.videoHeight));
    const exportW = Math.max(16, Math.round(video.videoWidth * exportScale));
    const exportH = Math.max(16, Math.round(video.videoHeight * exportScale));
    const exportCanvas = document.createElement("canvas");
    exportCanvas.width = exportW;
    exportCanvas.height = exportH;
    const exportCtx = exportCanvas.getContext("2d", { willReadFrequently: true });

    const scoreScale = Math.min(1, SCORE_EDGE / Math.max(video.videoWidth, video.videoHeight));
    const scoreW = Math.max(16, Math.round(video.videoWidth * scoreScale));
    const scoreH = Math.max(16, Math.round(video.videoHeight * scoreScale));
    const scoreCanvas = document.createElement("canvas");
    scoreCanvas.width = scoreW;
    scoreCanvas.height = scoreH;
    const scoreCtx = scoreCanvas.getContext("2d", { willReadFrequently: true });

    if (!exportCtx || !scoreCtx) {
      throw new Error("Canvas frame extraction is unavailable in this browser.");
    }

    const usableStart = duration * 0.03;
    const usableSpan = duration * 0.94;
    const totalSamples = targetCount * oversample;
    const candidates: ScoredCandidate<File>[] = [];

    for (let s = 0; s < targetCount; s++) {
      for (let k = 0; k < oversample; k++) {
        const index = s * oversample + k;
        const frac = (index + 0.5) / totalSamples;
        const timestamp = usableStart + frac * usableSpan;
        await waitForVideoFrame(
          video,
          () => !video.seeking && video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA
            && Math.abs(video.currentTime - timestamp) < 0.1,
          () => { video.currentTime = timestamp; },
          "The clip opened, but a frame could not be read. Try a shorter clip or add photos manually.",
          options?.signal,
        );

        scoreCtx.drawImage(video, 0, 0, scoreW, scoreH);
        const { data } = scoreCtx.getImageData(0, 0, scoreW, scoreH);
        const gray = new Float32Array(scoreW * scoreH);
        for (let i = 0; i < gray.length; i++) {
          gray[i] = 0.2126 * data[4 * i]! + 0.7152 * data[4 * i + 1]! + 0.0722 * data[4 * i + 2]!;
        }
        const sharpness = laplacianVariance(gray, scoreW, scoreH) ?? 0;

        exportCtx.drawImage(video, 0, 0, exportW, exportH);
        const frameFile = await canvasToJpegFile(
          exportCanvas,
          `walkaround-${String(s + 1).padStart(2, "0")}-${k + 1}.jpg`,
        );
        candidates.push({ sector: s, sharpness, item: frameFile });
        options?.onProgress?.(index + 1, totalSamples);
      }
    }

    const picked = selectSharpSectorFrames(candidates, targetCount);
    return {
      files: picked.map((entry, idx) =>
        new File([entry.item], `frame-${String(idx + 1).padStart(2, "0")}.jpg`, {
          type: "image/jpeg",
        }),
      ),
      sharpnessScores: picked.map((entry) => Math.round(entry.sharpness)),
    };
  } finally {
    video.pause();
    video.removeAttribute("src");
    video.remove();
    video.load();
    URL.revokeObjectURL(url);
  }
}
