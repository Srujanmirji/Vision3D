import math
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .fidelity import Fidelity, PhotoCamera
from .hybrid import HybridReport
from .multiview import MultiviewReport
from .placement import Axis, Placement, Unit
from .texture import TextureReport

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
    # Set when the photo's own pixels were projected onto the texture; hidden sides remain generated.
    texture_match: TextureReport | None = None
    # Set when the optional hybrid step replaced SF3D's shape with Hunyuan3D-2mini's.
    hybrid: HybridReport | None = None
    # Set for four-photo models: how much of the surface the photos saw and each photo's outline match.
    multiview: MultiviewReport | None = None


class Annotation(BaseModel):
    id: str = Field(min_length=1, max_length=32)
    position: tuple[float, float, float]
    normal: tuple[float, float, float] = (0.0, 1.0, 0.0)
    label: str = Field(min_length=1, max_length=120)

    @field_validator("position", "normal")
    @classmethod
    def finite_vector(cls, value: tuple[float, float, float]) -> tuple[float, float, float]:
        if not all(math.isfinite(part) and abs(part) <= 10_000 for part in value):
            raise ValueError("coordinates must be finite numbers")
        return (float(value[0]), float(value[1]), float(value[2]))

    @field_validator("label")
    @classmethod
    def clean_label(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("label cannot be empty")
        return cleaned


class AnnotationsUpdate(BaseModel):
    annotations: list[Annotation] = Field(default_factory=list, max_length=24)


class ModelUpdate(BaseModel):
    name: str | None = None
    tags: list[str] | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if not 1 <= len(cleaned) <= 80:
            raise ValueError("name must be between 1 and 80 characters")
        return cleaned

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        unique: list[str] = []
        seen: set[str] = set()
        for raw in value:
            tag = " ".join(raw.split()).strip().lower()
            if not tag:
                continue
            if len(tag) > 24:
                raise ValueError("each tag must be at most 24 characters")
            if tag not in seen:
                seen.add(tag)
                unique.append(tag)
        if len(unique) > 8:
            raise ValueError("at most 8 tags are allowed per model")
        return unique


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
    # Which of width, height, depth the owner measured; the others are proportional estimates.
    measured_axes: list[Axis] = []
    photo_url: str | None = None
    tags: list[str] = []
    annotations: list[Annotation] = []


class ModelList(BaseModel):
    models: list[Model]


class Share(BaseModel):
    token: str
    share_id: str
    mobile_url: str
    expires_at: str


class ShareLink(BaseModel):
    """A live link as the owner sees it later: never the token, only an id to revoke it by."""

    share_id: str
    expires_at: str


class SharedAsset(BaseModel):
    model_id: str
    name: str
    glb_url: str
    expires_at: str
    appearance: Appearance
    usdz_url: None = None
    is_sample: Literal[False] = False
    # The owner's saved size, if measured; otherwise sizes are not known and must not be shown as real.
    measured_dimensions_m: tuple[float, float, float] | None = None
    measured_axes: list[Axis] = []
    unit: Unit = "cm"
    annotations: list[Annotation] = []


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
    # Four-photo mode (front, left, back, right): needs the optional Hunyuan3D-2mv install.
    four_view_mode: bool = False
    surface_detail_views: bool = False
    # The optional slower hybrid shape step can be requested per photo job.
    better_shape: bool = False
    rebuild_texture: bool = False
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
