import asyncio
import ipaddress
import logging
import math
import secrets
import shutil
import sqlite3
import tempfile
import time
from collections import OrderedDict, deque
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Cookie, Depends, FastAPI, File, Form, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from .config import Settings, provider_python
from .export import ExportFormat, export_glb, export_obj_zip, export_stl
from .fidelity import PhotoCamera
from .images import (
    MAX_MASK_BYTES,
    SOURCE_EDGE,
    SOURCE_NAME,
    apply_reviewed_mask,
    clear_enclosed_holes,
    foreground_preview,
    prepare_image,
)
from .jobs import BETTER_SHAPE_MARKER, Jobs, Runner, event, run_step, subprocess_runner
from .mesh import document, load_mesh
from .middleware import UploadBodyLimit
from .multiview import DETAIL_VIEWS, VIEWS
from .placement import Placement, dimensions, matrix, move_camera, write_placed
from .providers import (
    BACK_IMAGE_NAME,
    COMMUNITY,
    DELIGHT_MARKER,
    DEPTH_RATIO_FILE,
    HUNYUAN,
    SF3D_SCRIPT,
    Provider,
    sf3d_env,
)
from .scan import MAX_PHOTOS, MIN_PHOTOS, SCAN_EDGE
from .schemas import (
    AnnotationsUpdate,
    Capability,
    CaptureInfo,
    CaptureJob,
    CaptureSession,
    Error,
    ErrorResponse,
    Failure,
    ForegroundPreview,
    Health,
    History,
    InferenceHealth,
    Job,
    JobCreated,
    Model,
    ModelList,
    ModelUpdate,
    Share,
    SharedAsset,
    ShareLink,
)
from .storage import Storage, share_id, utc

COOKIE = "vision3d_session"
Mode = Literal["auto", "round", "box"]
LOCAL_KINDS = ("sf3d", "local", "round", "box", "scan", "import", "views", "improve")  # providers that keep photos on this machine
GLB = "model/gltf-binary"
SCAN_BODY_LIMIT = 200_000_000  # a full photo set; the browser shrinks each photo before upload
VIEWS_PHOTOS = len(VIEWS) + len(DETAIL_VIEWS)
DOWNLOAD: dict[int | str, dict[str, Any]] = {
    200: {"content": {GLB: {"schema": {"type": "string", "format": "binary"}}}},
    206: {
        "description": "Byte range of the GLB",
        "content": {GLB: {"schema": {"type": "string", "format": "binary"}}},
    },
}


def api_errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": ErrorResponse} for code in codes}


Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


def configured_providers(settings: Settings) -> tuple[Provider, ...]:
    """Providers in the order a job tries them: local SF3D, local TripoSR, then hosted Spaces as fallbacks."""
    chain: list[Provider] = []
    if settings.sf3d_home:
        chain.append(Provider("sf3d-local", "Stable Fast 3D on this computer", str(settings.sf3d_home), "sf3d", True))
    if settings.local_home:
        chain.append(Provider("triposr-local", "TripoSR on this computer", str(settings.local_home), "local", True))
    if settings.primary_space:
        chain.append(Provider("triposr", "TripoSR", settings.primary_space, "triposr", False, True))
    elif settings.community_demo:
        chain.append(Provider("triposr", "TripoSR community demo", COMMUNITY, "triposr", True))
    if chain and settings.shape_fallback:
        chain.append(Provider("hunyuan-shape", "Hunyuan3D-2 shape only", HUNYUAN, "hunyuan", True))
    return tuple(chain)


def upload_peer(request: Request, trusted: tuple[str, ...]) -> str:
    peer = request.client.host if request.client else "local"
    if peer in trusted:
        forwarded = request.headers.getlist("x-vision3d-client-ip")
        if len(forwarded) == 1 and "%" not in forwarded[0]:
            try:
                return str(ipaddress.ip_address(forwarded[0]))
            except ValueError:
                pass
    return peer


class UploadRate:
    def __init__(self, cap: int) -> None:
        self.cap = cap
        self.clients: OrderedDict[str, deque[float]] = OrderedDict()

    def check(self, key: str) -> None:
        now = time.monotonic()
        while self.clients and next(iter(self.clients.values()))[-1] <= now - 60:
            self.clients.popitem(last=False)
        if key not in self.clients and len(self.clients) >= 4096:
            raise Failure("RATE_LIMITED", "The upload service is busy.", 429)
        times = self.clients.setdefault(key, deque())
        while times and times[0] <= now - 60:
            times.popleft()
        if len(times) >= self.cap:
            raise Failure("RATE_LIMITED", "Too many uploads. Try again shortly.", 429)
        times.append(now)
        self.clients.move_to_end(key)


def create_app(
    config: Settings | None = None,
    runner: Runner = subprocess_runner,
) -> FastAPI:
    settings = config or Settings.from_env()
    providers = configured_providers(settings)
    sends_photo_externally = any(p.kind not in LOCAL_KINDS for p in providers)
    # Shape modes need the local background-removal model; photos never leave the machine.
    shape_providers: dict[str, Provider] = (
        {
            "round": Provider("round", "Round object (photo wrap)", str(settings.local_home), "round", True),
            "box": Provider("box", "Box (photo wrap)", str(settings.local_home), "box", True),
        }
        if settings.local_home
        else {}
    )
    rate = UploadRate(settings.uploads_per_minute)
    preview_gate = asyncio.Lock()
    foreground_supported = bool(providers and providers[0].kind == "sf3d")
    scanner = (
        Provider("scan-local", "Object Capture scan on this Mac", str(settings.scan_binary), "scan", True)
        if settings.scan_binary
        else None
    )

    viewer = (
        Provider("views-local", "Hunyuan3D-2mv from four photos on this Mac", str(settings.hunyuan_home), "views", True)
        if settings.hunyuan_home
        else None
    )

    improver = (
        Provider("improve-local", "Better shape for an existing model", str(settings.hunyuan_home), "improve", True)
        if settings.hunyuan_home
        else None
    )
    texture_builder = (
        Provider("retexture-local", "Rebuild texture on this Mac", str(settings.hunyuan_home), "retexture", True)
        if settings.hunyuan_home
        else None
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        storage = Storage(settings)
        jobs = Jobs(storage, settings, runner)
        application.state.storage = storage
        application.state.jobs = jobs

        async def prune_periodically() -> None:
            while True:
                await asyncio.sleep(settings.prune_interval)
                try:
                    storage.prune()
                except (OSError, sqlite3.Error) as exc:
                    event("retention_prune_failed", exception=type(exc).__name__)

        maintenance = asyncio.create_task(prune_periodically())
        event("backend_started", providers=",".join(p.id for p in providers))
        try:
            yield
        finally:
            maintenance.cancel()
            await asyncio.gather(maintenance, return_exceptions=True)
            await jobs.close()
            storage.close()

    api = FastAPI(
        title="Vision3D API",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None if settings.public_app else "/docs",
        redoc_url=None if settings.public_app else "/redoc",
        openapi_url=None if settings.public_app else "/openapi.json",
        responses=api_errors(500),
        description="Session-scoped photo reconstruction jobs, model storage and expiring read-only shares.",
    )
    allowed_origin = settings.public_app.rstrip("/") if settings.public_app else settings.local_origin
    api.add_middleware(
        UploadBodyLimit, limit=settings.max_upload + 64 * 1024, path_limits={"/v1/scans": SCAN_BODY_LIMIT, "*/views": VIEWS_PHOTOS * settings.max_upload + 64 * 1024}
    )
    api.add_middleware(
        CORSMiddleware,
        allow_origins=[allowed_origin],
        allow_credentials=True,
        allow_methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Range"],
        expose_headers=[
            "Content-Disposition",
            "Content-Range",
            "X-Vision3D-Watertight",
            "X-Vision3D-Triangles",
        ],
    )

    def error_response(status: int, code: str, message: str) -> JSONResponse:
        return JSONResponse(
            status_code=status,
            content=ErrorResponse(error=Error(code=code, message=message)).model_dump(),
            headers={"Cache-Control": "no-store"},
        )

    @api.exception_handler(Failure)
    async def failure_handler(_: Request, exc: Failure) -> JSONResponse:
        return error_response(exc.status, exc.error.code, exc.error.message)

    @api.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, _: RequestValidationError) -> JSONResponse:
        upload = request.method == "POST" and (
            request.url.path in ("/v1/jobs", "/v1/preprocessing/foreground")
            or request.url.path.startswith("/v1/captures/")
        )
        code = "INVALID_IMAGE" if upload else "INVALID_REQUEST"
        return error_response(422, code, "The request fields are missing or invalid.")

    @api.exception_handler(HTTPException)
    async def http_handler(_: Request, exc: HTTPException) -> JSONResponse:
        code, message = {
            400: ("INVALID_REQUEST", "The request could not be parsed."),
            404: ("NOT_FOUND", "The resource was not found."),
            405: ("INVALID_REQUEST", "This method is not available."),
            413: ("INVALID_IMAGE", "The upload exceeds the size limit."),
        }.get(exc.status_code, ("INVALID_REQUEST", "The request could not be completed."))
        return error_response(exc.status_code, code, message)

    @api.exception_handler(Exception)
    async def unknown_handler(_: Request, exc: Exception) -> JSONResponse:
        logging.getLogger("uvicorn.error").error(
            '{"event":"request_internal_error","exception":"%s"}', type(exc).__name__
        )
        return error_response(500, "UNKNOWN_ERROR", "The request could not be completed.")

    def storage(request: Request) -> Storage:
        result: Storage = request.app.state.storage
        return result

    def jobs(request: Request) -> Jobs:
        result: Jobs = request.app.state.jobs
        return result

    # Async dependency keeps SQLite operations on the single application thread.
    async def owner(
        request: Request,
        response: Response,
        session: Annotated[
            str | None, Cookie(alias=COOKIE, description="Anonymous session set by Vision3D.")
        ] = None,
    ) -> str:
        origin = request.headers.get("origin")
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and origin and origin != allowed_origin:
            raise Failure("ORIGIN_FORBIDDEN", "This origin cannot modify Vision3D data.", 403)
        key, cookie = storage(request).owner(session)
        if cookie:
            response.set_cookie(
                COOKIE,
                cookie,
                httponly=True,
                secure=bool(settings.public_app),
                samesite="lax",
                max_age=settings.retention_days * 86400,
            )
        response.headers["Cache-Control"] = "no-store"
        return key

    Owner = Annotated[str, Depends(owner)]

    def require_job(request: Request, job_id: str, key: str) -> Job:
        if result := storage(request).job(job_id, key):
            return result
        raise Failure("NOT_FOUND", "Generation job not found.", 404)

    def require_model(request: Request, model_id: str, key: str) -> Model:
        if result := storage(request).model(model_id, key):
            return result
        raise Failure("NOT_FOUND", "Model not found.", 404)

    @api.get("/health", tags=["Health"])
    async def health(request: Request, response: Response) -> Health:
        response.headers["Cache-Control"] = "no-store"
        capabilities = [
            Capability(id=p.id, label=p.label, verified=p.verified, operator_configured=p.use_token)
            for p in providers
        ]
        return Health(
            status="ok" if providers else "degraded",
            providers=capabilities[:1],
            fallback_provider=capabilities[1] if len(capabilities) > 1 else None,
            max_upload_bytes=settings.max_upload,
            retention_days=settings.retention_days,
            share_ttl_seconds=settings.share_ttl,
            poll_timeout_seconds=math.ceil(settings.queue_timeout + settings.deadline + 30),
            external_processing=sends_photo_externally,
            round_mode="round" in shape_providers,
            box_mode="box" in shape_providers,
            foreground_preview=foreground_supported,
            scan_mode=scanner is not None,
            scan_photo_range=(MIN_PHOTOS, MAX_PHOTOS),
            four_view_mode=viewer is not None,
            surface_detail_views=viewer is not None,
            better_shape=settings.hunyuan_home is not None,
            rebuild_texture=texture_builder is not None,
            provider_chain=capabilities,
            inference=jobs(request).inference_health(bool(providers)),
        )

    @api.get("/health/inference", tags=["Health"])
    async def inference_health(request: Request, response: Response) -> InferenceHealth:
        response.headers["Cache-Control"] = "no-store"
        return jobs(request).inference_health(bool(providers))

    @api.get("/health/live", tags=["Health"])
    async def liveness() -> dict[str, str]:
        return {"status": "ok"}

    @api.get("/health/ready", tags=["Health"], responses=api_errors(503))
    async def readiness(request: Request) -> dict[str, str]:
        storage(request).db.execute("SELECT 1")
        if not providers or not storage(request).work.is_dir():
            raise Failure(
                "PROVIDER_UNAVAILABLE", "No generation provider is configured or storage is unavailable.", 503
            )
        return {"status": "ok"}

    def check_origin(request: Request) -> None:
        origin = request.headers.get("origin")
        if origin and origin != allowed_origin:
            raise Failure("ORIGIN_FORBIDDEN", "This origin cannot modify Vision3D data.", 403)

    async def read_photo(image: UploadFile) -> bytes:
        if image.size is not None and image.size > settings.max_upload:
            raise Failure("INVALID_IMAGE", "The upload exceeds the size limit.", 413)
        raw = await image.read(settings.max_upload + 1)
        if len(raw) > settings.max_upload:
            raise Failure("INVALID_IMAGE", "The upload exceeds the size limit.", 413)
        return raw

    @api.post("/v1/preprocessing/foreground", tags=["Images"], responses=api_errors(403, 413, 422, 429, 503))
    async def preview_foreground(
        request: Request,
        key: Owner,
        image: Annotated[UploadFile, File(description="One JPEG, PNG or WebP image.")],
        clear_holes: Annotated[bool, Form(description="Clear enclosed interior background holes.")] = False,
    ) -> ForegroundPreview:
        """Return the full-frame transparent cutout, grayscale mask and exclusive crop bounds."""
        rate.check(upload_peer(request, settings.trusted_proxy_ips))
        if not foreground_supported:
            raise Failure("PROVIDER_UNAVAILABLE", "Foreground preview needs local Stable Fast 3D.", 503)
        raw = await read_photo(image)
        if preview_gate.locked():
            raise Failure("RATE_LIMITED", "Another foreground preview is running. Try again shortly.", 429)
        async with preview_gate:
            with tempfile.TemporaryDirectory(prefix="preview-", dir=storage(request).work) as temporary:
                source = Path(temporary) / "source.png"
                mask = Path(temporary) / "mask.png"
                await run_in_threadpool(prepare_image, raw, source)
                home = Path(providers[0].space)
                try:
                    async with asyncio.timeout(20):
                        await run_step([
                            str(provider_python(home)), str(SF3D_SCRIPT.with_name("segment.py")),
                            str(source), str(mask),
                        ], sf3d_env(home))
                except TimeoutError as exc:
                    raise Failure("PROVIDER_UNAVAILABLE", "Foreground preview timed out.", 503) from exc
                if clear_holes:
                    await run_in_threadpool(clear_enclosed_holes, source, mask)
                return await run_in_threadpool(foreground_preview, source, mask)

    async def start_job(
        request: Request,
        key: str,
        image: UploadFile,
        allow_external_processing: bool,
        remove_background: bool,
        provider: str | None = None,
        claim: Callable[[str], None] | None = None,
        mode: Mode = "auto",
        foreground_mask: UploadFile | None = None,
        better_shape: bool = False,
        back_image: UploadFile | None = None,
        depth_ratio: float | None = None,
        delight: bool = False,
    ) -> str:
        """Validate, strip and queue one upload. Shared by desktop uploads and phone captures."""
        if better_shape and not settings.hunyuan_home:
            raise Failure("BETTER_SHAPE_UNAVAILABLE", "Better shape needs Hunyuan3D-2mini on the server's Mac.", 422)
        rate.check(upload_peer(request, settings.trusted_proxy_ips))
        if mode != "auto":
            if mode not in shape_providers:
                raise Failure(
                    f"{mode.upper()}_MODE_UNAVAILABLE",
                    f"{mode.capitalize()} mode needs local processing on the server.",
                    422,
                )
            chain: tuple[Provider, ...] = (shape_providers[mode],)
        else:
            chain = providers
        if foreground_mask is not None:
            if not foreground_supported or mode != "auto" or not remove_background:
                raise Failure("INVALID_MASK", "A reviewed mask requires local AI with background removal on.", 422)
            chain = providers[:1]
        if not chain:
            raise Failure("PROVIDER_UNAVAILABLE", "No generation provider is configured.", 503)
        # Consent is needed whenever a provider this job may use is hosted (a fallback counts).
        if any(p.kind not in LOCAL_KINDS for p in chain) and not allow_external_processing:
            raise Failure(
                "CONSENT_REQUIRED",
                "This provider requires permission to send your photo to Hugging Face.",
                403,
            )
        if provider is not None and mode == "auto" and provider != providers[0].id:
            raise Failure("INVALID_REQUEST", "The requested primary provider is unavailable.", 422)
        if depth_ratio is not None:
            if mode != "box":
                raise Failure("INVALID_REQUEST", "Custom depth ratio applies to Box mode only.", 422)
            if not math.isfinite(depth_ratio) or not 0.05 <= depth_ratio <= 2.0:
                raise Failure("INVALID_REQUEST", "Box depth ratio must be between 0.05 and 2.0.", 422)
        if back_image is not None and mode not in ("round", "box"):
            raise Failure("INVALID_REQUEST", "A back label photo applies to Round or Box mode.", 422)
        queue = jobs(request)
        if len(queue.active) >= settings.queue_limit:
            raise Failure("QUEUE_FULL", "The generation queue is full.", 429)
        raw = await read_photo(image)
        back_raw = await read_photo(back_image) if back_image is not None else None
        job_id = secrets.token_hex(16)
        store = storage(request)
        folder = store.work / job_id
        folder.mkdir(mode=0o700)
        try:
            await run_in_threadpool(prepare_image, raw, folder / "input.png")
            await run_in_threadpool(prepare_image, raw, folder / SOURCE_NAME, SOURCE_EDGE)
            if back_raw is not None:
                await run_in_threadpool(prepare_image, back_raw, folder / BACK_IMAGE_NAME)
            if depth_ratio is not None:
                (folder / DEPTH_RATIO_FILE).write_text(f"{depth_ratio:.4f}")
            if delight:
                (folder / DELIGHT_MARKER).touch()
            if foreground_mask is not None:
                mask_bytes = await foreground_mask.read(MAX_MASK_BYTES + 1)
                if len(mask_bytes) > MAX_MASK_BYTES:
                    raise Failure("INVALID_MASK", "The mask exceeds the size limit.", 413)
                await run_in_threadpool(apply_reviewed_mask, folder / "input.png", mask_bytes)
            if better_shape:
                (folder / BETTER_SHAPE_MARKER).touch()
            if len(queue.active) >= settings.queue_limit:
                raise Failure("QUEUE_FULL", "The generation queue is full.", 429)
            if claim:
                claim(job_id)
            store.new_job(job_id, key)
            queue.enqueue(job_id, key, chain, remove_background and foreground_mask is None)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        event("job_queued", job_id=job_id)
        return job_id

    @api.post("/v1/jobs", status_code=202, tags=["Jobs"], responses=api_errors(400, 403, 413, 422, 429, 503))
    async def submit(
        request: Request,
        key: Owner,
        image: Annotated[UploadFile, File(description="One JPEG, PNG or WebP image.")],
        allow_external_processing: Annotated[
            bool, Form(description="Consent to send the stripped photo to Hugging Face.")
        ] = False,
        remove_background: Annotated[bool, Form(description="Run provider background removal.")] = True,
        provider: Annotated[
            str | None, Form(description="Configured primary provider ID; fallback is automatic if enabled.")
        ] = None,
        mode: Annotated[Mode, Form(description="auto: AI; round: bottle/can/jar; box: packaging/book (photo wrap).")] = "auto",
        foreground_mask: Annotated[
            UploadFile | None, File(description="Optional reviewed PNG mask for local SF3D only.")
        ] = None,
        better_shape: Annotated[
            bool, Form(description="Add the slower Hunyuan3D-2mini hybrid shape step (about 2-3 min).")
        ] = False,
        back_image: Annotated[
            UploadFile | None, File(description="Optional back label photo for Round or Box mode.")
        ] = None,
        depth_ratio: Annotated[
            float | None, Form(description="Optional depth-to-width ratio (0.05-2.0) for Box mode.")
        ] = None,
        delight: Annotated[
            bool, Form(description="Suppress localized specular glare on the projected texture.")
        ] = False,
    ) -> JobCreated:
        job_id = await start_job(
            request, key, image, allow_external_processing, remove_background, provider,
            mode=mode, foreground_mask=foreground_mask, better_shape=better_shape,
            back_image=back_image, depth_ratio=depth_ratio, delight=delight,
        )
        return JobCreated(job_id=job_id, status="queued")

    @api.post("/v1/scans", status_code=202, tags=["Jobs"], responses=api_errors(403, 413, 422, 429, 503))
    async def submit_scan(
        request: Request,
        key: Owner,
        images: Annotated[
            list[UploadFile],
            File(description=f"{MIN_PHOTOS}-{MAX_PHOTOS} overlapping photos of one object from all around."),
        ],
    ) -> JobCreated:
        """Scan mode: reconstruct one object from many photos on this Mac. Photos never leave it."""
        if scanner is None:
            raise Failure("SCAN_MODE_UNAVAILABLE", "Scan mode needs Object Capture on the server's Mac.", 422)
        if not MIN_PHOTOS <= len(images) <= MAX_PHOTOS:
            raise Failure(
                "INVALID_IMAGE",
                f"Upload between {MIN_PHOTOS} and {MAX_PHOTOS} photos of the same object.",
                422,
            )
        rate.check(upload_peer(request, settings.trusted_proxy_ips))
        queue = jobs(request)
        if len(queue.active) >= settings.queue_limit:
            raise Failure("QUEUE_FULL", "The generation queue is full.", 429)
        job_id = secrets.token_hex(16)
        store = storage(request)
        photos = store.work / job_id / "photos"
        photos.mkdir(parents=True, mode=0o700)
        try:
            for index, image in enumerate(images):
                raw = await read_photo(image)
                await run_in_threadpool(prepare_image, raw, photos / f"{index:03d}.png", SCAN_EDGE)
            if len(queue.active) >= settings.queue_limit:
                raise Failure("QUEUE_FULL", "The generation queue is full.", 429)
            store.new_job(job_id, key)
            queue.enqueue(job_id, key, (scanner,), False)
        except BaseException:
            shutil.rmtree(photos.parent, ignore_errors=True)
            raise
        event("scan_queued", job_id=job_id, photos=str(len(images)))
        return JobCreated(job_id=job_id, status="queued")

    async def queue_views(
        request: Request,
        owner: str,
        views: dict[str, UploadFile | None],
        claim: Callable[[str], None] | None = None,
        original: Model | None = None,
        delight: bool = False,
    ) -> str:
        """Validate, strip and queue a four-photo job. Shared by the desktop upload and the phone capture."""
        provider = texture_builder if original else viewer
        if provider is None:
            if original:
                raise Failure("REBUILD_TEXTURE_UNAVAILABLE", "Texture rebuilding needs local cut-out support.", 422)
            raise Failure("FOUR_VIEW_UNAVAILABLE", "Four-photo mode needs Hunyuan3D-2mv on the server's Mac.", 422)
        given = {name: upload for name, upload in views.items() if upload is not None}
        if "front" not in given or not any(name != "front" and name in given for name in VIEWS):
            raise Failure("INVALID_IMAGE", "Add the front photo and at least one more side.", 422)
        rate.check(upload_peer(request, settings.trusted_proxy_ips))
        queue = jobs(request)
        if len(queue.active) >= settings.queue_limit:
            raise Failure("QUEUE_FULL", "The generation queue is full.", 429)
        job_id = secrets.token_hex(16)
        store = storage(request)
        folder = store.work / job_id / "views"
        folder.mkdir(parents=True, mode=0o700)
        try:
            if original:
                shutil.copyfile(store.path(original.id), folder.parent / "base.glb")
                (folder.parent / "name.txt").write_text(f"{original.name} · New texture")
                if placement := store.placement_snapshot(original.id):
                    (folder.parent / "placement.json").write_text(placement)
            for name, upload in given.items():
                raw = await read_photo(upload)
                await run_in_threadpool(prepare_image, raw, folder / f"{name}.png")
            if delight:
                (folder.parent / DELIGHT_MARKER).touch()
            if len(queue.active) >= settings.queue_limit:
                raise Failure("QUEUE_FULL", "The generation queue is full.", 429)
            if claim:
                claim(job_id)
            store.new_job(job_id, owner)
            queue.enqueue(job_id, owner, (provider,), False)
        except BaseException:
            shutil.rmtree(folder.parent, ignore_errors=True)
            raise
        event("retexture_queued" if original else "views_queued", job_id=job_id, views=",".join(given))
        return job_id

    @api.post("/v1/views", status_code=202, tags=["Jobs"], responses=api_errors(403, 413, 422, 429, 503))
    async def submit_views(
        request: Request,
        key: Owner,
        front: Annotated[UploadFile, File(description="The object from the front.")],
        left: Annotated[UploadFile | None, File(description="A quarter turn to your left.")] = None,
        back: Annotated[UploadFile | None, File(description="From behind.")] = None,
        right: Annotated[UploadFile | None, File(description="A quarter turn to your right.")] = None,
        top: Annotated[UploadFile | None, File(description="Optional view from above, for surface colour.")] = None,
        bottom: Annotated[UploadFile | None, File(description="Optional view from below, for surface colour.")] = None,
        delight: Annotated[bool, Form(description="Suppress specular glare across views.")] = False,
    ) -> JobCreated:
        """Shape from front plus another side. Optional top and bottom photos add surface colour."""
        views = {"front": front, "left": left, "back": back, "right": right, "top": top, "bottom": bottom}
        return JobCreated(job_id=await queue_views(request, key, views, delight=delight), status="queued")

    @api.post(
        "/v1/models/{model_id}/texture/views", status_code=202, tags=["Jobs"],
        responses=api_errors(403, 404, 413, 422, 429),
    )
    async def rebuild_texture(
        request: Request,
        model_id: str,
        key: Owner,
        front: Annotated[UploadFile, File(description="The object from the original front.")],
        left: Annotated[UploadFile | None, File(description="A quarter turn to your left.")] = None,
        back: Annotated[UploadFile | None, File(description="From behind.")] = None,
        right: Annotated[UploadFile | None, File(description="A quarter turn to your right.")] = None,
        top: Annotated[UploadFile | None, File(description="Optional photo from above.")] = None,
        bottom: Annotated[UploadFile | None, File(description="Optional photo from below.")] = None,
        delight: Annotated[bool, Form(description="Suppress specular glare across views.")] = False,
    ) -> JobCreated:
        """Bake replacement photos onto a saved multiview mesh and create a private comparison draft."""
        original = require_model(request, model_id, key)
        if original.multiview is None:
            raise Failure("INVALID_REQUEST", "Texture rebuilding needs a model made from multiple side photos.", 422)
        views = {"front": front, "left": left, "back": back, "right": right, "top": top, "bottom": bottom}
        return JobCreated(
            job_id=await queue_views(request, key, views, original=original, delight=delight), status="queued"
        )

    @api.post(
        "/v1/models/{model_id}/better-shape",
        status_code=202,
        tags=["Jobs"],
        responses=api_errors(403, 404, 422, 429),
    )
    async def improve_model(request: Request, model_id: str, key: Owner) -> JobCreated:
        """Re-run an existing one-photo model with the slower hybrid shape step. The result is a new model;
        the original is unchanged."""
        require_model(request, model_id, key)
        if improver is None:
            raise Failure("BETTER_SHAPE_UNAVAILABLE", "Better shape needs Hunyuan3D-2mini on the server's Mac.", 422)
        store = storage(request)
        info = store.original_info(model_id)
        photo = store.photo_path(model_id)
        if info.photo_camera is None or info.hybrid or info.multiview or not photo.is_file():
            raise Failure("INVALID_REQUEST", "Only quick one-photo models made from a photo can be improved.", 422)
        queue = jobs(request)
        if len(queue.active) >= settings.queue_limit:
            raise Failure("QUEUE_FULL", "The generation queue is full.", 429)
        job_id = secrets.token_hex(16)
        folder = store.work / job_id
        folder.mkdir(mode=0o700)
        try:
            shutil.copy(store.path(model_id), folder / "base.glb")
            shutil.copy(photo, folder / "photo.png")
            (folder / "info.json").write_text(info.model_dump_json())
            store.new_job(job_id, key)
            queue.enqueue(job_id, key, (improver,), False)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        event("improve_queued", job_id=job_id)
        return JobCreated(job_id=job_id, status="queued")

    importer = Provider("import", "Imported 3D file", "", "import", True)

    @api.post("/v1/models/import", status_code=202, tags=["Jobs"], responses=api_errors(403, 413, 422, 429))
    async def submit_import(
        request: Request,
        key: Owner,
        model: Annotated[UploadFile, File(description="An exact existing model as one binary glTF (.glb) file.")],
    ) -> JobCreated:
        """Use an existing exact model instead of reconstructing one. It is validated like generated output."""
        rate.check(upload_peer(request, settings.trusted_proxy_ips))
        queue = jobs(request)
        if len(queue.active) >= settings.queue_limit:
            raise Failure("QUEUE_FULL", "The generation queue is full.", 429)
        raw = await model.read(settings.max_model + 1)
        if len(raw) > settings.max_model:
            raise Failure("INVALID_MODEL", "The model exceeds the size limit.", 413)
        if raw[:4] != b"glTF":
            raise Failure("INVALID_MODEL", "Import a binary glTF (.glb) file.", 422)
        job_id = secrets.token_hex(16)
        store = storage(request)
        folder = store.work / job_id
        folder.mkdir(mode=0o700)
        try:
            (folder / "upload.glb").write_bytes(raw)
            await run_in_threadpool(document, folder / "upload.glb", settings.max_model)
            store.new_job(job_id, key)
            queue.enqueue(job_id, key, (importer,), False)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        event("import_queued", job_id=job_id)
        return JobCreated(job_id=job_id, status="queued")

    @api.post("/v1/captures", tags=["Captures"], responses=api_errors(403, 503))
    async def create_capture(request: Request, key: Owner) -> CaptureSession:
        """Start a phone-capture link for this desktop session."""
        if not settings.public_app:
            raise Failure(
                "CAPTURE_UNAVAILABLE", "Phone capture requires a configured public HTTPS origin.", 503
            )
        token, expires = storage(request).new_capture(key)
        return CaptureSession(
            token=token,
            capture_url=f"{settings.public_app.rstrip('/')}/capture/{token}",
            expires_at=utc(expires),
        )

    def require_capture(request: Request, token: str) -> dict[str, Any]:
        if record := storage(request).capture(token):
            return record
        raise Failure("NOT_FOUND", "Capture link not found.", 404)

    @api.get("/v1/captures/{token}", tags=["Captures"], responses=api_errors(404, 410))
    async def capture_info(request: Request, token: str, response: Response) -> CaptureInfo:
        """Public: lets the phone check the link before taking a photo."""
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        record = require_capture(request, token)
        received = record["job_id"] is not None
        if not received and record["expires"] <= time.time():
            raise Failure("EXPIRED", "This capture link expired. Scan a new code on your computer.", 410)
        return CaptureInfo(expires_at=utc(record["expires"]), received=received)

    @api.post(
        "/v1/captures/{token}",
        status_code=202,
        tags=["Captures"],
        responses=api_errors(403, 404, 409, 410, 413, 422, 429, 503),
    )
    async def capture_upload(
        request: Request,
        token: str,
        response: Response,
        image: Annotated[UploadFile, File(description="One JPEG, PNG or WebP image.")],
        allow_external_processing: Annotated[
            bool, Form(description="Consent to send the stripped photo to Hugging Face.")
        ] = False,
        remove_background: Annotated[bool, Form(description="Run provider background removal.")] = True,
        mode: Annotated[Mode, Form(description="auto: AI; round: bottle/can/jar; box: packaging/book (photo wrap).")] = "auto",
        back_image: Annotated[
            UploadFile | None, File(description="Optional back label photo for Round or Box mode.")
        ] = None,
        depth_ratio: Annotated[
            float | None, Form(description="Optional depth-to-width ratio (0.05-2.0) for Box mode.")
        ] = None,
        delight: Annotated[bool, Form(description="Suppress specular glare.")] = False,
    ) -> CaptureInfo:
        """Public: the phone sends one photo; the job belongs to the desktop session that made the link."""
        response.headers["Cache-Control"] = "no-store"
        check_origin(request)
        record = require_capture(request, token)
        if record["job_id"] is not None:
            raise Failure("CAPTURE_USED", "A photo was already sent with this link.", 409)
        if record["expires"] <= time.time():
            raise Failure("EXPIRED", "This capture link expired. Scan a new code on your computer.", 410)

        def claim(job_id: str) -> None:
            if not storage(request).claim_capture(token, job_id):
                raise Failure("CAPTURE_USED", "This link was already used or has expired.", 409)

        await start_job(
            request,
            record["owner"],
            image,
            allow_external_processing,
            remove_background,
            claim=claim,
            mode=mode,
            back_image=back_image,
            depth_ratio=depth_ratio,
            delight=delight,
        )
        return CaptureInfo(expires_at=utc(record["expires"]), received=True)

    @api.post(
        "/v1/captures/{token}/views",
        status_code=202,
        tags=["Captures"],
        responses=api_errors(403, 404, 409, 410, 413, 422, 429, 503),
    )
    async def capture_views(
        request: Request,
        token: str,
        response: Response,
        front: Annotated[UploadFile, File(description="The object from the front.")],
        left: Annotated[UploadFile | None, File(description="A quarter turn to your left.")] = None,
        back: Annotated[UploadFile | None, File(description="From behind.")] = None,
        right: Annotated[UploadFile | None, File(description="A quarter turn to your right.")] = None,
        top: Annotated[UploadFile | None, File(description="Optional view from above, for surface colour.")] = None,
        bottom: Annotated[UploadFile | None, File(description="Optional view from below, for surface colour.")] = None,
    ) -> CaptureInfo:
        """Public: the phone sends side photos and optional top/bottom references to the desktop session."""
        response.headers["Cache-Control"] = "no-store"
        check_origin(request)
        record = require_capture(request, token)
        if record["job_id"] is not None:
            raise Failure("CAPTURE_USED", "Photos were already sent with this link.", 409)
        if record["expires"] <= time.time():
            raise Failure("EXPIRED", "This capture link expired. Scan a new code on your computer.", 410)

        def claim(job_id: str) -> None:
            if not storage(request).claim_capture(token, job_id):
                raise Failure("CAPTURE_USED", "This link was already used or has expired.", 409)

        views = {"front": front, "left": left, "back": back, "right": right, "top": top, "bottom": bottom}
        await queue_views(request, record["owner"], views, claim)
        return CaptureInfo(expires_at=utc(record["expires"]), received=True)

    @api.get("/v1/captures/{token}/job", tags=["Captures"], responses=api_errors(404))
    async def capture_job(request: Request, token: str, key: Owner) -> CaptureJob:
        """Desktop only: returns the job ID once the phone has sent its photo."""
        record = storage(request).capture(token)
        if not record or record["owner"] != key:
            raise Failure("NOT_FOUND", "Capture link not found.", 404)
        return CaptureJob(job_id=record["job_id"])

    @api.get("/v1/jobs", tags=["Jobs"], responses=api_errors(422))
    async def history(request: Request, key: Owner, limit: Limit = 50, offset: Offset = 0) -> History:
        return History(jobs=storage(request).jobs(key, limit, offset))

    @api.get("/v1/jobs/{job_id}", tags=["Jobs"], responses=api_errors(404))
    async def read_job(request: Request, job_id: str, key: Owner) -> Job:
        return require_job(request, job_id, key)

    @api.delete("/v1/jobs/{job_id}", tags=["Jobs"], responses=api_errors(403, 404, 409))
    async def cancel_job(request: Request, job_id: str, key: Owner) -> Job:
        current = require_job(request, job_id, key)
        if current.stage == "cancelled":
            return current
        if current.status not in ("queued", "processing"):
            raise Failure("JOB_FINISHED", "The job has already finished.", 409)
        jobs(request).cancel(job_id)
        return require_job(request, job_id, key)

    @api.get("/v1/models", tags=["Models"], responses=api_errors(422))
    async def list_models(request: Request, key: Owner, limit: Limit = 50, offset: Offset = 0) -> ModelList:
        return ModelList(models=storage(request).list_models(key, limit, offset))

    @api.get("/v1/models/{model_id}", tags=["Models"], responses=api_errors(404))
    async def model(request: Request, model_id: str, key: Owner) -> Model:
        return require_model(request, model_id, key)

    @api.patch("/v1/models/{model_id}", tags=["Models"], responses=api_errors(403, 404, 422))
    async def update_model(request: Request, model_id: str, body: ModelUpdate, key: Owner) -> Model:
        if body.name is None and body.tags is None:
            raise Failure("INVALID_REQUEST", "Provide a model name or tags to update.", 422)
        if updated := storage(request).update_model(model_id, key, name=body.name, tags=body.tags):
            return updated
        raise Failure("NOT_FOUND", "Model not found.", 404)

    @api.put("/v1/models/{model_id}/annotations", tags=["Models"], responses=api_errors(403, 404, 422))
    async def update_annotations(
        request: Request, model_id: str, body: AnnotationsUpdate, key: Owner
    ) -> Model:
        if updated := storage(request).save_annotations(model_id, key, body.annotations):
            return updated
        raise Failure("NOT_FOUND", "Model not found.", 404)

    @api.get("/v1/models/{model_id}/export", tags=["Models"], responses=api_errors(404, 422))
    async def export_model(
        request: Request,
        model_id: str,
        key: Owner,
        format: ExportFormat = "glb",
        triangles: Annotated[int | None, Query(ge=500, le=100_000)] = None,
    ) -> Response:
        owned = require_model(request, model_id, key)
        path = storage(request).served_path(model_id)
        if not path.is_file():
            raise Failure("NOT_FOUND", "Model asset not found.", 404)
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in owned.name.lower()).strip("-")
        stem = safe or f"vision3d-{model_id[:8]}"
        suffix = f"-{triangles // 1000}k" if triangles else ""
        headers = {"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"}
        if format == "stl":
            payload, watertight, tri_count = await run_in_threadpool(
                export_stl,
                path,
                measured=owned.measured_dimensions_m is not None,
                target_triangles=triangles,
            )
            return Response(
                content=payload,
                media_type="model/stl",
                headers={
                    **headers,
                    "Content-Disposition": f'attachment; filename="{stem}{suffix}.stl"',
                    "X-Vision3D-Watertight": "true" if watertight else "false",
                    "X-Vision3D-Triangles": str(tri_count),
                },
            )
        if format == "obj":
            payload, tri_count = await run_in_threadpool(export_obj_zip, path, f"{stem}{suffix}", triangles)
            return Response(
                content=payload,
                media_type="application/zip",
                headers={
                    **headers,
                    "Content-Disposition": f'attachment; filename="{stem}{suffix}-obj.zip"',
                    "X-Vision3D-Triangles": str(tri_count),
                },
            )
        payload, tri_count = await run_in_threadpool(export_glb, path, triangles)
        return Response(
            content=payload,
            media_type=GLB,
            headers={
                **headers,
                "Content-Disposition": f'attachment; filename="{stem}{suffix}.glb"',
                "X-Vision3D-Triangles": str(tri_count),
            },
        )

    def glb_response(request: Request, model_id: str, attachment: bool = False) -> FileResponse:
        path = storage(request).served_path(model_id)
        if not path.is_file():
            raise Failure("NOT_FOUND", "Model asset not found.", 404)
        return FileResponse(
            path,
            media_type=GLB,
            filename=f"vision3d-{model_id}.glb",
            content_disposition_type="attachment" if attachment else "inline",
            headers={"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"},
        )

    @api.get(
        "/v1/jobs/{job_id}/texture/glb", response_class=FileResponse,
        tags=["Models"], responses={**DOWNLOAD, **api_errors(404)},
    )
    async def texture_draft_glb(request: Request, job_id: str, key: Owner) -> FileResponse:
        """Preview an unsaved texture draft with the requesting session's cookie."""
        if not storage(request).has_texture_draft(job_id, key):
            raise Failure("NOT_FOUND", "Texture preview not found.", 404)
        return glb_response(request, job_id)

    @api.post("/v1/jobs/{job_id}/texture/save", tags=["Models"], responses=api_errors(403, 404))
    async def save_texture(request: Request, job_id: str, key: Owner) -> Model:
        """Keep a texture draft as a separate model. Repeating the save returns that same model."""
        job = require_job(request, job_id, key)
        if job.provider == "retexture-local" and (saved := storage(request).save_texture_draft(job_id, key)):
            return saved
        raise Failure("NOT_FOUND", "Texture preview not found.", 404)

    @api.delete("/v1/jobs/{job_id}/texture", status_code=204, tags=["Models"], responses=api_errors(403, 404))
    async def discard_texture(request: Request, job_id: str, key: Owner) -> None:
        """Discard an unsaved texture draft."""
        require_job(request, job_id, key)
        storage(request).discard_texture_draft(job_id, key)

    @api.head(
        "/v1/models/{model_id}/glb", response_class=FileResponse, tags=["Models"], responses=api_errors(404)
    )
    @api.get(
        "/v1/models/{model_id}/glb",
        response_class=FileResponse,
        responses={**DOWNLOAD, **api_errors(404, 422)},
        tags=["Models"],
    )
    async def model_glb(request: Request, model_id: str, key: Owner, download: bool = False) -> FileResponse:
        require_model(request, model_id, key)
        return glb_response(request, model_id, download)

    @api.get("/v1/models/{model_id}/photo", response_class=FileResponse, tags=["Models"], responses=api_errors(404))
    async def model_photo(request: Request, model_id: str, key: Owner) -> FileResponse:
        """The framed cutout the model was generated from, for side-by-side and Match Photo View."""
        require_model(request, model_id, key)
        path = storage(request).photo_path(model_id)
        if not path.is_file():
            raise Failure("NOT_FOUND", "This model has no source photo.", 404)
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, no-store"})

    # ponytail: one lock for all placement saves; per-model locks if many owners edit at once.
    placement_lock = asyncio.Lock()

    def place(store: Storage, model_id: str, placement: Placement, camera: PhotoCamera | None) -> dict[str, Any]:
        """File work only: SQLite stays on the event loop's thread."""
        if placement.is_identity:
            store.placed_path(model_id).unlink(missing_ok=True)
            return {"placement": None}
        source = store.path(model_id)
        vertices = load_mesh(source).vertices
        transform = matrix(placement, vertices)
        write_placed(source, store.placed_path(model_id), transform, placement.material)
        return {
            "placement": placement.model_dump(),
            "measured_dimensions_m": dimensions(placement, vertices) if placement.measurements else None,
            "measured_axes": placement.measured_axes,
            "photo_camera": move_camera(camera, transform).model_dump() if camera else None,
        }

    @api.put("/v1/models/{model_id}/placement", tags=["Models"], responses=api_errors(403, 404, 422))
    async def save_placement(request: Request, model_id: str, placement: Placement, key: Owner) -> Model:
        """Save front, upright, floor and measured size. Viewer, download and AR all receive the result."""
        require_model(request, model_id, key)
        store = storage(request)
        async with placement_lock:
            camera = store.original_info(model_id).photo_camera
            saved = await run_in_threadpool(place, store, model_id, placement, camera)
            store.save_placement(model_id, saved)
        return require_model(request, model_id, key)

    @api.delete("/v1/models/{model_id}", status_code=204, tags=["Models"], responses=api_errors(403, 404))
    async def delete_model(request: Request, model_id: str, key: Owner) -> None:
        if not storage(request).delete(model_id, key):
            raise Failure("NOT_FOUND", "Model not found.", 404)

    @api.post("/v1/models/{model_id}/share", tags=["Shares"], responses=api_errors(403, 404, 503))
    async def create_share(request: Request, model_id: str, key: Owner) -> Share:
        require_model(request, model_id, key)
        if not settings.public_app:
            raise Failure("SHARING_UNAVAILABLE", "Sharing requires a configured public HTTPS origin.", 503)
        token, expiry = storage(request).share(model_id)
        return Share(
            token=token,
            share_id=share_id(token),
            mobile_url=f"{settings.public_app.rstrip('/')}/ar/{token}",
            expires_at=utc(expiry),
        )

    @api.get("/v1/models/{model_id}/shares", tags=["Shares"], responses=api_errors(403, 404))
    async def list_shares(request: Request, model_id: str, key: Owner) -> list[ShareLink]:
        require_model(request, model_id, key)
        return [
            ShareLink(share_id=link, expires_at=utc(expiry))
            for link, expiry in storage(request).list_shares(model_id, key)
        ]

    @api.delete(
        "/v1/models/{model_id}/shares/{link}",
        status_code=204,
        tags=["Shares"],
        responses=api_errors(403, 404),
    )
    async def revoke_share_link(request: Request, model_id: str, link: str, key: Owner) -> None:
        require_model(request, model_id, key)
        if not storage(request).revoke_share_id(model_id, key, link):
            raise Failure("NOT_FOUND", "Share link not found.", 404)

    @api.delete(
        "/v1/models/{model_id}/share/{token}",
        status_code=204,
        tags=["Shares"],
        responses=api_errors(403, 404),
    )
    async def revoke_share(request: Request, model_id: str, token: str, key: Owner) -> None:
        if not storage(request).revoke_share(model_id, key, token):
            raise Failure("NOT_FOUND", "Share link not found.", 404)

    def shared_asset(request: Request, token: str) -> SharedAsset:
        record = storage(request).shared(token)
        if not record:
            raise Failure("NOT_FOUND", "Share link not found.", 404)
        model, expires = record
        if expires <= time.time():
            raise Failure("EXPIRED", "The share link expired.", 410)
        return SharedAsset(
            model_id=model.id,
            name=model.name,
            expires_at=utc(expires),
            appearance=model.appearance,
            glb_url=f"{settings.base}/v1/share/{token}/glb",
            measured_dimensions_m=model.measured_dimensions_m,
            measured_axes=model.measured_axes,
            unit=model.placement.unit,
            annotations=model.annotations,
        )

    @api.get("/v1/share/{token}", tags=["Shares"], responses=api_errors(404, 410))
    async def share(request: Request, token: str, response: Response) -> SharedAsset:
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return shared_asset(request, token)

    @api.head(
        "/v1/share/{token}/glb", response_class=FileResponse, tags=["Shares"], responses=api_errors(404, 410)
    )
    @api.get(
        "/v1/share/{token}/glb",
        response_class=FileResponse,
        responses={**DOWNLOAD, **api_errors(404, 410)},
        tags=["Shares"],
    )
    async def share_glb(request: Request, token: str, download: bool = False) -> FileResponse:
        response = glb_response(request, shared_asset(request, token).model_id, download)
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Cross-Origin-Resource-Policy"] = "cross-origin"
        return response

    return api


app = create_app()
