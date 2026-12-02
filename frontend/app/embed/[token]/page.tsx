"use client";

import { use, useEffect, useRef, useState } from "react";
import { ExternalLink, Play, RotateCcw } from "lucide-react";
import {
  formatUserError,
  getSharedAsset,
  type ApiErrorPayload,
  type SharedAssetResponse,
} from "@/lib/api";
import { sharedModelUrl } from "@/lib/ar";
import { sharedSizeText } from "@/lib/placement";
import { SAMPLE_MODEL } from "@/lib/sample";
import {
  DEFAULT_FOV_DEG,
  getCameraPresetConfig,
} from "@/components/viewer/viewerTypes";
import { Badge, CopperSwitch, ErrorState, Spinner } from "@/components/ui";
import type { ModelViewerElement } from "@/types/model-viewer";

interface EmbedPageProps {
  params: Promise<{ token: string }>;
}

export default function EmbedModelPage({ params }: EmbedPageProps) {
  const { token } = use(params);
  const viewerRef = useRef<ModelViewerElement>(null);

  const [asset, setAsset] = useState<SharedAssetResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiErrorPayload | null>(null);
  const [viewerReady, setViewerReady] = useState(false);
  const [modelLoaded, setModelLoaded] = useState(false);
  const [autoRotate, setAutoRotate] = useState(true);
  const [activePinId, setActivePinId] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    import("@google/model-viewer")
      .then(() => {
        if (active) setViewerReady(true);
      })
      .catch(() => {
        if (active) {
          setError({
            code: "UNKNOWN_ERROR",
            message: "Could not initialize the embedded 3D viewer.",
          });
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    setAsset(null);
    setError(null);
    setModelLoaded(false);
    setActivePinId(null);

    if (token === "sample") {
      setAsset({
        model_id: SAMPLE_MODEL.id,
        name: SAMPLE_MODEL.name,
        glb_url: SAMPLE_MODEL.glb_url,
        is_sample: true,
      });
      setLoading(false);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    getSharedAsset(token, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        const origin = window.location.origin;
        const glb = sharedModelUrl(data.glb_url, origin, token, "glb") ?? data.glb_url;
        if (!data.expires_at || !Number.isFinite(Date.parse(data.expires_at))) {
          setError({
            code: "INVALID_MODEL",
            message: "This embed link does not have a valid expiry.",
          });
          return;
        }
        setAsset({ ...data, glb_url: glb });
      })
      .catch((err) => {
        if (!controller.signal.aborted) setError(formatUserError(err));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [token]);

  useEffect(() => {
    const el = viewerRef.current;
    if (!el || !viewerReady || !asset) return;
    const onLoad = () => setModelLoaded(true);
    const onError = () =>
      setError({
        code: "INVALID_MODEL",
        message: "The shared 3D model could not be loaded.",
      });
    el.addEventListener("load", onLoad);
    el.addEventListener("error", onError);
    if ((el as ModelViewerElement & { loaded?: boolean }).loaded) onLoad();
    return () => {
      el.removeEventListener("load", onLoad);
      el.removeEventListener("error", onError);
    };
  }, [viewerReady, asset]);

  const resetCamera = () => {
    const el = viewerRef.current;
    if (!el) return;
    el.cameraOrbit = getCameraPresetConfig("perspective").orbit;
    el.cameraTarget = "auto auto auto";
    el.fieldOfView = `${DEFAULT_FOV_DEG}deg`;
    el.resetTurntableRotation?.(0);
  };

  const annotations = asset?.annotations ?? [];

  return (
    <div className="relative flex h-dvh w-full flex-col overflow-hidden bg-[#131315] text-ink-primary">
      {loading && (
        <div className="flex flex-1 flex-col items-center justify-center gap-2.5">
          <Spinner size="md" label="Loading embedded 3D model" />
          <span className="text-xs text-ink-secondary">Loading 3D preview…</span>
        </div>
      )}

      {!loading && error && (
        <div className="flex flex-1 items-center justify-center p-4">
          <ErrorState
            code={error.code}
            title={error.code === "EXPIRED" ? "Embed link expired" : "3D model unavailable"}
            message={error.message}
          />
        </div>
      )}

      {!loading && !error && asset && (
        <>
          <div className="pointer-events-none absolute inset-x-0 top-0 z-20 flex items-center justify-between gap-2 p-3">
            <div className="pointer-events-auto inline-flex min-w-0 items-center gap-2 rounded-[10px] border border-border-subtle bg-obsidian/85 px-3 py-1.5 backdrop-blur-md">
              <span className="truncate text-xs font-semibold text-ink-primary">
                {asset.name}
              </span>
              {asset.is_sample ? <Badge tone="copper" dot>Sample</Badge> : null}
            </div>

            <a
              href={`/ar/${encodeURIComponent(token)}`}
              target="_blank"
              rel="noopener noreferrer"
              className="pointer-events-auto inline-flex min-h-[36px] items-center gap-1.5 rounded-[10px] border border-border-subtle bg-obsidian/85 px-3 py-1.5 text-xs font-medium text-ink-primary backdrop-blur-md transition-colors hover:border-copper/50 hover:text-copper"
            >
              <span>Vision3D AR</span>
              <ExternalLink className="h-3.5 w-3.5 text-copper" />
            </a>
          </div>

          <div className="relative flex-1">
            {viewerReady ? (
              <model-viewer
                ref={viewerRef}
                src={asset.glb_url}
                alt={`Embedded 3D model: ${asset.name}`}
                camera-controls
                auto-rotate={autoRotate || undefined}
                auto-rotate-delay={0}
                rotation-per-second="16deg"
                camera-orbit={getCameraPresetConfig("perspective").orbit}
                field-of-view={`${DEFAULT_FOV_DEG}deg`}
                environment-image="neutral"
                tone-mapping="commerce"
                shadow-intensity="1.2"
                shadow-softness="0.82"
                exposure="1.0"
                interaction-prompt="none"
                style={{ width: "100%", height: "100%", backgroundColor: "transparent" }}
              >
                <div slot="progress-bar" className="hidden" aria-hidden="true" />
                {modelLoaded
                  ? annotations.map((pin, idx) => (
                      <button
                        key={pin.id}
                        type="button"
                        slot={`hotspot-pin-${pin.id}`}
                        data-position={pin.position.map((n) => `${n}m`).join(" ")}
                        data-normal={pin.normal.join(" ")}
                        onClick={() =>
                          setActivePinId((prev) => (prev === pin.id ? null : pin.id))
                        }
                        className="inline-flex items-center gap-1.5 rounded-full border border-copper bg-obsidian/90 px-2 py-0.5 text-[11px] font-semibold text-copper shadow-sm"
                      >
                        <span>{idx + 1}</span>
                        {activePinId === pin.id ? (
                          <span className="max-w-[180px] truncate font-normal text-ink-primary">
                            {pin.label}
                          </span>
                        ) : null}
                      </button>
                    ))
                  : null}
              </model-viewer>
            ) : null}

            {viewerReady && !modelLoaded ? (
              <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
                <div className="inline-flex items-center gap-2 rounded-[10px] border border-border-subtle bg-obsidian/85 px-3 py-1.5 text-xs text-ink-secondary">
                  <Spinner size="sm" label="Loading 3D geometry" />
                  <span>Loading 3D geometry…</span>
                </div>
              </div>
            ) : null}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border-subtle/70 bg-obsidian/80 px-3 py-2 text-[11px] text-ink-secondary">
            <span className="truncate">
              {sharedSizeText(
                asset.measured_dimensions_m ?? null,
                asset.measured_axes ?? [],
                asset.unit ?? "cm",
              )}
            </span>

            <div className="flex items-center gap-2">
              <div className="inline-flex items-center gap-1.5">
                <Play className="h-3 w-3 text-ink-secondary" />
                <CopperSwitch
                  id="embed-auto-rotate"
                  label="Spin"
                  labelClassName="text-xs font-medium text-ink-primary"
                  checked={autoRotate}
                  onCheckedChange={setAutoRotate}
                />
              </div>
              <button
                type="button"
                onClick={resetCamera}
                aria-label="Reset camera view"
                className="inline-flex h-8 w-8 items-center justify-center rounded-[8px] border border-border-subtle bg-raised text-ink-secondary hover:border-copper/50 hover:text-ink-primary"
              >
                <RotateCcw className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
