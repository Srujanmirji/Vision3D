"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Camera } from "lucide-react";
import { AlertBanner, Button } from "@/components/ui";
import type { ViewName } from "@/lib/api";
import { advanceCapture, captureFrame, sampleScene, type CaptureCue } from "@/lib/guidedCapture";
import { CameraLevel } from "./CameraLevel";

export type Framing = { left: number; top: number; width: number; height: number };

const DEFAULT_FRAMING: Framing = { left: 20, top: 12, width: 60, height: 76 };

interface Props {
  view: ViewName;
  reviewing: boolean;
  previousPhoto?: string;
  framing?: Framing;
  onPhoto: (file: File) => void;
}

export function GuidedCamera({ view, reviewing, previousPhoto, framing = DEFAULT_FRAMING, onPhoto }: Props) {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const request = useRef(0);
  const taking = useRef(false);
  const [status, setStatus] = useState<"off" | "starting" | "on">("off");
  const [ready, setReady] = useState(false);
  const [armed, setArmed] = useState(false);
  const [cue, setCue] = useState<CaptureCue>("steady");
  const [aspect, setAspect] = useState(4 / 3);
  const [error, setError] = useState<string | null>(null);

  const release = useCallback(() => {
    request.current++;
    stream.current?.getTracks().forEach((track) => track.stop());
    stream.current = null;
  }, []);

  const stop = useCallback(() => {
    release();
    if (video.current) video.current.srcObject = null;
    setArmed(false);
    setReady(false);
    setStatus("off");
  }, [release]);

  useEffect(() => {
    const pause = () => { if (document.hidden) stop(); };
    document.addEventListener("visibilitychange", pause);
    return () => {
      document.removeEventListener("visibilitychange", pause);
      release();
    };
  }, [release, stop]);

  useEffect(() => {
    const element = video.current;
    if (reviewing || status !== "on" || !element?.paused) return;
    const generation = request.current;
    void element.play().catch(() => {
      if (request.current !== generation) return;
      stop();
      setError("The camera paused. Start it again to take the next photo.");
    });
  }, [reviewing, status, stop]);

  async function start() {
    const generation = ++request.current;
    setError(null);
    setStatus("starting");
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("Live camera needs a supported browser on HTTPS.");
      const media = await navigator.mediaDevices.getUserMedia({
        audio: false, video: { facingMode: { ideal: "environment" }, width: { ideal: 1600 }, height: { ideal: 1200 } },
      });
      const element = video.current;
      if (request.current !== generation || !element) {
        media.getTracks().forEach((track) => track.stop());
        return;
      }
      stream.current = media;
      element.srcObject = media;
      await element.play();
      if (request.current === generation) setStatus("on");
    } catch (failure) {
      if (request.current !== generation) return;
      stop();
      setError(failure instanceof DOMException && failure.name === "NotAllowedError"
        ? "Camera access was denied. Allow access in your browser or use your own photos."
        : failure instanceof Error ? failure.message : "Camera unavailable. Use your own photos.");
    }
  }

  const shoot = useCallback(async () => {
    if (!video.current || taking.current || reviewing) return;
    const generation = request.current;
    taking.current = true;
    setArmed(false);
    setError(null);
    try {
      const file = await captureFrame(video.current, view);
      if (request.current === generation) onPhoto(file);
    } catch (failure) {
      if (request.current === generation) {
        setError(failure instanceof Error ? failure.message : "Could not take the photo. Try again.");
      }
    } finally {
      taking.current = false;
    }
  }, [onPhoto, reviewing, view]);

  useEffect(() => {
    if (!armed || reviewing || status !== "on") return;
    let memory: Parameters<typeof advanceCapture>[0] = null;
    let lastFrameTime = -1;
    const canvas = document.createElement("canvas");
    const timer = window.setInterval(() => {
      try {
        const element = video.current;
        if (document.hidden || !element || element.currentTime === lastFrameTime) return;
        lastFrameTime = element.currentTime;
        const frame = sampleScene(element, canvas);
        if (!frame) {
          memory = null;
          setCue("steady");
          return;
        }
        const next = advanceCapture(memory, frame, performance.now());
        memory = next.memory;
        setCue(next.cue);
        if (next.cue === "capture") {
          window.clearInterval(timer);
          void shoot();
        }
      } catch {
        setArmed(false);
        setError("Auto-capture could not read the camera. Use the manual shutter.");
      }
    }, 125);
    return () => window.clearInterval(timer);
  }, [armed, reviewing, shoot, status]);

  const message = cue === "steady" ? "Waiting for the scene to settle…" : cue === "sharp"
    ? "Waiting for a sharp image…" : cue === "capture" ? "Taking photo…" : `Taking photo in ${cue}`;

  return (
    <section hidden={reviewing} className="space-y-3" aria-label="Guided camera">
      <div
        className="relative mx-auto overflow-hidden rounded-xl border border-border-subtle bg-obsidian"
        style={{ aspectRatio: aspect, maxWidth: `calc(44dvh * ${aspect})` }}
      >
        <video
          ref={video} muted playsInline autoPlay
          aria-label="Live camera preview"
          className="absolute inset-0 h-full w-full object-contain"
          onLoadedMetadata={(event) => {
            const { videoWidth, videoHeight } = event.currentTarget;
            if (videoWidth && videoHeight) setAspect(videoWidth / videoHeight);
          }}
          onCanPlay={() => setReady(true)}
        />
        {status === "on" ? (
          <>
            {previousPhoto ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={previousPhoto} alt="" className="pointer-events-none absolute inset-0 h-full w-full object-contain opacity-25" />
            ) : null}
            <div
              aria-hidden="true" className="pointer-events-none absolute rounded-md border-2 border-copper"
              style={{ left: `${framing.left}%`, top: `${framing.top}%`, width: `${framing.width}%`, height: `${framing.height}%` }}
            />
            {typeof cue === "number" && armed ? (
              <div aria-hidden="true" className="pointer-events-none absolute inset-0 grid place-items-center text-4xl font-semibold text-ink-primary">
                <span className="rounded-full bg-obsidian px-4 py-1 tabular-nums">{cue}</span>
              </div>
            ) : null}
          </>
        ) : (
          <div className="absolute inset-0 grid place-items-center">
            <Button size="lg" variant="primary" loading={status === "starting"} onClick={() => void start()}>
              <Camera aria-hidden="true" className="size-4" />
              {status === "starting" ? "Starting camera…" : "Start camera"}
            </Button>
          </div>
        )}
      </div>
      {error ? <AlertBanner tone="error">{error}</AlertBanner> : null}
      {status === "on" ? (
        <>
          {view !== "top" && view !== "bottom" ? <CameraLevel /> : null}
          <p role="status" className="text-xs text-ink-secondary">{armed ? message : "Line up the shot, then choose how to take it."}</p>
          <div className="flex flex-wrap gap-2">
            <Button size="lg" variant="primary" disabled={!ready} onClick={() => void shoot()}>Take photo</Button>
            <Button size="lg" disabled={!ready} onClick={() => { setCue("steady"); setArmed(!armed); }}>
              {armed ? "Cancel auto-capture" : "Start auto-capture"}
            </Button>
            <Button size="lg" variant="ghost" onClick={stop}>Turn camera off</Button>
          </div>
        </>
      ) : null}
    </section>
  );
}
