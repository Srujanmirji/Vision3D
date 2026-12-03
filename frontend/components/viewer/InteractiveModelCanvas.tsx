"use client";

import dynamic from "next/dynamic";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type MouseEvent as ReactMouseEvent,
  type PointerEvent as ReactPointerEvent,
} from "react";
import { RefreshCw } from "lucide-react";
import { Button, ErrorState, Spinner } from "@/components/ui";
import type { ModelViewerElement } from "@/types/model-viewer";
import type { Annotation, MeasuredAxis, PhotoCamera, SizeUnit, Vec3 } from "@/lib/api";
import { formatLength, photoOrbit } from "@/lib/placement";
import {
  MAX_FOV_DEG,
  getCameraPresetConfig,
  getLightingPresetConfig,
  type CameraPreset,
  type InteractionMode,
  type LightingPreset,
  type RenderMode,
  type RuntimeMeshMetadata,
  type SurfaceHit,
} from "./viewerTypes";

const ThreeWireframeCanvas = dynamic(
  () =>
    import("./ThreeWireframeCanvas").then((mod) => mod.ThreeWireframeCanvas),
  { ssr: false }
);

export interface InteractiveModelCanvasProps {
  modelKey: string;
  src: string;
  iosSrc?: string | null;
  alt: string;
  renderMode: RenderMode;
  interactionMode: InteractionMode;
  cameraPreset: CameraPreset;
  presetVersion: number;
  fov: number;
  autoRotate: boolean;
  showFloorRing?: boolean;
  showGrid?: boolean;
  lightingPreset?: LightingPreset;
  exposure?: number;
  shadows?: boolean;
  onMetadataLoaded?: (stats: RuntimeMeshMetadata) => void;
  onRenderModeFallback?: () => void;
  /** When set, the camera sits where the source photo was taken instead of at the preset. */
  photoCamera?: PhotoCamera | null;
  /** The framed source photo drawn over the model at this opacity, aligned with `photoCamera`. */
  photoOverlay?: { url: string; opacity: number } | null;
  /** Receives a reader for the current camera azimuth in radians (0 = front). */
  onAzimuthReader?: (read: () => number | null) => void;
  /** Width, height and depth labels on the model; unmeasured models are labelled in model units. */
  dimensions?: DimensionOverlay | null;
  /** Active 3D point-to-point surface ruler endpoints [A, B | null]. */
  rulerPoints?: [Vec3, Vec3 | null] | null;
  /** Calibration metadata used to format 3D ruler distances honestly. */
  rulerCalibration?: DimensionOverlay | null;
  /** Saved 3D surface annotation hotspot pins. */
  annotations?: Annotation[];
  /** Invoked when the user clicks on the 3D surface in `ruler` or `pin` interaction mode. */
  onSurfacePick?: (hit: SurfaceHit) => void;
  /** Optional owner callback to remove an annotation pin. */
  onDeleteAnnotation?: (id: string) => void;
}

export interface DimensionOverlay {
  measured: [number, number, number] | null;
  measuredAxes: MeasuredAxis[];
  unit: SizeUnit;
}

const DIMENSION_AXES: readonly MeasuredAxis[] = ["width", "height", "depth"];

/** Hotspot positions: width on the bottom front edge, height on the front right edge, depth on the bottom
 * right edge of the bounding box. */
function dimensionAnchors(box: { centre: [number, number, number]; size: [number, number, number] }): string[] {
  const [x, y, z] = box.centre;
  const [w, h, d] = box.size;
  return [
    [x, y - h / 2, z + d / 2],
    [x + w / 2, y, z + d / 2],
    [x + w / 2, y - h / 2, z],
  ].map((point) => point.map((value) => `${value}m`).join(" "));
}

function dimensionLabel(overlay: DimensionOverlay, index: number, modelUnits: number): string {
  const axis = DIMENSION_AXES[index]!;
  const name = axis[0]!.toUpperCase();
  if (!overlay.measured) return `${name} ${modelUnits.toFixed(2)} units (not measured)`;
  const text = formatLength(overlay.measured[index]!, overlay.unit);
  return overlay.measuredAxes.includes(axis) ? `${name} ${text}` : `${name} ≈ ${text} (estimated)`;
}

export function InteractiveModelCanvas({
  modelKey,
  src,
  iosSrc,
  alt,
  renderMode,
  interactionMode,
  cameraPreset,
  presetVersion,
  fov,
  autoRotate,
  showFloorRing = true,
  showGrid = false,
  lightingPreset = "studio",
  exposure = 1.0,
  shadows = true,
  onMetadataLoaded,
  onRenderModeFallback,
  photoCamera = null,
  photoOverlay = null,
  onAzimuthReader,
  dimensions = null,
  rulerPoints = null,
  rulerCalibration = null,
  annotations = [],
  onSurfacePick,
  onDeleteAnnotation,
}: InteractiveModelCanvasProps) {
  const [activePinId, setActivePinId] = useState<string | null>(null);
  const viewerRef = useRef<ModelViewerElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  // Match Photo View renders in a square stage: the photo is square, and model-viewer applies the field
  // of view differently in portrait, so only a square view lines up exactly with the photo.
  const [photoSide, setPhotoSide] = useState<number | null>(null);
  useEffect(() => {
    const stage = stageRef.current;
    if (!photoCamera || !stage) {
      setPhotoSide(null);
      return;
    }
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setPhotoSide(Math.floor(Math.min(entry.contentRect.width, entry.contentRect.height)));
    });
    observer.observe(stage);
    return () => observer.disconnect();
  }, [photoCamera]);
  const panStateRef = useRef<{
    active: boolean;
    lastX: number;
    lastY: number;
    targetX: number;
    targetY: number;
    targetZ: number;
    theta: number;
    radius: number;
  } | null>(null);

  const [mvReady, setMvReady] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [box, setBox] = useState<{ centre: [number, number, number]; size: [number, number, number] } | null>(
    null
  );
  const [loadError, setLoadError] = useState<string | null>(null);
  const [retryCount, setRetryCount] = useState(0);

  const [resource, setResource] = useState<{
    source: string;
    retry: number;
    url: string;
  } | null>(null);
  const sharedSrc =
    resource?.source === src && resource.retry === retryCount
      ? resource.url
      : null;

  const isThreeMode = renderMode !== "textured";
  const lightingCfg = getLightingPresetConfig(lightingPreset);
  const mvExposure = (lightingCfg.mvExposureBase * exposure).toFixed(2);
  const mvShadowIntensity = shadows
    ? lightingCfg.mvShadowIntensity.toFixed(2)
    : "0";
  const mvShadowSoftness = lightingCfg.mvShadowSoftness.toFixed(2);

  useEffect(() => {
    const controller = new AbortController();
    let url: string | undefined;
    fetch(src, {
      credentials: "include",
      cache: "no-store",
      signal: controller.signal,
    })
      .then(async (response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const blob = await response.blob();
        if (controller.signal.aborted) return;
        url = URL.createObjectURL(blob);
        setResource({ source: src, retry: retryCount, url });
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setLoadError(
            "Could not download the model. Check the connection or retry."
          );
        }
      });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [src, retryCount]);

  // Dynamically load Google Model Viewer client-side only
  useEffect(() => {
    let active = true;
    import("@google/model-viewer")
      .then(() => {
        if (active) setMvReady(true);
      })
      .catch(() => {
        if (active) setLoadError("Failed to initialize Google Model Viewer.");
      });
    return () => {
      active = false;
    };
  }, []);

  // Reset loading state cleanly when switching between <model-viewer> and Three.js or changing models
  useEffect(() => {
    setLoaded(false);
    setLoadError(null);
  }, [modelKey, src, isThreeMode, retryCount]);

  // Attach load/error handlers and clean up <model-viewer> src on unmount/switch
  useEffect(() => {
    if (renderMode !== "textured" || !mvReady || !sharedSrc) return;
    const el = viewerRef.current;
    if (!el) return;

    const handleLoad = () => {
      setLoaded(true);
      setLoadError(null);
      const dims = el.getDimensions?.();
      const centre = el.getBoundingBoxCenter?.();
      setBox(dims && centre ? { centre: [centre.x, centre.y, centre.z], size: [dims.x, dims.y, dims.z] } : null);
      if (dims && onMetadataLoaded) {
        onMetadataLoaded({ dimensions: [dims.x, dims.y, dims.z] });
      }
    };

    const handleError = () => {
      setLoaded(false);
      setLoadError(
        "Could not load the 3D GLB geometry. Check the connection or retry."
      );
    };

    el.addEventListener("load", handleLoad);
    el.addEventListener("error", handleError);
    return () => {
      el.removeEventListener("load", handleLoad);
      el.removeEventListener("error", handleError);
    };
  }, [mvReady, renderMode, modelKey, src, retryCount, sharedSrc, onMetadataLoaded]);

  // Apply camera presets (Perspective / Front / Rear / Side / Top / Bottom) smoothly
  useEffect(() => {
    if (renderMode !== "textured" || !mvReady || !sharedSrc) return;
    const el = viewerRef.current;
    if (!el) return;
    el.resetTurntableRotation?.(0);
    if (photoCamera) {
      const view = photoOrbit(photoCamera);
      el.cameraOrbit = view.orbit;
      el.cameraTarget = view.target;
      el.fieldOfView = view.fov;
      el.jumpCameraToGoal?.();
      return;
    }
    const presetCfg = getCameraPresetConfig(cameraPreset);
    el.cameraOrbit = presetCfg.orbit;
    el.cameraTarget = "auto auto auto";
    el.fieldOfView = `${fov}deg`;
  }, [cameraPreset, presetVersion, fov, renderMode, mvReady, sharedSrc, photoCamera]);

  useEffect(() => {
    // Auto-rotate turns the model (turntable), not the camera, so the view relative to the model is the
    // camera azimuth minus the turntable angle.
    onAzimuthReader?.(() => {
      const el = viewerRef.current;
      const theta = el?.getCameraOrbit?.().theta;
      return theta === undefined ? null : theta - (el?.turntableRotation ?? 0);
    });
  }, [onAzimuthReader]);

  // Apply live FOV zoom updates
  useEffect(() => {
    if (renderMode !== "textured" || !mvReady || !sharedSrc || photoCamera) return;
    const el = viewerRef.current;
    if (!el) return;
    el.fieldOfView = `${fov}deg`;
  }, [fov, renderMode, mvReady, sharedSrc, photoCamera]);

  // Sync live lighting updates on <model-viewer>
  useEffect(() => {
    if (renderMode !== "textured" || !mvReady || !sharedSrc) return;
    const el = viewerRef.current;
    if (!el) return;
    el.exposure = mvExposure;
    el.shadowIntensity = mvShadowIntensity;
    el.shadowSoftness = mvShadowSoftness;
  }, [
    mvExposure,
    mvShadowIntensity,
    mvShadowSoftness,
    renderMode,
    mvReady,
    sharedSrc,
  ]);

  // Primary-drag Pan support for <model-viewer> when Pan mode is active
  const handlePanPointerDown = useCallback(
    (e: ReactPointerEvent<HTMLDivElement>) => {
      if (renderMode !== "textured" || interactionMode !== "pan") return;
      const el = viewerRef.current;
      if (!el) return;
      const orbit = el.getCameraOrbit?.() ?? {
        theta: 0,
        phi: 1.3,
        radius: 2.2,
      };
      const target = el.getCameraTarget?.() ?? { x: 0, y: 0, z: 0 };
      panStateRef.current = {
        active: true,
        lastX: e.clientX,
        lastY: e.clientY,
        targetX: target.x,
        targetY: target.y,
        targetZ: target.z,
        theta: orbit.theta,
        radius: orbit.radius || 2.0,
      };
      e.currentTarget.setPointerCapture(e.pointerId);
    },
    [renderMode, interactionMode]
  );

  const handlePanPointerMove = useCallback(
    (e: ReactPointerEvent<HTMLDivElement>) => {
      const state = panStateRef.current;
      const el = viewerRef.current;
      if (!state?.active || !el) return;

      const dx = e.clientX - state.lastX;
      const dy = e.clientY - state.lastY;
      state.lastX = e.clientX;
      state.lastY = e.clientY;

      const panScale = Math.max(state.radius * 0.0022, 0.0015);
      const cosT = Math.cos(state.theta);
      const sinT = Math.sin(state.theta);

      state.targetX -= dx * panScale * cosT;
      state.targetZ += dx * panScale * sinT;
      state.targetY += dy * panScale;

      el.cameraTarget = `${state.targetX.toFixed(4)}m ${state.targetY.toFixed(4)}m ${state.targetZ.toFixed(4)}m`;
    },
    []
  );

  const handlePanPointerUp = useCallback(
    (e: ReactPointerEvent<HTMLDivElement>) => {
      if (panStateRef.current?.active) {
        panStateRef.current.active = false;
        if (e.currentTarget.hasPointerCapture(e.pointerId)) {
          e.currentTarget.releasePointerCapture(e.pointerId);
        }
      }
    },
    []
  );

  const handleThreeLoad = useCallback(
    (stats: RuntimeMeshMetadata) => {
      setLoaded(true);
      setLoadError(null);
      onMetadataLoaded?.(stats);
    },
    [onMetadataLoaded]
  );

  const handleThreeError = useCallback((msg: string) => {
    setLoaded(false);
    setLoadError(msg);
  }, []);

  const handleSurfaceClick = useCallback(
    (e: ReactMouseEvent<HTMLElement>) => {
      if (
        renderMode !== "textured" ||
        (interactionMode !== "ruler" && interactionMode !== "pin") ||
        !onSurfacePick
      ) {
        return;
      }
      const el = viewerRef.current;
      if (!el?.positionAndNormalFromPoint) return;
      const hit = el.positionAndNormalFromPoint(e.clientX, e.clientY);
      if (!hit) return;
      onSurfacePick({
        position: [hit.position.x, hit.position.y, hit.position.z],
        normal: [hit.normal.x, hit.normal.y, hit.normal.z],
      });
    },
    [renderMode, interactionMode, onSurfacePick],
  );

  const rulerDistanceLabel = (() => {
    if (!rulerPoints || !rulerPoints[1]) return null;
    const [a, b] = rulerPoints;
    const dist = Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
    if (rulerCalibration?.measured) {
      return `${formatLength(dist, rulerCalibration.unit)} (calibrated)`;
    }
    return `${dist.toFixed(3)} units (not measured)`;
  })();

  const rulerMidpoint: Vec3 | null =
    rulerPoints && rulerPoints[1]
      ? [
          (rulerPoints[0][0] + rulerPoints[1][0]) / 2,
          (rulerPoints[0][1] + rulerPoints[1][1]) / 2,
          (rulerPoints[0][2] + rulerPoints[1][2]) / 2,
        ]
      : null;

  const presetCfg = getCameraPresetConfig(cameraPreset);

  return (
    <div className="relative h-full w-full">
      {/* Optional perspective ground grid for <model-viewer> Textured stage */}
      {renderMode === "textured" && showGrid && cameraPreset !== "bottom" ? (
        <svg
          aria-hidden="true"
          data-testid="textured-ground-grid"
          viewBox="0 0 640 200"
          className="pointer-events-none absolute bottom-1 left-1/2 w-[min(94%,560px)] -translate-x-1/2 opacity-55"
        >
          <g stroke="#2C2C30" strokeWidth="1" fill="none">
            <polygon points="150,36 490,36 610,180 30,180" />
            <line x1="126" y1="62" x2="514" y2="62" />
            <line x1="98" y1="94" x2="542" y2="94" />
            <line x1="66" y1="133" x2="574" y2="133" />
            <line x1="206" y1="36" x2="126" y2="180" />
            <line x1="263" y1="36" x2="223" y2="180" />
            <line x1="377" y1="36" x2="417" y2="180" />
            <line x1="434" y1="36" x2="514" y2="180" />
          </g>
          <line
            x1="320"
            y1="36"
            x2="320"
            y2="180"
            stroke="#F79448"
            strokeOpacity="0.45"
            strokeWidth="1.15"
          />
          <line
            x1="98"
            y1="94"
            x2="542"
            y2="94"
            stroke="#F79448"
            strokeOpacity="0.35"
            strokeWidth="1.15"
          />
        </svg>
      ) : null}

      {/* Restrained 360° studio floor ring matching design-reference.png */}
      {showFloorRing && !showGrid && cameraPreset !== "bottom" ? (
        <svg
          aria-hidden="true"
          viewBox="0 0 600 140"
          className="pointer-events-none absolute bottom-2 left-1/2 w-[min(90%,500px)] -translate-x-1/2 opacity-65"
        >
          <defs>
            <linearGradient id="ringFade" x1="0%" y1="0%" x2="100%" y2="0%">
              <stop offset="0%" stopColor="#A6A3A0" stopOpacity="0.14" />
              <stop offset="30%" stopColor="#F5F3F0" stopOpacity="0.52" />
              <stop offset="50%" stopColor="#F79448" stopOpacity="0.48" />
              <stop offset="70%" stopColor="#F5F3F0" stopOpacity="0.52" />
              <stop offset="100%" stopColor="#A6A3A0" stopOpacity="0.14" />
            </linearGradient>
          </defs>
          <path
            d="M 246 116 A 252 54 0 1 1 354 116"
            fill="none"
            stroke="url(#ringFade)"
            strokeWidth="1.2"
          />
          <circle cx="176" cy="108" r="2.2" fill="#F5F3F0" fillOpacity="0.6" />
          <circle cx="424" cy="108" r="2.2" fill="#F5F3F0" fillOpacity="0.6" />
          <text
            x="300"
            y="121"
            textAnchor="middle"
            fill="#F5F3F0"
            fontSize="14"
            fontWeight="500"
            fontFamily="Inter, system-ui, sans-serif"
          >
            360°
          </text>
        </svg>
      ) : null}

      {renderMode === "textured" ? (
        mvReady && sharedSrc ? (
          <div ref={stageRef} className="relative flex h-full w-full items-center justify-center">
          <div
            className="relative h-full w-full"
            style={photoCamera && photoSide ? { width: photoSide, height: photoSide } : undefined}
          >
            <model-viewer
              key={`${modelKey}:${src}:${retryCount}`}
              ref={viewerRef}
              src={sharedSrc}
              ios-src={iosSrc ?? undefined}
              alt={alt}
              camera-controls
              auto-rotate={(autoRotate && !photoCamera) || undefined}
              auto-rotate-delay={0}
              rotation-per-second="18deg"
              camera-orbit={presetCfg.orbit}
              min-camera-orbit="auto 0deg auto"
              max-camera-orbit="auto 180deg auto"
              field-of-view={`${fov}deg`}
              // model-viewer otherwise caps the field of view at 30°: too narrow for the zoom slider and
              // for SF3D's 40° photo camera.
              max-field-of-view={`${MAX_FOV_DEG}deg`}
              interpolation-decay={120}
              environment-image="neutral"
              tone-mapping="commerce"
              shadow-intensity={mvShadowIntensity}
              shadow-softness={mvShadowSoftness}
              exposure={mvExposure}
              interaction-prompt="none"
              touch-action="pan-y"
              style={{
                width: "100%",
                height: "100%",
                backgroundColor: "transparent",
                cursor:
                  interactionMode === "ruler" || interactionMode === "pin"
                    ? "crosshair"
                    : undefined,
              }}
              onClick={handleSurfaceClick}
            >
              <div slot="progress-bar" className="hidden" aria-hidden="true" />
              {dimensions && box && loaded
                ? dimensionAnchors(box).map((position, index) => (
                    <div
                      key={DIMENSION_AXES[index]}
                      slot={`hotspot-dimension-${DIMENSION_AXES[index]}`}
                      data-position={position}
                      className="pointer-events-none whitespace-nowrap rounded-[6px] border border-copper/60 bg-obsidian/85 px-2 py-0.5 font-mono text-[11px] text-ink-primary"
                    >
                      {dimensionLabel(dimensions, index, box.size[index]!)}
                    </div>
                  ))
                : null}
              {loaded && rulerPoints ? (
                <div
                  slot="hotspot-ruler-a"
                  data-position={rulerPoints[0].map((v) => `${v}m`).join(" ")}
                  className="pointer-events-none rounded-full border border-copper bg-obsidian/95 px-1.5 py-0.5 font-mono text-[10px] font-bold text-copper shadow-sm"
                >
                  A
                </div>
              ) : null}
              {loaded && rulerPoints?.[1] ? (
                <div
                  slot="hotspot-ruler-b"
                  data-position={rulerPoints[1].map((v) => `${v}m`).join(" ")}
                  className="pointer-events-none rounded-full border border-copper bg-obsidian/95 px-1.5 py-0.5 font-mono text-[10px] font-bold text-copper shadow-sm"
                >
                  B
                </div>
              ) : null}
              {loaded && rulerMidpoint && rulerDistanceLabel ? (
                <div
                  slot="hotspot-ruler-mid"
                  data-position={rulerMidpoint.map((v) => `${v}m`).join(" ")}
                  className="pointer-events-none whitespace-nowrap rounded-[7px] border border-copper bg-obsidian/95 px-2.5 py-1 font-mono text-[11px] font-medium text-copper shadow-md"
                >
                  A↔B: {rulerDistanceLabel}
                </div>
              ) : null}
              {loaded
                ? annotations.map((pin, idx) => (
                    <div
                      key={pin.id}
                      slot={`hotspot-pin-${pin.id}`}
                      data-position={pin.position.map((v) => `${v}m`).join(" ")}
                      data-normal={pin.normal.join(" ")}
                      onClick={(ev) => ev.stopPropagation()}
                      className="inline-flex items-center gap-1.5 rounded-full border border-copper bg-obsidian/95 px-2 py-0.5 text-[11px] font-semibold text-copper shadow-sm"
                    >
                      <button
                        type="button"
                        onClick={() =>
                          setActivePinId((prev) => (prev === pin.id ? null : pin.id))
                        }
                        aria-label={`Annotation ${idx + 1}: ${pin.label}`}
                        className="inline-flex items-center gap-1.5"
                      >
                        <span>{idx + 1}</span>
                        {activePinId === pin.id ? (
                          <span className="max-w-[180px] truncate font-normal text-ink-primary">
                            {pin.label}
                          </span>
                        ) : null}
                      </button>
                      {activePinId === pin.id && onDeleteAnnotation ? (
                        <button
                          type="button"
                          onClick={() => onDeleteAnnotation(pin.id)}
                          aria-label={`Delete annotation ${pin.label}`}
                          className="ml-1 rounded px-1 text-[10px] font-medium text-red-300 hover:bg-red-500/15"
                        >
                          ×
                        </button>
                      ) : null}
                    </div>
                  ))
                : null}
            </model-viewer>

            {photoCamera && photoOverlay ? (
              // The photo frame is square and spans the viewport height, like the photo camera's view.
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={photoOverlay.url}
                alt=""
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 z-10 h-full w-full"
                style={{ opacity: photoOverlay.opacity }}
              />
            ) : null}
          </div>

            {/* Transparent pan-drag surface active ONLY when user selects Pan mode */}
            {interactionMode === "pan" && loaded && !loadError ? (
              <div
                aria-label="Pan camera drag surface"
                onPointerDown={handlePanPointerDown}
                onPointerMove={handlePanPointerMove}
                onPointerUp={handlePanPointerUp}
                onPointerCancel={handlePanPointerUp}
                className="absolute inset-0 z-10 cursor-move touch-none"
              />
            ) : null}
          </div>
        ) : (
          <div className="flex h-full items-center justify-center gap-2 text-xs text-ink-secondary">
            <Spinner size="sm" label="Initializing 3D viewport" />
            <span>Initializing 3D viewport…</span>
          </div>
        )
      ) : sharedSrc ? (
        <ThreeWireframeCanvas
          key={`three:${modelKey}:${src}:${retryCount}`}
          src={sharedSrc}
          alt={alt}
          mode={renderMode}
          autoRotate={autoRotate}
          interactionMode={interactionMode}
          cameraPreset={cameraPreset}
          presetVersion={presetVersion}
          fov={fov}
          showGrid={showGrid}
          lightingPreset={lightingPreset}
          exposure={exposure}
          shadows={shadows}
          onLoad={handleThreeLoad}
          onError={handleThreeError}
        />
      ) : null}

      {/* Loading Indicator Overlay */}
      {!loaded && !loadError && (isThreeMode || mvReady) ? (
        <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center">
          <div className="v3d-glass inline-flex items-center gap-2 rounded-[10px] border border-border-subtle px-3.5 py-2 text-xs text-ink-secondary">
            <Spinner size="sm" label="Loading 3D geometry" />
            <span>
              {renderMode === "wireframe"
                ? "Building wireframe mesh…"
                : renderMode === "geometry"
                ? "Preparing geometry view…"
                : "Loading GLB geometry…"}
            </span>
          </div>
        </div>
      ) : null}

      {/* Model Load Error State */}
      {loadError ? (
        <div className="absolute inset-0 z-20 flex items-center justify-center p-4">
          <ErrorState
            code="INVALID_MODEL"
            title="3D model failed to load"
            message={loadError}
            actions={
              <>
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => setRetryCount((c) => c + 1)}
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Retry Load
                </Button>
                {isThreeMode && onRenderModeFallback ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={onRenderModeFallback}
                  >
                    Switch to Textured
                  </Button>
                ) : null}
              </>
            }
          />
        </div>
      ) : null}
    </div>
  );
}
