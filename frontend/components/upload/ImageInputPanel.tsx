"use client";

import { useRef, useState, type ReactNode } from "react";
import { Camera, ImagePlus, Smartphone, Sparkles, Upload, X } from "lucide-react";
import { CameraCaptureDialog } from "./CameraCaptureDialog";
import { PhotoTips } from "./PhotoTips";
import { originalPhotoLimit } from "@/lib/uploadImage";
import { PhoneCaptureDialog } from "./PhoneCaptureDialog";
import { QualitySelect, ShapeModeSelect } from "./ShapeModeSelect";
import type {
  GenerationMode,
  ProviderCapability,
  QualityOption,
} from "@/lib/api";
import {
  DEFAULT_MAX_UPLOAD_BYTES,
  formatBytes,
  validateImageFile,
  type ValidatedImageInfo,
} from "@/lib/validation";
import {
  AlertBanner,
  Badge,
  Button,
  Checkbox,
  CopperSwitch,
  Select,
} from "@/components/ui";

interface ImageInputPanelProps {
  /** Rendered under the heading, e.g. the one-photo / four-photo switch. */
  headerAccessory?: ReactNode;
  /** Shown when the server offers the slower hybrid shape step. */
  betterShapeAvailable?: boolean;
  betterShape?: boolean;
  onBetterShapeChange?: (on: boolean) => void;
  uploadedImage: ValidatedImageInfo | null;
  onImageValidated: (image: ValidatedImageInfo) => void;
  onClearImage: () => void;
  verifiedProviders: ProviderCapability[];
  selectedProvider: string;
  onProviderChange: (providerId: string) => void;
  removeBackground: boolean;
  onRemoveBackgroundChange: (enabled: boolean) => void;
  onPreviewForeground?: () => void;
  onClearForeground?: () => void;
  reviewedCutoutUrl?: string;
  allowExternalProcessing: boolean;
  /** False when the server generates on its own machine only; the consent checkbox is then hidden. */
  consentRequired?: boolean;
  /** Shape modes this server offers ("auto" plus any of "round" / "box"). */
  modes?: GenerationMode[];
  mode?: GenerationMode;
  onModeChange?: (mode: GenerationMode) => void;
  /** Quality options advertised by the backend, if supported. */
  qualityOptions?: QualityOption[];
  quality?: string;
  onQualityChange?: (qualityId: string) => void;
  /** Optional back label photo for Round or Box mode. */
  backImage?: ValidatedImageInfo | null;
  onBackImageValidated?: (image: ValidatedImageInfo) => void;
  onClearBackImage?: () => void;
  /** Optional depth-to-width ratio for Box mode. */
  depthRatio?: number;
  onDepthRatioChange?: (ratio: number) => void;
  /** Optional specular glare de-lighting switch. */
  delight?: boolean;
  onDelightChange?: (on: boolean) => void;
  onAllowExternalProcessingChange: (allowed: boolean) => void;
  maxUploadBytes?: number;
  isGenerating: boolean;
  generationBlocked?: boolean;
  onGenerate: () => void;
  /** A photo sent from a phone has started this job in the current session. */
  onPhoneJob: (jobId: string) => void;
  fileInputRef: React.RefObject<HTMLInputElement | null>;
}

export function ImageInputPanel({
  headerAccessory,
  betterShapeAvailable = false,
  betterShape = false,
  onBetterShapeChange,
  uploadedImage,
  onImageValidated,
  onClearImage,
  verifiedProviders,
  selectedProvider,
  onProviderChange,
  removeBackground,
  onRemoveBackgroundChange,
  onPreviewForeground,
  onClearForeground,
  reviewedCutoutUrl,
  allowExternalProcessing,
  consentRequired = true,
  modes = ["auto"],
  mode = "auto",
  onModeChange,
  qualityOptions = [],
  quality = "",
  onQualityChange,
  backImage = null,
  onBackImageValidated,
  onClearBackImage,
  depthRatio = 0.35,
  onDepthRatioChange,
  delight = false,
  onDelightChange,
  onAllowExternalProcessingChange,
  maxUploadBytes = DEFAULT_MAX_UPLOAD_BYTES,
  isGenerating,
  generationBlocked = false,
  onGenerate,
  onPhoneJob,
  fileInputRef,
}: ImageInputPanelProps) {
  const cameraInputRef = useRef<HTMLInputElement>(null);
  const backInputRef = useRef<HTMLInputElement>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [phoneOpen, setPhoneOpen] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);

  const activeProvider = verifiedProviders.find(
    (p) => p.id === selectedProvider
  );
  const showProviderSelector = verifiedProviders.length > 1;
  const showBgRemovalToggle = Boolean(
    activeProvider?.supports_background_removal
  );

  const handleFile = async (file?: File) => {
    if (isGenerating || !file) return;
    setValidationError(null);
    const result = await validateImageFile(
      file,
      originalPhotoLimit(maxUploadBytes)
    );
    if (!result.ok) {
      setValidationError(result.error.message);
      return;
    }
    onImageValidated(result.data);
  };

  const handleBackFile = async (file?: File) => {
    if (isGenerating || !file || !onBackImageValidated) return;
    setValidationError(null);
    const result = await validateImageFile(
      file,
      originalPhotoLimit(maxUploadBytes),
    );
    if (!result.ok) {
      setValidationError(result.error.message);
      return;
    }
    onBackImageValidated(result.data);
  };

  return (
    <aside
      aria-label="Input image and generation settings"
      className="flex flex-col rounded-[16px] border border-border-subtle bg-panel p-5"
    >
      {/* Hidden File Picker & Mobile Environment Camera Input */}
      <input
        ref={fileInputRef}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        className="sr-only"
        aria-label="Choose image file"
        tabIndex={-1}
        disabled={isGenerating}
        onChange={(e) => {
          void handleFile(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
      <input
        ref={cameraInputRef}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        capture="environment"
        className="sr-only"
        aria-label="Capture photo with camera"
        tabIndex={-1}
        disabled={isGenerating}
        onChange={(e) => {
          void handleFile(e.target.files?.[0]);
          e.target.value = "";
        }}
      />

      {/* Input Image Section */}
      <div>
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-ink-primary">Input Image</h2>
          <span className="text-[11px] text-ink-secondary">
            JPEG, PNG, WebP · ≤ {formatBytes(originalPhotoLimit(maxUploadBytes))}
          </span>
        </div>
        {headerAccessory}

        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragActive(false);
            void handleFile(e.dataTransfer.files[0]);
          }}
          className={`mt-3 rounded-[12px] border border-dashed p-3.5 transition-colors ${
            dragActive
              ? "border-copper bg-copper/8"
              : "border-border-subtle bg-obsidian/50"
          }`}
        >
          {uploadedImage ? (
            <div className="flex items-center gap-3.5">
              <div className="relative h-20 w-20 shrink-0 overflow-hidden rounded-[10px] border border-border-subtle bg-raised">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={uploadedImage.previewUrl}
                  alt="Selected input preview"
                  className="h-full w-full object-cover"
                />
                <button
                  type="button"
                  onClick={onClearImage}
                  disabled={isGenerating}
                  aria-label="Remove uploaded image"
                  className="absolute right-0 top-0 flex size-11 items-start justify-end rounded-[8px] p-1 text-ink-primary disabled:opacity-40"
                >
                  <span className="grid size-6 place-items-center rounded-full bg-obsidian/85">
                    <X className="h-3.5 w-3.5" />
                  </span>
                </button>
              </div>

              <div className="min-w-0 flex-1 space-y-1.5">
                <p
                  className="truncate text-xs font-medium text-ink-primary"
                  title={uploadedImage.file.name}
                >
                  {uploadedImage.file.name}
                </p>
                <p className="text-[11px] text-ink-secondary">
                  {uploadedImage.width} × {uploadedImage.height} ·{" "}
                  {formatBytes(uploadedImage.sizeBytes)}
                </p>
                <div className="flex flex-wrap items-center gap-2 pt-0.5">
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={isGenerating}
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <ImagePlus className="h-3.5 w-3.5 text-ink-secondary" />
                    Change Image
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={isGenerating}
                    onClick={() => setCameraOpen(true)}
                  >
                    <Camera className="h-3.5 w-3.5 text-ink-secondary" />
                    Retake Photo
                  </Button>
                </div>
              </div>
            </div>
          ) : (
            <div className="flex flex-col items-center py-4 text-center">
              <div className="mb-2.5 flex h-10 w-10 items-center justify-center rounded-[10px] border border-border-subtle bg-raised text-ink-secondary">
                <Upload className="h-4 w-4" strokeWidth={1.75} />
              </div>
              <p className="text-xs font-medium text-ink-primary">
                Drop an object photo here
              </p>
              <p className="mt-1 text-[11px] text-ink-secondary">
                Single opaque foreground object works best
              </p>
              <div className="mt-3.5 flex flex-wrap items-center justify-center gap-2">
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={isGenerating}
                  onClick={() => fileInputRef.current?.click()}
                >
                  <ImagePlus className="h-3.5 w-3.5 text-copper" />
                  Browse Files
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={isGenerating}
                  onClick={() => setCameraOpen(true)}
                >
                  <Camera className="h-3.5 w-3.5 text-ink-secondary" />
                  Take Photo
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  className="hidden md:inline-flex"
                  disabled={isGenerating}
                  onClick={() => setPhoneOpen(true)}
                >
                  <Smartphone className="h-3.5 w-3.5 text-ink-secondary" />
                  Use Phone
                </Button>
              </div>
            </div>
          )}
        </div>

        {validationError ? (
          <AlertBanner tone="error" className="mt-3">
            {validationError}
          </AlertBanner>
        ) : null}

        {uploadedImage?.warning ? (
          <AlertBanner tone="info" className="mt-3">
            {uploadedImage.warning}
          </AlertBanner>
        ) : null}

        <PhotoTips />
      </div>

      <hr className="my-5 border-border-subtle/80" />

      {/* Model Settings — strictly capability-gated */}
      <div className="space-y-3.5">
        <h2 className="text-sm font-semibold text-ink-primary">Model Settings</h2>

        {showProviderSelector && (
          <Select
            id="provider-select"
            label="Verified Provider"
            value={selectedProvider}
            disabled={isGenerating}
            onChange={(e) => onProviderChange(e.target.value)}
            options={verifiedProviders.map((p) => ({
              value: p.id,
              label: p.label,
            }))}
          />
        )}

        {verifiedProviders.length === 1 && activeProvider && (
          <div className="rounded-[10px] border border-border-subtle bg-obsidian/55 px-3.5 py-2.5">
            <p className="text-[10px] font-medium uppercase tracking-wider text-ink-secondary">
              Verified Provider
            </p>
            <p className="mt-1 text-xs font-medium text-ink-primary">
              {activeProvider.label}
            </p>
          </div>
        )}

        {onModeChange && (
          <ShapeModeSelect
            id="shape-mode"
            modes={modes}
            value={mode}
            onChange={onModeChange}
            disabled={isGenerating}
          />
        )}

        {(mode === "round" || mode === "box") && onBackImageValidated ? (
          <div className="rounded-[10px] border border-border-subtle bg-obsidian/55 p-3 space-y-2.5">
            <input
              ref={backInputRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              className="sr-only"
              aria-label="Choose optional back label photo"
              disabled={isGenerating}
              onChange={(e) => {
                void handleBackFile(e.target.files?.[0]);
                e.target.value = "";
              }}
            />
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-ink-primary">
                Back Label Photo
              </span>
              <span className="text-[11px] text-ink-muted">Optional</span>
            </div>
            {backImage ? (
              <div className="flex items-center justify-between gap-2.5 rounded-[8px] border border-border-subtle bg-panel p-2">
                <div className="flex min-w-0 items-center gap-2.5">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={backImage.previewUrl}
                    alt="Back label preview"
                    className="h-10 w-10 shrink-0 rounded-[6px] border border-border-subtle object-cover"
                  />
                  <span className="truncate text-xs text-ink-primary">
                    {backImage.file.name}
                  </span>
                </div>
                {onClearBackImage ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={isGenerating}
                    onClick={onClearBackImage}
                  >
                    Clear
                  </Button>
                ) : null}
              </div>
            ) : (
              <p className="text-[11px] leading-snug text-ink-secondary">
                Add a photo of the back so rear labels and nutrition text stay sharp instead of colour-matched.
              </p>
            )}
            <Button
              variant="secondary"
              size="sm"
              disabled={isGenerating}
              onClick={() => backInputRef.current?.click()}
            >
              <ImagePlus className="h-3.5 w-3.5 text-copper" />
              {backImage ? "Change Back Photo" : "Add Back Photo"}
            </Button>
          </div>
        ) : null}

        {mode === "box" && onDepthRatioChange ? (
          <div className="rounded-[10px] border border-border-subtle bg-obsidian/55 p-3 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <label htmlFor="box-depth-ratio" className="text-xs font-medium text-ink-primary">
                Box Depth ÷ Width
              </label>
              <span className="font-mono text-[11px] text-copper">
                {depthRatio.toFixed(2)}×
              </span>
            </div>
            <input
              id="box-depth-ratio"
              type="range"
              min="0.08"
              max="1.50"
              step="0.02"
              value={depthRatio}
              disabled={isGenerating}
              onChange={(e) => onDepthRatioChange(e.currentTarget.valueAsNumber)}
              className="h-8 w-full accent-copper"
            />
            <div className="flex flex-wrap gap-1.5">
              {[
                { label: "Thin / Book", ratio: 0.12 },
                { label: "Carton", ratio: 0.35 },
                { label: "Deep Box", ratio: 0.65 },
                { label: "Cube", ratio: 1.0 },
              ].map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  disabled={isGenerating}
                  onClick={() => onDepthRatioChange(preset.ratio)}
                  className={`min-h-[28px] rounded-[6px] border px-2 py-0.5 text-[11px] font-medium transition-colors ${
                    Math.abs(depthRatio - preset.ratio) < 0.015
                      ? "border-copper/60 bg-copper/15 text-copper"
                      : "border-border-subtle bg-panel text-ink-secondary hover:text-ink-primary"
                  }`}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>
        ) : null}

        {onDelightChange ? (
          <div className="rounded-[10px] border border-border-subtle bg-obsidian/55 px-3.5 py-2.5">
            <CopperSwitch
              id="delight-glare-switch"
              label="Suppress specular glare"
              labelClassName="text-xs font-medium text-ink-primary"
              checked={delight}
              disabled={isGenerating}
              onCheckedChange={onDelightChange}
            />
            <p className="mt-1 text-[11px] leading-snug text-ink-secondary">
              Attenuates glossy reflections on shiny plastic, cans, and bottles.
            </p>
          </div>
        ) : null}

        {onQualityChange && qualityOptions.length >= 2 && (
          <QualitySelect
            id="quality-select"
            options={qualityOptions}
            value={quality}
            onChange={onQualityChange}
            disabled={isGenerating}
          />
        )}

        {showBgRemovalToggle && mode === "auto" && (
          <div className="flex items-center justify-between rounded-[10px] border border-border-subtle bg-obsidian/55 px-3.5 py-2.5">
            <CopperSwitch
              id="bg-removal-switch"
              label="Background Removal"
              labelClassName="text-xs font-medium text-ink-primary"
              checked={removeBackground}
              disabled={isGenerating}
              onCheckedChange={onRemoveBackgroundChange}
            />
          </div>
        )}

        {betterShapeAvailable && mode === "auto" && onBetterShapeChange ? (
          <div className="rounded-[10px] border border-border-subtle bg-obsidian/55 px-3.5 py-2.5">
            <CopperSwitch
              id="better-shape-switch"
              label="Better shape (slower)"
              labelClassName="text-xs font-medium text-ink-primary"
              checked={betterShape}
              disabled={isGenerating}
              onCheckedChange={onBetterShapeChange}
            />
            <p className="mt-1.5 text-[11px] leading-snug text-ink-secondary">
              {betterShape
                ? "Adds a second AI for cleaner shape and hidden sides. About 2–3 minutes."
                : "Quick: about 30 seconds. Turn on for a cleaner shape (about 2–3 minutes)."}
            </p>
          </div>
        ) : null}

        {onPreviewForeground ? (
          <div className="rounded-[10px] border border-border-subtle bg-obsidian/55 p-3 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-ink-primary">
                Foreground Mask
              </span>
              {onClearForeground ? (
                <Badge tone="copper" dot>
                  Reviewed mask active
                </Badge>
              ) : (
                <span className="text-[11px] text-ink-muted">Automatic</span>
              )}
            </div>

            {onClearForeground && reviewedCutoutUrl ? (
              <div className="flex items-center gap-2.5 rounded-[8px] border border-border-subtle bg-panel p-2">
                <div
                  className="h-12 w-12 shrink-0 overflow-hidden rounded-[6px] border border-border-subtle"
                  style={{
                    backgroundImage:
                      "repeating-conic-gradient(#1b1b1e 0% 25%, #121214 0% 50%)",
                    backgroundSize: "10px 10px",
                  }}
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={reviewedCutoutUrl}
                    alt="Reviewed foreground cutout preview"
                    className="h-full w-full object-contain"
                  />
                </div>
                <p className="text-[11px] leading-snug text-ink-secondary">
                  Edited mask will guide local SF3D object cropping and background cleanup.
                </p>
              </div>
            ) : (
              <p className="text-[11px] leading-relaxed text-ink-secondary">
                Inspect the isolated cutout and erase reflections or stray background before generating.
              </p>
            )}

            <div className="flex flex-wrap gap-2">
              <Button
                size="lg"
                variant="secondary"
                disabled={isGenerating}
                onClick={onPreviewForeground}
              >
                {onClearForeground
                  ? "Review foreground again"
                  : "Preview foreground"}
              </Button>
              {onClearForeground ? (
                <Button
                  size="lg"
                  variant="ghost"
                  disabled={isGenerating}
                  onClick={onClearForeground}
                >
                  Clear reviewed mask
                </Button>
              ) : null}
            </div>
          </div>
        ) : null}

        {verifiedProviders.length === 0 && (
          <div className="rounded-[10px] border border-border-subtle bg-obsidian/55 px-3.5 py-2.5 text-xs leading-relaxed text-ink-secondary">
            <p className="font-medium text-ink-primary">
              Server-side provider pending
            </p>
            <p className="mt-1 text-[11px]">
              Provider options appear automatically once the backend verifies an
              active image-to-3D endpoint.
            </p>
          </div>
        )}

        {consentRequired ? (
          /* Photos may reach a hosted provider (a configured fallback): ask first. */
          <div className="rounded-[10px] border border-border-subtle bg-obsidian/55 px-3.5 py-3">
            <Checkbox
              id="external-processing-consent"
              checked={allowExternalProcessing}
              disabled={isGenerating}
              onCheckedChange={onAllowExternalProcessingChange}
              label={
                <span>
                  Allow server-side upload (EXIF stripped) if generation uses a hosted 3D
                  inference provider. Hidden surfaces are inferred, not measured.
                </span>
              }
            />
          </div>
        ) : (
          <p className="rounded-[10px] border border-border-subtle bg-obsidian/55 px-3.5 py-3 text-[11px] leading-relaxed text-ink-secondary">
            Your photo is processed on this server only (location data removed).
            Hidden surfaces are inferred, not measured.
          </p>
        )}
      </div>

      {/* Primary CTA */}
      <div className="mt-5 pt-2 lg:mt-auto">
        <Button
          variant="primary"
          size="lg"
          loading={isGenerating}
          disabled={
            !uploadedImage ||
            (consentRequired && !allowExternalProcessing) ||
            isGenerating ||
            generationBlocked
          }
          onClick={onGenerate}
          className="w-full"
        >
          {!isGenerating ? (
            <Sparkles className="h-4 w-4" strokeWidth={2} />
          ) : null}
          <span>{isGenerating ? "Generating 3D…" : "Generate 3D"}</span>
        </Button>
      </div>
      {cameraOpen && !isGenerating && (
        <CameraCaptureDialog
          onClose={() => setCameraOpen(false)}
          onCapture={(file) => {
            setCameraOpen(false);
            void handleFile(file);
          }}
          onGallery={() => {
            fileInputRef.current?.click();
            setCameraOpen(false);
          }}
          onNativeCamera={() => {
            cameraInputRef.current?.click();
            setCameraOpen(false);
          }}
        />
      )}
      <PhoneCaptureDialog
        open={phoneOpen}
        onClose={() => setPhoneOpen(false)}
        onJob={(jobId) => {
          setPhoneOpen(false);
          onPhoneJob(jobId);
        }}
      />
    </aside>
  );
}
