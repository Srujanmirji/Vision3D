"use client";

import { use, useEffect, useRef, useState } from "react";
import { Camera, CheckCircle2, ImagePlus, Monitor, Send } from "lucide-react";
import {
  checkHealth,
  formatUserError,
  getCaptureInfo,
  hasShapePhotos,
  sendCapture,
  sendViewsCapture,
  type FourViews,
  type GenerationMode,
} from "@/lib/api";
import { FourViewPicker } from "@/components/upload/FourViewPicker";
import { FourViewVideoPicker } from "@/components/upload/FourViewVideoPicker";
import { GuidedCapture } from "@/components/upload/guided/GuidedCapture";
import { DEFAULT_MAX_UPLOAD_BYTES, validateImageFile, type ValidatedImageInfo } from "@/lib/validation";
import { PhotoTips } from "@/components/upload/PhotoTips";
import { availableModes, ShapeModeSelect } from "@/components/upload/ShapeModeSelect";
import { friendlyError } from "@/lib/errorCopy";
import { originalPhotoLimit } from "@/lib/uploadImage";
import { AlertBanner, Button, Checkbox, Spinner } from "@/components/ui";

type Stage = "checking" | "ready" | "sending" | "sent" | "closed";

interface CapturePageProps {
  params: Promise<{ token: string }>;
}

export default function PhoneCapturePage({ params }: CapturePageProps) {
  const { token } = use(params);
  const cameraRef = useRef<HTMLInputElement>(null);
  const galleryRef = useRef<HTMLInputElement>(null);
  const [stage, setStage] = useState<Stage>("checking");
  const [closedReason, setClosedReason] = useState("");
  const [photo, setPhoto] = useState<ValidatedImageInfo | null>(null);
  const [consent, setConsent] = useState(false);
  // Unknown counts as required, so consent is never skipped by accident.
  const [externalProcessing, setExternalProcessing] = useState(true);
  const [modes, setModes] = useState<GenerationMode[]>(["auto"]);
  const [mode, setMode] = useState<GenerationMode>("auto");
  // Round and box modes always run on the server's own machine, so they never need consent.
  const consentRequired = externalProcessing && mode === "auto";
  const [error, setError] = useState<string | null>(null);
  // Four-photo links (?views=1) ask for front, left, back and right, when the server supports them.
  const [askedForViews, setAskedForViews] = useState(false);
  const [askedForGuide, setAskedForGuide] = useState(false);
  const [healthChecked, setHealthChecked] = useState(false);
  const [ownPhotos, setOwnPhotos] = useState(false);
  const [fourViewMode, setFourViewMode] = useState(false);
  const [detailViews, setDetailViews] = useState(false);
  const [foregroundPreview, setForegroundPreview] = useState(false);
  const [views, setViews] = useState<FourViews>({});
  const [extractingVideo, setExtractingVideo] = useState(false);
  const viewsMode = askedForViews && fourViewMode;
  const guidedMode = viewsMode && askedForGuide && !ownPhotos;
  const viewCount = Object.keys(views).length;
  const viewsReady = hasShapePhotos(views);

  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    setAskedForViews(query.get("views") === "1");
    setAskedForGuide(query.get("guided") === "1");
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    getCaptureInfo(token, controller.signal)
      .then((info) => {
        if (info.received) {
          setClosedReason("A photo was already sent with this code. Scan a new code on your computer to send another.");
          setStage("closed");
        } else {
          setStage("ready");
        }
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        const { code, message } = formatUserError(err);
        setClosedReason(
          code === "NOT_FOUND"
            ? "This code is not valid. Scan the code shown on your computer again."
            : message
        );
        setStage("closed");
      });
    return () => controller.abort();
  }, [token]);

  useEffect(() => {
    const controller = new AbortController();
    checkHealth(controller.signal)
      .then((health) => {
        setExternalProcessing(health.external_processing !== false);
        setModes(availableModes(health));
        setFourViewMode(Boolean(health.four_view_mode));
        setDetailViews(Boolean(health.surface_detail_views));
        setForegroundPreview(Boolean(health.foreground_preview));
      })
      .catch(() => {}) // keep asking for consent if the check fails
      .finally(() => { if (!controller.signal.aborted) setHealthChecked(true); });
    return () => controller.abort();
  }, []);

  useEffect(() => () => {
    if (photo) URL.revokeObjectURL(photo.previewUrl);
  }, [photo]);

  async function choose(file?: File) {
    if (!file) return;
    setError(null);
    const result = await validateImageFile(file, originalPhotoLimit(DEFAULT_MAX_UPLOAD_BYTES));
    if (!result.ok) {
      setError(result.error.message);
      return;
    }
    setPhoto(result.data);
  }

  async function send(selected = views) {
    if (viewsMode ? !hasShapePhotos(selected) : !photo || (consentRequired && !consent)) return;
    setStage("sending");
    setError(null);
    try {
      if (viewsMode) await sendViewsCapture(token, selected);
      else if (photo) await sendCapture(token, photo.file, { allow_external_processing: consent, mode });
      setStage("sent");
    } catch (err) {
      const failure = formatUserError(err);
      if (failure.code === "CAPTURE_USED" || failure.code === "EXPIRED") {
        setClosedReason(failure.message);
        setStage("closed");
      } else {
        setStage("ready");
        if (guidedMode) throw err;
        const friendly = friendlyError(failure);
        setError(`${friendly.title}. ${friendly.message}`);
      }
    }
  }

  return (
    <div className="studio-ambient-bg flex min-h-dvh flex-col bg-obsidian text-ink-primary">
      <header className="border-b border-border-subtle px-4 py-3">
        <p className="text-sm font-semibold">Vision3D · Phone camera</p>
      </header>

      <main className="mx-auto flex w-full max-w-xl flex-1 flex-col gap-4 px-4 py-5 pb-[max(1.25rem,env(safe-area-inset-bottom))]">
        <input
          ref={cameraRef}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          capture="environment"
          className="sr-only"
          aria-label="Take a photo with the camera"
          tabIndex={-1}
          onChange={(e) => { void choose(e.target.files?.[0]); e.target.value = ""; }}
        />
        <input
          ref={galleryRef}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          className="sr-only"
          aria-label="Choose a photo from the gallery"
          tabIndex={-1}
          onChange={(e) => { void choose(e.target.files?.[0]); e.target.value = ""; }}
        />

        {(stage === "checking" || (stage === "ready" && askedForGuide && !healthChecked)) && (
          <div className="flex justify-center py-16">
            <Spinner label="Checking the code" />
          </div>
        )}

        {stage === "ready" && askedForGuide && healthChecked && !fourViewMode && (
          <AlertBanner tone="error" title="Guided Capture unavailable">
            The server could not confirm four-photo generation. Try opening the link again when the server is ready.
          </AlertBanner>
        )}

        {stage === "closed" && (
          <AlertBanner tone="error" title="This code can't be used">
            {closedReason}
          </AlertBanner>
        )}

        {stage === "sent" && (
          <section className="flex flex-col items-center gap-3 rounded-[16px] border border-border-subtle bg-panel px-5 py-8 text-center">
            <CheckCircle2 aria-hidden className="h-10 w-10 text-emerald-400" />
            <h1 className="text-lg font-semibold">{viewsMode ? "Photos sent" : "Photo sent"}</h1>
            <p className="inline-flex items-center gap-2 text-sm text-ink-secondary">
              <Monitor aria-hidden className="h-4 w-4" />
              Your 3D model is being generated on your computer. You can close this page.
            </p>
          </section>
        )}

        {(stage === "ready" || stage === "sending") && guidedMode && (
          <>
            <h1 className="text-lg font-semibold">Guided Capture</h1>
            <p className="text-xs text-ink-secondary">Cut-outs and generation are processed on the Vision3D server.</p>
            <GuidedCapture views={views} onChange={setViews} onUseOwn={() => setOwnPhotos(true)}
              foregroundPreview={foregroundPreview} detailViews={detailViews} onSubmit={send}
              submitLabel="Send photos to computer" />
          </>
        )}

        {(stage === "ready" || stage === "sending") && viewsMode && !guidedMode && (
          <>
            <div>
              <h1 className="text-lg font-semibold">Photograph the object from several sides</h1>
              <p className="mt-1 text-sm text-ink-secondary">
                Same height and distance each time, a quarter turn apart, on a plain background. Front is required,
                plus at least one more side.
              </p>
            </div>
            <FourViewVideoPicker
              disabled={stage === "sending"}
              onExtractingChange={setExtractingVideo}
              onExtract={(extracted) => {
                setError(null);
                setViews((current) => ({ ...current, ...extracted }));
              }}
            />
            <FourViewPicker value={views} onChange={setViews} disabled={stage === "sending" || extractingVideo} detailViews={detailViews} />
            {error && <AlertBanner tone="error">{error}</AlertBanner>}
            <p className="text-xs text-ink-secondary">
              Your photos are processed on the Vision3D server only (location data removed).
            </p>
            <Button
              variant="primary"
              size="lg"
              disabled={!viewsReady || extractingVideo}
              loading={stage === "sending"}
              onClick={() => void send()}
            >
              <Send className="h-4 w-4" />
              {stage === "sending" ? "Sending…" : `Send ${viewCount} photo${viewCount === 1 ? "" : "s"} to computer`}
            </Button>
          </>
        )}

        {(stage === "ready" || stage === "sending") && !viewsMode && !askedForGuide && (
          <>
            <div>
              <h1 className="text-lg font-semibold">Take a photo for your 3D model</h1>
              <p className="mt-1 text-sm text-ink-secondary">
                It will appear on your computer once you send it.
              </p>
            </div>

            {photo ? (
              <figure className="overflow-hidden rounded-[14px] border border-border-subtle bg-panel">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={photo.previewUrl} alt="Photo to send" className="max-h-[50dvh] w-full object-contain" />
                <figcaption className="px-3 py-2 text-xs text-ink-secondary">
                  {photo.width} × {photo.height}
                  {photo.warning ? ` · ${photo.warning}` : ""}
                </figcaption>
              </figure>
            ) : (
              <PhotoTips />
            )}

            {error && <AlertBanner tone="error">{error}</AlertBanner>}

            <div className="grid grid-cols-2 gap-2">
              <Button variant={photo ? "secondary" : "primary"} size="lg" disabled={stage === "sending"} onClick={() => cameraRef.current?.click()}>
                <Camera className="h-4 w-4" />
                {photo ? "Retake" : "Take Photo"}
              </Button>
              <Button variant="secondary" size="lg" disabled={stage === "sending"} onClick={() => galleryRef.current?.click()}>
                <ImagePlus className="h-4 w-4" />
                Gallery
              </Button>
            </div>

            {photo && (
              <>
                <ShapeModeSelect
                  id="phone-shape-mode"
                  modes={modes}
                  value={mode}
                  onChange={setMode}
                  disabled={stage === "sending"}
                />
                {consentRequired ? (
                  <Checkbox
                    label="Allow Vision3D to send this photo (location and camera data removed) if generation uses a hosted 3D AI provider. Hidden sides are inferred, not measured."
                    checked={consent}
                    onCheckedChange={setConsent}
                    disabled={stage === "sending"}
                  />
                ) : (
                  <p className="text-xs text-ink-secondary">
                    Your photo is processed on the Vision3D server only (location data removed). Hidden sides are
                    inferred, not measured.
                  </p>
                )}
                <Button
                  variant="primary"
                  size="lg"
                  disabled={consentRequired && !consent}
                  loading={stage === "sending"}
                  onClick={() => void send()}
                >
                  <Send className="h-4 w-4" />
                  {stage === "sending" ? "Sending…" : "Send to Computer"}
                </Button>
              </>
            )}
          </>
        )}
      </main>
    </div>
  );
}
