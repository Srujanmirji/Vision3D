import { shrinkForUpload, VIEW_UPLOAD_MAX_EDGE } from "./uploadImage";

export type JobStatus = "queued" | "processing" | "succeeded" | "failed";

export type ModelAppearance = "baked_texture" | "native_texture" | "native_material" | "shape_only";

export type ApiErrorCode =
  | "INVALID_IMAGE"
  | "PROVIDER_UNAVAILABLE"
  | "QUOTA_EXCEEDED"
  | "TIMEOUT"
  | "INVALID_MODEL"
  | "CANCELLED"
  | "INTERRUPTED"
  | "INVALID_REQUEST"
  | "CONSENT_REQUIRED"
  | "ORIGIN_FORBIDDEN"
  | "RATE_LIMITED"
  | "QUEUE_FULL"
  | "QUEUE_TIMEOUT"
  | "JOB_FINISHED"
  | "NOT_FOUND"
  | "EXPIRED"
  | "CAPTURE_USED"
  | "CAPTURE_UNAVAILABLE"
  | "SCAN_MODE_UNAVAILABLE"
  | "NETWORK_ERROR"
  | "UNKNOWN_ERROR";

export interface ApiErrorPayload {
  code: ApiErrorCode;
  message: string;
}

export class Vision3DApiError extends Error {
  readonly code: ApiErrorCode;
  readonly status: number;

  constructor(code: ApiErrorCode, message: string, status = 0) {
    super(message);
    this.name = "Vision3DApiError";
    this.code = code;
    this.status = status;
  }
}

export interface QualityOption {
  id: string;
  label: string;
  description?: string;
}

export interface ProviderCapability {
  id: string;
  label: string;
  verified: boolean;
  operator_configured?: boolean;
  supports_background_removal?: boolean;
  quality_options?: QualityOption[];
}

export interface HealthResponse {
  status: string;
  providers?: ProviderCapability[];
  fallback_provider?: ProviderCapability | null;
  provider_chain?: ProviderCapability[];
  inference?: {
    state: InferenceState;
    active_jobs: number;
    last_successful_provider: string | null;
  };
  max_upload_bytes?: number;
  retention_days?: number;
  share_ttl_seconds?: number;
  poll_timeout_seconds?: number;
  /** False when generation runs only on the server's own machine; consent is then not needed. */
  external_processing?: boolean;
  foreground_preview?: boolean;
  rebuild_texture?: boolean;
  /** Object Capture is installed on the server's Mac: many photos of one object, measured geometry. */
  scan_mode?: boolean;
  scan_photo_range?: [number, number];
  /** Four-photo mode (front, left, back, right) is installed on the server's Mac. */
  four_view_mode?: boolean;
  surface_detail_views?: boolean;
  /** The slower hybrid shape step can be requested per photo. */
  better_shape?: boolean;
  /** Round-object mode is available (needs local processing on the server). */
  round_mode?: boolean;
  /** Box mode is available (needs local processing on the server). */
  box_mode?: boolean;
  /** Optional reconstruction quality tiers when supported by the server. */
  quality_options?: QualityOption[];
}

export interface JobCreatedResponse {
  job_id: string;
  status: JobStatus;
}

export interface JobStatusResponse {
  job_id: string;
  status: JobStatus;
  stage?: string | null;
  progress?: number | null;
  error?: ApiErrorPayload | null;
  model_id?: string | null;
  provider?: string | null;
  created_at?: string;
  updated_at?: string;
}

export interface JobHistoryResponse {
  jobs: JobStatusResponse[];
}

export interface ModelAsset {
  id: string;
  name: string;
  glb_url: string;
  usdz_url?: string | null;
  thumbnail_url?: string | null;
  provider?: string;
  vertices?: number;
  triangles?: number;
  bounds_extent?: [number, number, number];
  appearance?: ModelAppearance;
  byte_size?: number | null;
  created_at: string;
  is_sample?: boolean;
  /** Where the source photo was taken from, in the served model's coordinates (SF3D models only). */
  photo_camera?: PhotoCamera | null;
  fidelity?: Fidelity | null;
  placement?: Placement;
  /** Set only after the owner enters a real measurement: width, height, depth in metres. */
  measured_dimensions_m?: [number, number, number] | null;
  /** Which sides the owner measured; the other sides in measured_dimensions_m are proportional estimates. */
  measured_axes?: MeasuredAxis[];
  photo_url?: string | null;
  /** Set when the photo's own pixels were projected onto the texture. Hidden sides remain generated. */
  texture_match?: TextureMatch | null;
  /** Set when the optional hybrid step replaced SF3D's shape with Hunyuan3D-2mini's. */
  hybrid?: { registration_error: number; texture: TextureMatch } | null;
  /** Four-photo models: share of the surface the photos saw and each photo's outline match. */
  multiview?: {
    observed_fraction: number;
    views: { view: ViewName; outline_iou: number; azimuth_offset_deg?: number | null; used_for_texture?: boolean | null }[];
  } | null;
  tags?: string[];
  annotations?: Annotation[];
}

export interface Annotation {
  id: string;
  position: Vec3;
  normal: Vec3;
  label: string;
}

export type MaterialPreset =
  | "default"
  | "matte"
  | "plastic"
  | "metal"
  | "ceramic"
  | "frosted_glass";

export type ExportFormat = "glb" | "obj" | "stl";

export interface TextureMatch {
  observed_fraction: number;
  delta_e_before: number;
  delta_e_after: number;
}

export type Vec3 = [number, number, number];

export interface PhotoCamera {
  position: Vec3;
  target: Vec3;
  up: Vec3;
  fov_deg: number;
}

export interface Fidelity {
  silhouette_iou: number;
  width_ratio: number;
  height_ratio: number;
  depth_to_width: number;
  flags: string[];
  advice: string[];
}

export type MeasuredAxis = "width" | "height" | "depth";

export type SizeUnit = "mm" | "cm" | "m" | "in";

export interface Measurement {
  axis: MeasuredAxis;
  meters: number;
}

export interface Placement {
  /** Unit quaternion x, y, z, w. */
  rotation: [number, number, number, number];
  on_floor: boolean;
  /** One measurement scales uniformly; more than one needs `stretch` (each measured side matched exactly). */
  measurements: Measurement[];
  stretch: boolean;
  /** Only how sizes are displayed, here and on shared links. */
  unit: SizeUnit;
  /** Optional PBR surface material preset baked into the placed GLB. */
  material?: MaterialPreset;
}

export interface ModelListResponse {
  models: ModelAsset[];
}

export interface CaptureSession {
  token: string;
  capture_url: string;
  expires_at: string;
}

export interface CaptureInfo {
  expires_at: string;
  received: boolean;
}

export interface ShareResponse {
  token: string;
  share_id: string;
  mobile_url: string;
  expires_at?: string | null;
}

/** A live link as listed later: never the token, only an id to revoke it by. */
export interface ShareLink {
  share_id: string;
  expires_at: string;
}

export interface SharedAssetResponse {
  model_id?: string;
  name: string;
  glb_url: string;
  usdz_url?: string | null;
  expires_at?: string | null;
  appearance?: ModelAppearance;
  is_sample?: boolean;
  measured_dimensions_m?: [number, number, number] | null;
  measured_axes?: MeasuredAxis[];
  unit?: SizeUnit;
  annotations?: Annotation[];
}

/** auto: AI reconstruction. round: bottle/can/jar built from the silhouette with the photo wrapped on. */
export type GenerationMode = "auto" | "round" | "box";

export interface CreateJobOptions {
  allow_external_processing: boolean;
  provider?: string;
  remove_background?: boolean;
  /** Add the slower hybrid shape step (Hunyuan3D-2mini), when the server offers it. */
  better_shape?: boolean;
  mode?: GenerationMode;
  quality?: string;
  reviewedForeground?: ReviewedForeground;
  /** Optional back label photo for Round or Box mode. */
  backImage?: File;
  /** Optional depth-to-width ratio (0.05–2.0) for Box mode. */
  depthRatio?: number;
  /** Suppress localized specular glare on projected textures. */
  delight?: boolean;
}

export interface ReviewedForeground {
  upload: File;
  mask: Blob;
  cutoutPreviewUrl?: string;
}

export interface ForegroundPreview {
  upload: File;
  width: number;
  height: number;
  crop: [number, number, number, number];
  mask_png: string;
  cutout_png: string;
}

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  if (configured) {
    return configured.replace(/\/+$/, "");
  }
  return "/api";
}

export function getPublicAppUrl(): string | null {
  const configured = process.env.NEXT_PUBLIC_PUBLIC_APP_URL?.trim();
  if (configured) {
    return configured.replace(/\/+$/, "");
  }
  if (typeof window !== "undefined") {
    return window.location.origin;
  }
  return null;
}

export function isLocalhostUrl(url: string): boolean {
  try {
    const parsed = new URL(url);
    return (
      parsed.hostname === "localhost" ||
      parsed.hostname === "127.0.0.1" ||
      parsed.hostname === "0.0.0.0" ||
      parsed.hostname === "::1" ||
      parsed.hostname.endsWith(".local")
    );
  } catch {
    return true;
  }
}

export function isHttpsUrl(url: string): boolean {
  try {
    return new URL(url).protocol === "https:";
  } catch {
    return false;
  }
}

export function getModelDownloadUrl(model: ModelAsset): string {
  if (model.is_sample) return model.glb_url;
  const sep = model.glb_url.includes("?") ? "&" : "?";
  return `${model.glb_url}${sep}download=true`;
}

export function formatAppearanceLabel(appearance?: ModelAppearance): string | null {
  if (appearance === "baked_texture") return "Baked Texture";
  if (appearance === "native_texture") return "Textured";
  if (appearance === "native_material") return "Original Materials";
  if (appearance === "shape_only") return "Shape Only";
  return null;
}

async function parseErrorResponse(res: Response): Promise<Vision3DApiError> {
  try {
    const data = (await res.json()) as {
      code?: string;
      message?: string;
      detail?: string | { code?: string; message?: string };
      error?: { code?: string; message?: string };
    };
    const nested =
      data.error ??
      (typeof data.detail === "object" && data.detail !== null ? data.detail : undefined);
    const code = (nested?.code ?? data.code ?? statusToCode(res.status)) as ApiErrorCode;
    const message =
      nested?.message ??
      data.message ??
      (typeof data.detail === "string" ? data.detail : null) ??
      `Request failed with status ${res.status}.`;
    return new Vision3DApiError(code, message, res.status);
  } catch {
    return new Vision3DApiError(
      statusToCode(res.status),
      `Server responded with status ${res.status}.`,
      res.status
    );
  }
}

function statusToCode(status: number): ApiErrorCode {
  if (status === 400 || status === 413 || status === 422) return "INVALID_IMAGE";
  if (status === 404) return "NOT_FOUND";
  if (status === 410) return "EXPIRED";
  if (status === 429) return "QUOTA_EXCEEDED";
  if (status === 502 || status === 503 || status === 530) return "PROVIDER_UNAVAILABLE";
  if (status === 504) return "TIMEOUT";
  return "UNKNOWN_ERROR";
}

function abortReason(signal: AbortSignal): unknown {
  return signal.reason ?? new DOMException("Request cancelled.", "AbortError");
}

function checkAbort(signal?: AbortSignal | null) {
  if (signal?.aborted) throw abortReason(signal);
}

function timedSignal(caller: AbortSignal | undefined | null, ms: number) {
  const controller = new AbortController();
  const forward = () => controller.abort(caller ? abortReason(caller) : undefined);
  const timer = setTimeout(() => controller.abort(new DOMException("Request timed out.", "TimeoutError")), ms);
  if (caller?.aborted) forward();
  else caller?.addEventListener("abort", forward, { once: true });
  return {
    signal: controller.signal,
    dispose() {
      clearTimeout(timer);
      caller?.removeEventListener("abort", forward);
    },
  };
}

const REQUEST_TIMEOUT_MS = 30_000;
/** Uploads include the photo body, which can take much longer on a phone connection. */
const UPLOAD_TIMEOUT_MS = 120_000;
const SCAN_UPLOAD_TIMEOUT_MS = 600_000; // dozens of photos over a home connection

async function request<T>(
  path: string, init: RequestInit, consume: (response: Response) => Promise<T>,
  timeoutMs = REQUEST_TIMEOUT_MS,
): Promise<T> {
  const caller = init.signal;
  const { signal, dispose } = timedSignal(caller, timeoutMs);
  try {
    const response = await fetch(`${getApiBaseUrl()}${path}`, {
      credentials: "include", ...init, cache: "no-store", signal,
    });
    if (!response.ok) throw await parseErrorResponse(response);
    return await consume(response);
  } catch (error) {
    checkAbort(caller);
    if (signal.aborted) {
      throw new Vision3DApiError(
        "TIMEOUT",
        timeoutMs > REQUEST_TIMEOUT_MS
          ? "The upload took too long. Check your connection and try again."
          : "The server did not respond in time.",
      );
    }
    if (error instanceof Vision3DApiError) throw error;
    throw new Vision3DApiError("NETWORK_ERROR", "Cannot reach the Vision3D backend or read its response.");
  } finally {
    dispose();
  }
}

async function requestJson<T>(path: string, init: RequestInit = {}, timeoutMs?: number): Promise<T> {
  return request(path, init, async (response) => (
    response.status === 204 ? undefined as T : (await response.json()) as T
  ), timeoutMs);
}

function privateModelPath(id: string): string {
  return `/v1/models/${encodeURIComponent(id)}/glb`;
}

function proxyPrivateAsset(model: ModelAsset): ModelAsset {
  return { ...model, glb_url: `${getApiBaseUrl()}${privateModelPath(model.id)}` };
}

export async function downloadModel(model: ModelAsset, signal?: AbortSignal): Promise<Blob> {
  const blob = model.is_sample
    ? await fetch(model.glb_url, { signal }).then(async (response) => {
        if (!response.ok) throw await parseErrorResponse(response);
        return response.blob();
      })
    : await request(`${privateModelPath(model.id)}?download=true`, { signal }, (response) => response.blob());
  const header = new Uint8Array(await blob.slice(0, 4).arrayBuffer());
  if (header.join(",") !== "103,108,84,70") {
    throw new Vision3DApiError("INVALID_MODEL", "The server did not return a GLB file.");
  }
  return blob;
}

export type InferenceState = "unconfigured" | "unverified" | "busy" | "ready" | "degraded";

export async function checkHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/health", { method: "GET", signal }, 8000);
}

export async function previewForeground(
  file: File,
  signal: AbortSignal,
  clearHoles = false,
): Promise<ForegroundPreview> {
  const upload = await shrinkForUpload(file);
  const body = new FormData();
  body.append("image", upload);
  if (clearHoles) body.append("clear_holes", "true");
  const preview = await requestJson<Omit<ForegroundPreview, "upload">>("/v1/preprocessing/foreground", {
    method: "POST",
    body,
    signal,
  }, UPLOAD_TIMEOUT_MS);
  return { ...preview, upload };
}

export async function createJob(
  file: File,
  options: CreateJobOptions,
  signal?: AbortSignal
): Promise<JobCreatedResponse> {
  const formData = new FormData();
  formData.append("image", options.reviewedForeground?.upload ?? await shrinkForUpload(file));
  if (options.reviewedForeground) {
    formData.append("foreground_mask", options.reviewedForeground.mask, "foreground.png");
  }
  if (options.backImage && (options.mode === "round" || options.mode === "box")) {
    formData.append("back_image", await shrinkForUpload(options.backImage));
  }
  if (typeof options.depthRatio === "number" && options.mode === "box") {
    formData.append("depth_ratio", String(options.depthRatio));
  }
  if (options.delight) {
    formData.append("delight", "true");
  }
  formData.append(
    "allow_external_processing",
    String(options.allow_external_processing)
  );
  if (options.provider) {
    formData.append("provider", options.provider);
  }
  if (options.better_shape) formData.append("better_shape", "true");
  if (typeof options.remove_background === "boolean") {
    formData.append("remove_background", String(options.remove_background));
  }
  if (options.mode && options.mode !== "auto") {
    formData.append("mode", options.mode);
  }
  if (options.quality) {
    formData.append("quality", options.quality);
  }

  return requestJson<JobCreatedResponse>("/v1/jobs", {
    method: "POST",
    body: formData,
    signal,
  }, UPLOAD_TIMEOUT_MS);
}

/** Scan mode: overlapping photos of one object from all around, reconstructed on the server's Mac. */
export async function createScanJob(files: File[], signal?: AbortSignal): Promise<JobCreatedResponse> {
  const formData = new FormData();
  for (const file of files) formData.append("images", await shrinkForUpload(file));
  return requestJson<JobCreatedResponse>("/v1/scans", { method: "POST", body: formData, signal }, SCAN_UPLOAD_TIMEOUT_MS);
}

export type ViewName = "front" | "left" | "back" | "right" | "top" | "bottom";
export type FourViews = Partial<Record<ViewName, File>>;

export function hasShapePhotos(views: FourViews): boolean {
  return Boolean(views.front && (views.left || views.back || views.right));
}

/** Front plus at least one side for shape, with optional top and bottom texture photos. */
export async function createViewsJob(
  views: FourViews,
  signal?: AbortSignal,
  delight = false,
): Promise<JobCreatedResponse> {
  return sendViews("/v1/views", views, signal, delight);
}

async function sendViews(
  path: string,
  views: FourViews,
  signal?: AbortSignal,
  delight = false,
): Promise<JobCreatedResponse> {
  const formData = new FormData();
  for (const [view, file] of Object.entries(views)) {
    if (file) formData.append(view, await shrinkForUpload(file, VIEW_UPLOAD_MAX_EDGE));
  }
  if (delight) formData.append("delight", "true");
  return requestJson<JobCreatedResponse>(path, { method: "POST", body: formData, signal }, SCAN_UPLOAD_TIMEOUT_MS);
}

export function rebuildTexture(
  modelId: string,
  views: FourViews,
  signal?: AbortSignal,
  delight = false,
): Promise<JobCreatedResponse> {
  return sendViews(`/v1/models/${encodeURIComponent(modelId)}/texture/views`, views, signal, delight);
}

function textureDraftPath(jobId: string): string {
  return `/v1/jobs/${encodeURIComponent(jobId)}/texture`;
}

export function texturePreviewUrl(jobId: string): string {
  return `${getApiBaseUrl()}${textureDraftPath(jobId)}/glb`;
}

export async function saveTexture(jobId: string, signal?: AbortSignal): Promise<ModelAsset> {
  const model = await requestJson<ModelAsset>(`${textureDraftPath(jobId)}/save`, { method: "POST", signal });
  return proxyPrivateAsset(model);
}

export async function discardTexture(jobId: string, signal?: AbortSignal): Promise<void> {
  await request(textureDraftPath(jobId), { method: "DELETE", signal }, async () => undefined);
}

/** Re-run an existing quick one-photo model with the slower hybrid shape step; the result is a new model. */
export async function improveModel(modelId: string, signal?: AbortSignal): Promise<JobCreatedResponse> {
  return requestJson<JobCreatedResponse>(`/v1/models/${encodeURIComponent(modelId)}/better-shape`, {
    method: "POST", signal,
  });
}

/** Use an existing exact model (binary glTF) instead of reconstructing one. */
export async function importModel(file: File, signal?: AbortSignal): Promise<JobCreatedResponse> {
  const formData = new FormData();
  formData.append("model", file);
  return requestJson<JobCreatedResponse>("/v1/models/import", { method: "POST", body: formData, signal }, UPLOAD_TIMEOUT_MS);
}

export async function getJobStatus(
  jobId: string,
  signal?: AbortSignal
): Promise<JobStatusResponse> {
  return requestJson<JobStatusResponse>(`/v1/jobs/${encodeURIComponent(jobId)}`, {
    method: "GET",
    signal,
  });
}

export async function cancelJob(
  jobId: string,
  signal?: AbortSignal
): Promise<JobStatusResponse> {
  return requestJson<JobStatusResponse>(`/v1/jobs/${encodeURIComponent(jobId)}`, {
    method: "DELETE",
    signal,
  });
}

export async function getModel(modelId: string, signal?: AbortSignal): Promise<ModelAsset> {
  const model = await requestJson<ModelAsset>(`/v1/models/${encodeURIComponent(modelId)}`, {
    method: "GET",
    signal,
  });
  return proxyPrivateAsset(model);
}

export async function savePlacement(
  modelId: string, placement: Placement, signal?: AbortSignal,
): Promise<ModelAsset> {
  const model = await requestJson<ModelAsset>(`/v1/models/${encodeURIComponent(modelId)}/placement`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(placement),
    signal,
  });
  return proxyPrivateAsset(model);
}

export async function updateModelMeta(
  modelId: string,
  patch: { name?: string; tags?: string[] },
  signal?: AbortSignal,
): Promise<ModelAsset> {
  const model = await requestJson<ModelAsset>(`/v1/models/${encodeURIComponent(modelId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
    signal,
  });
  return proxyPrivateAsset(model);
}

export async function saveModelAnnotations(
  modelId: string,
  annotations: Annotation[],
  signal?: AbortSignal,
): Promise<ModelAsset> {
  const model = await requestJson<ModelAsset>(`/v1/models/${encodeURIComponent(modelId)}/annotations`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ annotations }),
    signal,
  });
  return proxyPrivateAsset(model);
}

export interface ExportAssetResult {
  blob: Blob;
  watertight?: boolean;
  triangles?: number;
}

export async function exportModelFormat(
  model: ModelAsset,
  format: ExportFormat,
  triangles?: number,
  signal?: AbortSignal,
): Promise<ExportAssetResult> {
  const params = new URLSearchParams({ format });
  if (triangles) params.set("triangles", String(triangles));
  return request(
    `/v1/models/${encodeURIComponent(model.id)}/export?${params.toString()}`,
    { method: "GET", signal },
    async (response) => {
      const wtHeader = response.headers.get("X-Vision3D-Watertight");
      const triHeader = response.headers.get("X-Vision3D-Triangles");
      const blob = await response.blob();
      return {
        blob,
        watertight: wtHeader === null ? undefined : wtHeader === "true",
        triangles: triHeader ? Number(triHeader) : undefined,
      };
    },
    UPLOAD_TIMEOUT_MS,
  );
}

/** The framed cutout the model was generated from, as an object URL the caller must revoke. */
export async function fetchModelPhoto(modelId: string, signal?: AbortSignal): Promise<string> {
  const blob = await request(
    `/v1/models/${encodeURIComponent(modelId)}/photo`, { signal }, (response) => response.blob(),
  );
  return URL.createObjectURL(blob);
}

export async function listModels(signal?: AbortSignal): Promise<ModelAsset[]> {
  const models: ModelAsset[] = [];
  const limit = 100;
  while (true) {
    const page = await requestJson<ModelListResponse>(
      `/v1/models?limit=${limit}&offset=${models.length}`, { signal },
    );
    models.push(...page.models.map(proxyPrivateAsset));
    if (page.models.length < limit) return models;
  }
}

export async function listJobs(offset = 0, limit = 20, signal?: AbortSignal): Promise<JobStatusResponse[]> {
  const result = await requestJson<JobHistoryResponse>(
    `/v1/jobs?limit=${limit}&offset=${offset}`, { signal },
  );
  return result.jobs;
}

export function jobStatusLabel(job: JobStatusResponse): string {
  if (job.stage === "cancelled" || job.error?.code === "CANCELLED") return "Cancelled";
  return {
    queued: "Queued", processing: "Processing", succeeded: "Completed", failed: "Failed",
  }[job.status];
}

export function jobStageLabel(stage?: string | null): string | undefined {
  switch (stage) {
    case "queued": return "Waiting for the generation worker";
    case "contacting_provider": return "Connecting to the AI provider";
    case "provider_preprocessing": return "Preparing the image with the provider";
    case "provider_generation": return "Submitting the reconstruction request";
    case "provider_queued": return "Waiting in the provider queue";
    case "provider_running": return "The provider is processing the request";
    case "retrying": return "Retrying the provider connection";
    case "downloading": return "Retrieving the generated mesh";
    case "validating": return "Validating the GLB and preparing the asset";
    case "refining_shape": return "Refining the shape with Hunyuan3D-2mini (about 2 minutes)";
    case "rebuilding_texture": return "Projecting the photos onto the saved mesh";
    default: return stage ?? undefined;
  }
}

export async function createShareLink(
  modelId: string,
  signal?: AbortSignal
): Promise<ShareResponse> {
  return requestJson<ShareResponse>(
    `/v1/models/${encodeURIComponent(modelId)}/share`,
    {
      method: "POST",
      signal,
    }
  );
}

export async function listShareLinks(modelId: string, signal?: AbortSignal): Promise<ShareLink[]> {
  return requestJson<ShareLink[]>(`/v1/models/${encodeURIComponent(modelId)}/shares`, { signal });
}

export async function revokeShareLink(modelId: string, shareId: string, signal?: AbortSignal): Promise<void> {
  await request(
    `/v1/models/${encodeURIComponent(modelId)}/shares/${encodeURIComponent(shareId)}`,
    { method: "DELETE", signal },
    async () => undefined,
  );
}

/** Desktop: start a phone-capture link owned by this session. */
export async function createCapture(signal?: AbortSignal): Promise<CaptureSession> {
  return requestJson<CaptureSession>("/v1/captures", { method: "POST", signal });
}

/** Phone: send front plus any of left, back and right for this link. Sends no session cookie. */
export async function sendViewsCapture(token: string, views: FourViews, signal?: AbortSignal): Promise<CaptureInfo> {
  const formData = new FormData();
  for (const [view, file] of Object.entries(views)) {
    if (file) formData.append(view, await shrinkForUpload(file, VIEW_UPLOAD_MAX_EDGE));
  }
  const upload = () => requestJson<CaptureInfo>(`/v1/captures/${encodeURIComponent(token)}/views`, {
    method: "POST", body: formData, credentials: "omit", signal,
  }, SCAN_UPLOAD_TIMEOUT_MS);
  const isInterrupted = (error: unknown) => error instanceof Vision3DApiError && (
    error.code === "NETWORK_ERROR" || error.code === "TIMEOUT" || error.status >= 500
  );
  const isUsed = (error: unknown) => error instanceof Vision3DApiError && error.code === "CAPTURE_USED";
  const checkReceipt = async (uploadError: unknown) => {
    try {
      return await getCaptureInfo(token, signal);
    } catch (statusError) {
      checkAbort(signal);
      throw isInterrupted(statusError) ? uploadError : statusError;
    }
  };

  try {
    return await upload();
  } catch (error) {
    if (!isInterrupted(error) && !isUsed(error)) throw error;
    // A lost response can leave the upload queued under this single-use token.
    const receipt = await checkReceipt(error);
    if (receipt.received) return receipt;
    if (isUsed(error)) throw error;
  }

  try {
    return await upload();
  } catch (error) {
    if (isInterrupted(error) || isUsed(error)) {
      const receipt = await checkReceipt(error);
      if (receipt.received) return receipt;
    }
    throw error;
  }
}

/** Desktop: the job ID once the phone has sent its photo, otherwise null. */
export async function getCaptureJob(token: string, signal?: AbortSignal): Promise<string | null> {
  const result = await requestJson<{ job_id: string | null }>(
    `/v1/captures/${encodeURIComponent(token)}/job`, { method: "GET", signal },
  );
  return result.job_id;
}

/** Phone: check the capture link. Sends no session cookie. */
export async function getCaptureInfo(token: string, signal?: AbortSignal): Promise<CaptureInfo> {
  return requestJson<CaptureInfo>(`/v1/captures/${encodeURIComponent(token)}`, {
    method: "GET", credentials: "omit", signal,
  });
}

/** Phone: send the one photo for this link. Sends no session cookie. */
export async function sendCapture(
  token: string,
  file: File,
  options: { allow_external_processing: boolean; mode?: GenerationMode },
  signal?: AbortSignal,
): Promise<CaptureInfo> {
  const formData = new FormData();
  formData.append("image", await shrinkForUpload(file));
  formData.append("allow_external_processing", String(options.allow_external_processing));
  if (options.mode && options.mode !== "auto") formData.append("mode", options.mode);
  return requestJson<CaptureInfo>(`/v1/captures/${encodeURIComponent(token)}`, {
    method: "POST", body: formData, credentials: "omit", signal,
  }, UPLOAD_TIMEOUT_MS);
}

export async function getSharedAsset(
  token: string,
  signal?: AbortSignal
): Promise<SharedAssetResponse> {
  const get = () => requestJson<SharedAssetResponse>(
    `/v1/share/${encodeURIComponent(token)}`,
    {
      method: "GET",
      credentials: "omit",
      signal,
    }
  );
  try {
    return await get();
  } catch (error) {
    if (!(error instanceof Vision3DApiError) || !(
      error.code === "NETWORK_ERROR" || error.code === "TIMEOUT" ||
      error.status >= 500
    )) throw error;
    await waitForPoll(750, signal ?? new AbortController().signal);
    return get();
  }
}

export async function deleteModel(
  modelId: string,
  signal?: AbortSignal
): Promise<void> {
  await requestJson<void>(`/v1/models/${encodeURIComponent(modelId)}`, {
    method: "DELETE",
    signal,
  });
}

function waitForPoll(ms: number, signal: AbortSignal): Promise<void> {
  checkAbort(signal);
  return new Promise((resolve, reject) => {
    function abort() {
      clearTimeout(timer);
      reject(abortReason(signal));
    }
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", abort);
      resolve();
    }, ms);
    signal.addEventListener("abort", abort, { once: true });
  });
}

export async function pollJobUntilDone(
  jobId: string,
  onUpdate: (status: JobStatusResponse) => void,
  caller?: AbortSignal,
  timeoutMs = 1530000,
): Promise<JobStatusResponse> {
  const { signal, dispose } = timedSignal(caller, timeoutMs);
  let delay = 1500;
  let connectionLostAt: number | null = null;
  try {
    while (true) {
      try {
        const job = await getJobStatus(jobId, signal);
        checkAbort(signal);
        onUpdate(job);
        if (job.status === "succeeded" || job.status === "failed") return job;
        connectionLostAt = null;
      } catch (error) {
        if (
          signal.aborted || !(error instanceof Vision3DApiError) ||
          !(error.code === "NETWORK_ERROR" || error.code === "TIMEOUT" || error.status >= 500)
        ) throw error;
        connectionLostAt ??= Date.now();
        if (Date.now() - connectionLostAt >= 45000) {
          throw new Vision3DApiError(
            "TIMEOUT",
            "The server connection was interrupted. Check the same job again without re-uploading.",
          );
        }
      }
      await waitForPoll(delay, signal);
      delay = Math.min(Math.round(delay * 1.4), 6000);
    }
  } catch (error) {
    checkAbort(caller);
    if (signal.aborted) {
      throw new Vision3DApiError("TIMEOUT", "Job status could not be confirmed. Check it again without re-uploading.");
    }
    throw error;
  } finally {
    dispose();
  }
}

export function formatUserError(err: unknown): ApiErrorPayload {
  if (err instanceof Vision3DApiError) {
    return { code: err.code, message: err.message };
  }
  if (err instanceof Error) {
    return { code: "UNKNOWN_ERROR", message: err.message };
  }
  return { code: "UNKNOWN_ERROR", message: "An unexpected error occurred." };
}
