from typing import Literal

from pydantic import BaseModel

from .fidelity import Fidelity, PhotoCamera
from .placement import Placement

Status = Literal["queued", "processing", "succeeded", "failed"]
Appearance = Literal["baked_texture", "native_texture", "native_material", "shape_only"]


class Error(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: Error


class Failure(Exception):
    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.error = Error(code=code, message=message)
        self.status = status


class JobCreated(BaseModel):
    job_id: str
    status: Status


class Job(JobCreated):
    stage: str
    progress: None = None
    error: Error | None = None
    model_id: str | None = None
    provider: str | None = None
    created_at: str
    updated_at: str


class History(BaseModel):
    jobs: list[Job]


class MeshInfo(BaseModel):
    vertices: int
    triangles: int
    bounds_extent: tuple[float, float, float]
    appearance: Appearance
    byte_size: int
    # Known only for models made from one photo by a model with a fixed input camera (SF3D).
    photo_camera: PhotoCamera | None = None
    fidelity: Fidelity | None = None


class Model(MeshInfo):
    id: str
    name: str
    provider: str
    glb_url: str
    usdz_url: None = None
    created_at: str
    is_sample: Literal[False] = False
    placement: Placement = Placement()
    # Only set once the owner enters a real measurement; otherwise sizes are model units, not metres.
    measured_dimensions_m: tuple[float, float, float] | None = None
    photo_url: str | None = None


class ModelList(BaseModel):
    models: list[Model]


class Share(BaseModel):
    token: str
    mobile_url: str
    expires_at: str


class SharedAsset(BaseModel):
    model_id: str
    name: str
    glb_url: str
    expires_at: str
    appearance: Appearance
    usdz_url: None = None
    is_sample: Literal[False] = False


class Capability(BaseModel):
    id: str
    label: str
    verified: bool
    operator_configured: bool = False
    supports_background_removal: bool = True


class InferenceHealth(BaseModel):
    state: Literal["unconfigured", "unverified", "busy", "ready", "degraded"]
    active_jobs: int
    last_successful_provider: str | None = None


class Health(BaseModel):
    status: str
    providers: list[Capability]
    fallback_provider: Capability | None = None
    max_upload_bytes: int
    retention_days: int
    share_ttl_seconds: int
    poll_timeout_seconds: int
    # True when a hosted provider is configured, so photos may leave this machine.
    external_processing: bool = True
    # Round-object mode (bottles, cans, jars): needs the local background-removal model.
    round_mode: bool = False
    box_mode: bool = False
    foreground_preview: bool = False
    scan_mode: bool = False
    scan_photo_range: tuple[int, int] = (20, 120)
    provider_chain: list[Capability]
    inference: InferenceHealth


class ForegroundPreview(BaseModel):
    width: int
    height: int
    crop: tuple[int, int, int, int]
    mask_png: str
    cutout_png: str


class CaptureSession(BaseModel):
    token: str
    capture_url: str
    expires_at: str


class CaptureInfo(BaseModel):
    expires_at: str
    received: bool


class CaptureJob(BaseModel):
    job_id: str | None = None
