import { afterEach, expect, it, vi } from "vitest";
import { extractWalkaroundKeyframes } from "@/lib/videoFrames";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("waits for a decoded frame before seeking and cleans up if extraction is cancelled", async () => {
  const video = document.createElement("video");
  let readiness = HTMLMediaElement.HAVE_METADATA as number;
  const seek = vi.fn();
  const context = {};
  Object.defineProperties(video, {
    readyState: { get: () => readiness },
    currentTime: { get: () => 0, set: seek },
    duration: { value: 4 },
    videoWidth: { value: 360 },
    videoHeight: { value: 480 },
  });
  vi.spyOn(document, "createElement").mockReturnValueOnce(video);
  vi.spyOn(video, "play").mockResolvedValue();
  vi.spyOn(video, "pause").mockImplementation(() => {});
  vi.spyOn(video, "load").mockImplementation(() => {});
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(context as CanvasRenderingContext2D);
  const createObjectURL = vi.fn(() => "blob:video");
  const revokeObjectURL = vi.fn();
  vi.stubGlobal("URL", { createObjectURL, revokeObjectURL });

  const controller = new AbortController();
  const extraction = extractWalkaroundKeyframes(
    new File(["fixture"], "camera.mov", { type: "application/octet-stream" }),
    4,
    { signal: controller.signal },
  );
  const cancelled = expect(extraction).rejects.toMatchObject({ name: "AbortError" });
  try {
    expect(video.isConnected).toBe(true);
    expect(createObjectURL).toHaveBeenCalledWith(expect.objectContaining({ type: "video/quicktime" }));
    video.dispatchEvent(new Event("loadedmetadata"));
    await Promise.resolve();
    expect(seek).not.toHaveBeenCalled();

    readiness = HTMLMediaElement.HAVE_CURRENT_DATA;
    video.dispatchEvent(new Event("loadeddata"));
    await Promise.resolve();
    expect(seek).toHaveBeenCalledOnce();
  } finally {
    controller.abort();
    await cancelled;
  }
  expect(video.isConnected).toBe(false);
  expect(revokeObjectURL).toHaveBeenCalledWith("blob:video");
});
