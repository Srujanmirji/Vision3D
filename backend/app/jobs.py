import asyncio
import contextlib
import json
import logging
import os
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import numpy as np
import trimesh
from PIL import Image

from .config import Settings, provider_python
from .delight import delight_pil
from .fidelity import SF3D_CAMERA, compare
from .hybrid import build as build_hybrid
from .images import SOURCE_NAME
from .mesh import MAX_TRIANGLES, finish_mesh, load_mesh
from .multiview import load_photos, texture_from_views
from .placement import move_camera, write_placed
from .pose import FLAT_LIMIT, canonical_pose, flatness
from .providers import (
    DELIGHT_MARKER,
    HUNYUAN_SCRIPT,
    LOCAL_MESH_RESOLUTION,
    LOCAL_SCRIPTS,
    LOCAL_TEXTURE_RESOLUTION,
    MULTIVIEW_SCRIPT,
    SF3D_SCRIPT,
    Provider,
    hunyuan_env,
    local_env,
    sf3d_env,
)
from .scan import SCAN_DETAIL, scan_to_glb
from .schemas import Failure, InferenceHealth, MeshInfo
from .storage import Storage
from .texture import TextureReport, refine, replace_base_colour

logger = logging.getLogger("uvicorn.error")
HUNYUAN_TIMEOUT = 300
# Present in a job's folder when the owner asked for the slower hybrid shape step.
BETTER_SHAPE_MARKER = "better-shape"
VIEWS_TIMEOUT = 900  # Hunyuan3D-2mv took 5-7 min on a 16 GB M5 under memory pressure
ERRORS = {
    "PROVIDER_UNAVAILABLE": "The generation provider is unavailable.",
    "QUOTA_EXCEEDED": "The generation provider has no quota available.",
    "QUEUE_TIMEOUT": "The job waited too long for a worker. Please try again.",
    "TIMEOUT": "Generation exceeded its time limit.",
    "INVALID_MODEL": "The provider output could not be validated and processed.",
    "CANCELLED": "Generation was cancelled.",
    "INTERRUPTED": "The backend shut down before generation finished.",
    "UNKNOWN_ERROR": "Generation failed because of an internal error.",
    "SHAPE_NOT_IMPROVED": "The better shape did not match your photo closely enough. Your original model is unchanged.",
    "TEXTURE_NOT_MATCHED": "The front photo did not match the shape closely enough. Try a straight-on photo.",
}


def event(name: str, **fields: str) -> None:
    logger.info(json.dumps({"event": name, **fields}))


class Runner(Protocol):
    async def __call__(
        self,
        provider: Provider,
        folder: Path,
        remove: bool,
        config: Settings,
        stage: Callable[[str], None],
    ) -> MeshInfo: ...


def stderr_category(tail: bytes) -> str:
    # Provider output can contain secrets or signed URLs. Only log fixed classifications.
    for marker, label in (
        (b"Traceback", "traceback"),
        (b"Warning", "warning"),
        (b"Error", "error"),
    ):
        if marker in tail:
            return label
    return "unclassified" if tail else "empty"


async def stderr_tail(stream: asyncio.StreamReader) -> bytes:
    tail = b""
    while chunk := await stream.read(4096):
        tail = (tail + chunk)[-4096:]
    return tail


async def run_step(
    args: list[str], env: dict[str, str], failure: str = "Local background removal failed."
) -> None:
    """One local step (background removal, a scan); killed if the job is cancelled or times out."""
    process = await asyncio.create_subprocess_exec(
        *args, env=env, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
    )
    try:
        if await process.wait() != 0:
            raise Failure("PROVIDER_UNAVAILABLE", failure, 503)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


class WarmModel:
    """One model process (TripoSR or SF3D) that stays loaded between jobs, saving its load time each job.

    Jobs run one at a time (the queue gate), so it handles one request at a time. Only one model is kept
    in memory: asking for the other one replaces it. If a request is cancelled or times out, its state
    is unknown: the process is killed and the next job starts a new one.
    """

    def __init__(self) -> None:
        self.process: asyncio.subprocess.Process | None = None
        self.command: tuple[str, ...] = ()
        self.loop: asyncio.AbstractEventLoop | None = None

    def forget_foreign(self) -> None:
        """A process started by another event loop can be killed here, but cannot be awaited."""
        if self.process and self.loop is not asyncio.get_running_loop():
            if self.process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    self.process.kill()
            self.process = None

    async def start(self, command: tuple[str, ...], env: dict[str, str]) -> asyncio.subprocess.Process:
        self.forget_foreign()
        if self.process and self.process.returncode is None and self.command == command:
            return self.process
        await self.stop()
        self.process = await asyncio.create_subprocess_exec(
            *command,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        self.command = command
        self.loop = asyncio.get_running_loop()
        assert self.process.stdout is not None
        try:
            ready = await self.process.stdout.readline()
            started = self.read_reply(ready).get("ready") is True
        except (asyncio.CancelledError, Failure):
            # Cancelled or timed out while loading: the unread "ready" line would desync the next job.
            await self.stop()
            raise
        if not started:
            await self.stop()
            raise Failure("TRANSIENT_PROVIDER_ERROR", "The local 3D model could not start.", 503)
        return self.process

    @staticmethod
    def read_reply(line: bytes) -> dict[str, object]:
        try:
            reply: object = json.loads(line)
        except (ValueError, UnicodeError) as exc:
            raise Failure("TRANSIENT_PROVIDER_ERROR", "The local worker stopped or sent an invalid reply.", 503) from exc
        if not isinstance(reply, dict):
            raise Failure("TRANSIENT_PROVIDER_ERROR", "The local worker sent an invalid reply.", 503)
        return reply

    async def reconstruct(
        self, command: tuple[str, ...], env: dict[str, str], request: dict[str, object]
    ) -> dict[str, object]:
        process = await self.start(command, env)
        assert process.stdin is not None and process.stdout is not None
        answered = False
        try:
            process.stdin.write((json.dumps(request) + "\n").encode())
            await process.stdin.drain()
            reply = self.read_reply(await process.stdout.readline())
            answered = True
        except (BrokenPipeError, ConnectionResetError) as exc:
            raise Failure("TRANSIENT_PROVIDER_ERROR", "The local worker connection closed.", 503) from exc
        finally:
            if not answered:
                await self.stop()
        if reply.get("ok") is not True:
            raise Failure("PROVIDER_UNAVAILABLE", "The local 3D model failed on this photo.", 503)
        return reply

    async def stop(self) -> None:
        self.forget_foreign()
        if self.process and self.process.returncode is None:
            self.process.kill()
            await self.process.wait()
        self.process = None


WARM = WarmModel()


async def local_runner(
    provider: Provider,
    folder: Path,
    remove: bool,
    config: Settings,
    stage: Callable[[str], None],
) -> MeshInfo:
    """TripoSR on this machine: background removal per job, reconstruction in the warm process."""
    home = Path(provider.space)
    prepared = folder.parent / "input.png"
    if remove:
        stage("provider_preprocessing")
        python = str(provider_python(home))
        cutout = folder / "foreground.png"
        await run_step([python, str(LOCAL_SCRIPTS / "prep.py"), str(prepared), str(cutout)], local_env(home))
        prepared = cutout
    stage("provider_running")
    raw = folder / "raw.glb"
    command = (str(provider_python(home)), str(LOCAL_SCRIPTS / "infer.py"), "--serve")
    request = {
        "input": str(prepared), "output": str(raw),
        "resolution": LOCAL_MESH_RESOLUTION, "texture": LOCAL_TEXTURE_RESOLUTION,
        "max_triangles": MAX_TRIANGLES,
    }
    await WARM.reconstruct(command, local_env(home), request)
    stage("validating")
    return await asyncio.to_thread(finish_mesh, raw, folder / "model.glb", config.max_model, False)


async def sf3d_runner(
    provider: Provider,
    folder: Path,
    remove: bool,
    config: Settings,
    stage: Callable[[str], None],
) -> MeshInfo:
    """Stable Fast 3D on this machine; its worker removes the background itself."""
    home = Path(provider.space)
    stage("provider_running")
    raw = folder / "raw.glb"
    command = (str(provider_python(home)), str(SF3D_SCRIPT), "--serve")
    photo = folder / "photo.png"
    request = {
        "input": str(folder.parent / "input.png"),
        "output": str(raw),
        "remove": remove,
        "photo": str(photo),
    }
    reply = await WARM.reconstruct(command, sf3d_env(home), request)
    stage("validating")
    info = await asyncio.to_thread(finish_mesh, raw, folder / "model.glb", config.max_model, False)
    frame = reply.get("frame")
    crop = frame if isinstance(frame, list) else None
    source = folder.parent / SOURCE_NAME
    info = await asyncio.to_thread(match_photo, info, folder / "model.glb", photo, source, crop)
    flat = info.fidelity is not None and "flat_reconstruction" in info.fidelity.flags
    wanted = (folder.parent / BETTER_SHAPE_MARKER).is_file()
    if config.hunyuan_home and wanted and info.photo_camera and not flat:
        stage("refining_shape")
        info = await refine_shape(config.hunyuan_home, folder, info, source, crop, config.max_model)
    return info


async def refine_shape(
    home: Path, folder: Path, info: MeshInfo, source: Path, frame: list[int] | None, limit: int
) -> MeshInfo:
    """Optional hybrid step: Hunyuan3D-2mini's shape, coloured from the photo and SF3D. Any failure or a shape
    that disagrees with SF3D's keeps the SF3D model."""
    # One model in memory at a time (8 GB Macs); the next photo job reloads SF3D.
    await WARM.stop()
    command = [str(provider_python(home)), str(HUNYUAN_SCRIPT), str(folder / "photo.png")]
    try:
        async with asyncio.timeout(HUNYUAN_TIMEOUT):
            await run_step([*command, str(folder / "shape.glb")], hunyuan_env(home), "Hunyuan3D-2mini failed.")
    except (Failure, TimeoutError, OSError) as exc:
        event("hybrid_skipped", reason=type(exc).__name__)
        return info
    return await asyncio.to_thread(apply_hybrid, info, folder, source, frame, limit)


def apply_hybrid(info: MeshInfo, folder: Path, source: Path, frame: list[int] | None, limit: int) -> MeshInfo:
    camera = info.photo_camera
    if camera is None:
        return info
    try:
        coloured = trimesh.load_scene(folder / "model.glb", file_type="glb", process=False).to_mesh()
        shape = trimesh.load_scene(folder / "shape.glb", file_type="glb", process=False).to_mesh()
        with Image.open(folder / "photo.png") as image:
            cutout = image.convert("RGBA")
        hires = framed_source(source, frame, cutout.width) or cutout.convert("RGB")
        baseline = info.fidelity.silhouette_iou if info.fidelity else 0.0
        built = build_hybrid(shape, coloured, cutout, hires, camera, baseline)
        if built is None:
            event("hybrid_rejected", reason="shape_or_outline")
            return info
        mesh, report = built
        mesh.export(folder / "hybrid-raw.glb")
        hybrid = finish_mesh(folder / "hybrid-raw.glb", folder / "hybrid.glb", limit, False)
        fidelity = compare(load_mesh(folder / "hybrid.glb"), cutout.getchannel("A"), camera)
    except Exception as exc:  # noqa: BLE001 - never lose a valid model over an enhancement
        event("hybrid_skipped", reason=type(exc).__name__)
        return info
    (folder / "hybrid.glb").replace(folder / "model.glb")
    return hybrid.model_copy(
        update={"photo_camera": camera, "fidelity": fidelity, "texture_match": report.texture, "hybrid": report}
    )


FLAT_ADVICE = (
    "The model came out almost flat, so it is not a usable 3D shape. Retake the photo with the object alone, "
    "in focus, on a plain background, or use Scan mode."
)


def framed_source(source: Path, frame: list[int] | None, size: int) -> Image.Image | None:
    """The worker's framing crop (in input.png pixels) cut from the higher-resolution copy of the upload."""
    worker_input = source.with_name("input.png")
    if frame is None or len(frame) != 3 or not source.is_file() or not worker_input.is_file():
        return None
    with Image.open(worker_input) as small:
        input_edge = max(small.size)
    with Image.open(source) as image:
        scale = max(image.size) / input_edge
        left, top, side = (round(value * scale) for value in frame)
        crop = image.convert("RGB").crop((left, top, left + side, top + side))
    return crop if crop.width >= size else None


def project_photo(
    info: MeshInfo, model: Path, cutout: Image.Image, source: Path, frame: list[int] | None
) -> TextureReport | None:
    """Photo colour onto the texture. An enhancement only: any failure keeps SF3D's texture and is logged."""
    if info.appearance not in ("baked_texture", "native_texture"):
        return None
    try:
        textured = trimesh.load_scene(model, file_type="glb", process=False).to_mesh()
        base = getattr(textured.visual.material, "baseColorTexture", None)
        if base is None or getattr(textured.visual, "uv", None) is None:
            return None
        hires = framed_source(source, frame, cutout.width) or cutout.convert("RGB")
        if (source.parent / DELIGHT_MARKER).is_file():
            hires = delight_pil(hires)
        atlas, report = refine(textured, base, cutout, hires, SF3D_CAMERA)
        replace_base_colour(model, atlas)
        return report
    except Exception as exc:  # noqa: BLE001 - never lose a valid model over an enhancement
        event("texture_match_skipped", reason=type(exc).__name__)
        return None


def stand_upright(model: Path) -> tuple[np.ndarray, bool]:
    """Pose the model upright facing +Z. Returns the transform applied and whether the result is flat
    (left as generated). A pose failure keeps the model as generated and is logged."""
    mesh = load_mesh(model)
    if flatness(mesh) < FLAT_LIMIT:
        return np.eye(4), True
    try:
        transform = canonical_pose(mesh, SF3D_CAMERA)
        write_placed(model, model, transform)
        return transform, False
    except Exception as exc:  # noqa: BLE001 - never lose a valid model over an enhancement
        event("upright_pose_skipped", reason=type(exc).__name__)
        return np.eye(4), False


def match_photo(info: MeshInfo, model: Path, photo: Path, source: Path, frame: list[int] | None) -> MeshInfo:
    """For a framed SF3D cutout: project the photo onto the texture, stand the model upright facing +Z, and
    attach the moved photo camera and the comparison. Without a framed cutout, drop the photo."""
    try:
        with Image.open(photo) as image:
            framed = image.width == image.height and image.mode == "RGBA"
            cutout = image.convert("RGBA") if framed else None
        if cutout is None or cutout.getchannel("A").getextrema()[0] == 255:
            raise ValueError("SF3D did not receive a framed cutout")
        report = project_photo(info, model, cutout, source, frame)
        transform, flat = stand_upright(model)
        camera = move_camera(SF3D_CAMERA, transform)
        posed = load_mesh(model)
        fidelity = compare(posed, cutout.getchannel("A"), camera)
        if flat:
            # A near-flat result has no reliable base to stand on; keep it as SF3D framed it and say why.
            update = {
                "flags": [*fidelity.flags, "flat_reconstruction"],
                "advice": [*fidelity.advice, FLAT_ADVICE],
            }
            fidelity = fidelity.model_copy(update=update)
    except (OSError, ValueError, KeyError) as exc:
        event("photo_comparison_skipped", reason=type(exc).__name__)
        photo.unlink(missing_ok=True)
        return info
    extent = posed.bounds[1] - posed.bounds[0]
    return info.model_copy(
        update={
            "photo_camera": camera,
            "fidelity": fidelity,
            "texture_match": report,
            "bounds_extent": (float(extent[0]), float(extent[1]), float(extent[2])),
            "byte_size": model.stat().st_size,
        }
    )


async def scan_runner(
    provider: Provider,
    folder: Path,
    remove: bool,
    config: Settings,
    stage: Callable[[str], None],
) -> MeshInfo:
    """Object Capture from the job's photo set. Its binary path is the provider's `space`.

    Object Capture fails with processError when a warm SF3D or TripoSR process holds several GB on a 16 GB
    Mac, so the warm model is released first; the next photo job reloads it."""
    stage("provider_running")
    await WARM.stop()
    output = folder / "scan"
    output.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "HF_TOKEN"}
    await run_step(
        [provider.space, str(folder.parent / "photos"), str(output), SCAN_DETAIL],
        env,
        "The scan failed. Use more overlapping photos of a textured object; plain single-colour surfaces cannot be scanned.",
    )
    stage("validating")
    await asyncio.to_thread(scan_to_glb, output, folder / "raw.glb")
    return await asyncio.to_thread(finish_mesh, folder / "raw.glb", folder / "model.glb", config.max_model, False)


async def views_runner(
    provider: Provider,
    folder: Path,
    remove: bool,
    config: Settings,
    stage: Callable[[str], None],
) -> MeshInfo:
    """Four-photo mode: Hunyuan3D-2mv shape from the views, textured from those photos. Its home is `space`."""
    stage("provider_running")
    home = Path(provider.space)
    views = folder.parent / "views"
    await WARM.stop()  # one model in memory at a time
    command = [str(provider_python(home)), str(MULTIVIEW_SCRIPT), str(views), str(folder / "shape.glb")]
    async with asyncio.timeout(VIEWS_TIMEOUT):
        await run_step(command, hunyuan_env(home), "Four-photo reconstruction failed. Retake the photos on a plain background.")
    stage("validating")
    return await asyncio.to_thread(texture_views, folder, views, config.max_model)


async def improve_runner(
    provider: Provider,
    folder: Path,
    remove: bool,
    config: Settings,
    stage: Callable[[str], None],
) -> MeshInfo:
    """Better shape for an existing model: its posed GLB, photo and info were copied into the job folder."""
    stage("refining_shape")
    shutil.copy(folder.parent / "base.glb", folder / "model.glb")
    shutil.copy(folder.parent / "photo.png", folder / "photo.png")
    info = MeshInfo.model_validate_json((folder.parent / "info.json").read_text())
    improved = await refine_shape(Path(provider.space), folder, info, folder.parent / SOURCE_NAME, None, config.max_model)
    if improved.hybrid is None:
        raise Failure("SHAPE_NOT_IMPROVED", ERRORS["SHAPE_NOT_IMPROVED"], 422)
    return improved


async def retexture_runner(
    provider: Provider, folder: Path, config: Settings, stage: Callable[[str], None],
) -> MeshInfo:
    home = Path(provider.space)
    views = folder.parent / "views"
    await WARM.stop()
    stage("provider_preprocessing")
    await run_step(
        [str(provider_python(home)), str(MULTIVIEW_SCRIPT), str(views), "--cutouts-only"],
        hunyuan_env(home),
    )
    stage("rebuilding_texture")
    env = {key: value for key, value in os.environ.items() if key != "HF_TOKEN"}
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    await run_step(
        [sys.executable, "-m", "app.retexture", str(folder), str(config.max_model)], env,
    )
    stage("validating")
    if not (folder / "info.json").is_file():
        raise Failure("TEXTURE_NOT_MATCHED", ERRORS["TEXTURE_NOT_MATCHED"], 422)
    return MeshInfo.model_validate_json((folder / "info.json").read_text())


def texture_views(folder: Path, views: Path, limit: int) -> MeshInfo:
    shape = trimesh.load_scene(folder / "shape.glb", file_type="glb", process=False).to_mesh()
    delight = (folder.parent / DELIGHT_MARKER).is_file()
    built = texture_from_views(shape, load_photos(views, delight=delight))
    if built is None:
        raise Failure(
            "INVALID_MODEL",
            "The shape did not match the front photo. Retake the photos with the object alone on a plain background.",
        )
    mesh, report = built
    mesh.export(folder / "raw.glb")
    info = finish_mesh(folder / "raw.glb", folder / "model.glb", limit, False)
    return info.model_copy(update={"multiview": report})


def import_model(source: Path, target: Path, limit: int) -> MeshInfo:
    """An existing exact model: validate it like generated output, within the phone triangle budget."""
    if len(load_mesh(source).faces) > MAX_TRIANGLES:
        raise Failure("INVALID_MODEL", f"Simplify the model to {MAX_TRIANGLES:,} triangles or fewer before importing.")
    return finish_mesh(source, target, limit, True, keep_materials=True)


async def subprocess_runner(
    provider: Provider,
    folder: Path,
    remove: bool,
    config: Settings,
    stage: Callable[[str], None],
) -> MeshInfo:
    if provider.kind == "local":
        return await local_runner(provider, folder, remove, config, stage)
    if provider.kind == "sf3d":
        return await sf3d_runner(provider, folder, remove, config, stage)
    if provider.kind == "scan":
        return await scan_runner(provider, folder, remove, config, stage)
    if provider.kind == "views":
        return await views_runner(provider, folder, remove, config, stage)
    if provider.kind == "improve":
        return await improve_runner(provider, folder, remove, config, stage)
    if provider.kind == "retexture":
        return await retexture_runner(provider, folder, config, stage)
    if provider.kind == "import":
        stage("validating")
        return await asyncio.to_thread(import_model, folder.parent / "upload.glb", folder / "model.glb", config.max_model)
    env = dict(os.environ)
    env.pop("HF_TOKEN", None)
    if provider.use_token and config.hf_token:
        env["HF_TOKEN"] = config.hf_token
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "app.providers",
        provider.kind,
        provider.space,
        str(folder.parent / "input.png"),
        str(folder),
        str(int(remove)),
        str(config.max_model),
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    assert process.stderr is not None
    diagnostics = asyncio.create_task(stderr_tail(process.stderr))
    try:
        assert process.stdout is not None
        info = None
        error = "PROVIDER_UNAVAILABLE"
        async for line in process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if "stage" in message:
                stage(str(message["stage"]))
            elif "info" in message:
                info = MeshInfo.model_validate(message["info"])
            elif "error" in message:
                error = message["error"]
                diagnostic = message.get("diagnostic")
                if isinstance(diagnostic, str) and diagnostic in {
                    "AppError",
                    "HTTPStatusError",
                    "ReadTimeout",
                    "ConnectTimeout",
                    "ConnectError",
                    "RuntimeError",
                    "ValueError",
                    "OSError",
                    "TypeError",
                    "TimeoutError",
                    "RemoteProtocolError",
                }:
                    event("provider_worker_error", provider=provider.id, exception=diagnostic)

        if await process.wait() == 0 and info and (folder / "model.glb").is_file():
            return info
        raise Failure(error, ERRORS.get(error, ERRORS["PROVIDER_UNAVAILABLE"]))
    finally:
        if process.returncode is None:
            # Windows termination does not run the wrapper's SIGTERM handler. Stop its cutout child too.
            if sys.platform == "win32" and provider.kind in ("round", "box"):
                taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
                with contextlib.suppress(OSError, TimeoutError):
                    killer = await asyncio.create_subprocess_exec(
                        str(taskkill), "/PID", str(process.pid), "/T", "/F",
                        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                    )
                    await asyncio.wait_for(killer.wait(), timeout=2)
            try:
                process.terminate()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(process.wait(), timeout=1)
            except TimeoutError:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                await process.wait()

        tail = await diagnostics
        if process.returncode != 0:
            event(
                "provider_worker_exit",
                provider=provider.id,
                exit_code=str(process.returncode),
                stderr_category=stderr_category(tail),
            )


class Jobs:
    def __init__(self, store: Storage, config: Settings, runner: Runner) -> None:
        self.store = store
        self.config = config
        self.runner = runner
        self.gate = asyncio.Semaphore(1)
        self.active: dict[str, asyncio.Task[None]] = {}
        self.ai_jobs: set[str] = set()
        self.last_ai_success: Provider | None = None
        self.last_ai_failed = False

    def inference_health(self, configured: bool) -> InferenceHealth:
        state: InferenceHealth = InferenceHealth(state="unconfigured", active_jobs=len(self.ai_jobs))
        if configured:
            state.state = "unverified"
        if self.last_ai_success:
            provider = self.last_ai_success
            state.last_successful_provider = provider.id
            if provider.kind not in ("sf3d", "local") or (
                WARM.process and WARM.process.returncode is None
            ):
                state.state = "ready"
        if self.last_ai_failed:
            state.state = "degraded"
        if self.ai_jobs:
            state.state = "busy"
        return state

    def enqueue(self, key: str, owner: str, providers: tuple[Provider, ...], remove: bool) -> None:
        if providers[0].kind not in ("round", "box", "scan", "import", "retexture"):
            self.ai_jobs.add(key)
        task = asyncio.create_task(self.run(key, owner, providers, remove))
        self.active[key] = task

        def finished(_: asyncio.Task[None]) -> None:
            self.active.pop(key, None)
            self.ai_jobs.discard(key)
            shutil.rmtree(self.store.work / key, ignore_errors=True)

        task.add_done_callback(finished)

    def fail(self, key: str, code: str) -> None:
        stage = "cancelled" if code == "CANCELLED" else "failed"
        if self.store.transition(key, "failed", stage, error={"code": code, "message": ERRORS[code]}):
            if key in self.ai_jobs and code not in ("CANCELLED", "INTERRUPTED", "QUEUE_TIMEOUT"):
                self.last_ai_failed = True
            event("job_failed", job_id=key, code=code)

    async def run(self, key: str, owner: str, providers: tuple[Provider, ...], remove: bool) -> None:
        try:
            try:
                async with asyncio.timeout(self.config.queue_timeout):
                    await self.gate.acquire()
            except TimeoutError:
                self.fail(key, "QUEUE_TIMEOUT")
                return
            try:
                async with asyncio.timeout(self.config.deadline):
                    await self.execute(key, owner, providers, remove)
            finally:
                self.gate.release()

        except TimeoutError:
            self.fail(key, "TIMEOUT")
        except asyncio.CancelledError:
            self.fail(key, "INTERRUPTED")
            raise
        except Exception as exc:  # noqa: BLE001 - keep external error payloads generic
            event("job_internal_error", job_id=key, exception=type(exc).__name__)
            self.fail(key, "UNKNOWN_ERROR")

    async def execute(self, key: str, owner: str, providers: tuple[Provider, ...], remove: bool) -> None:
        failure = "PROVIDER_UNAVAILABLE"
        for index, provider in enumerate(providers):

            def stage(value: str, provider_id: str = provider.id) -> None:
                self.store.transition(key, "processing", value, provider=provider_id)

            for retry in range(2):
                inside = self.store.work / key / f"{index}-{retry}"
                inside.mkdir()
                stage("contacting_provider")
                try:
                    async with asyncio.timeout(self.config.attempt_timeout):
                        info = await self.runner(provider, inside, remove, self.config, stage)
                    if provider.kind == "retexture":
                        self.store.publish_texture_draft(key, info, inside)
                    else:
                        self.store.publish(key, owner, provider.id, info, inside / "model.glb", inside / "photo.png")
                    if key in self.ai_jobs:
                        self.last_ai_success = provider
                        self.last_ai_failed = False
                    event("job_succeeded", job_id=key, provider=provider.id)
                    return
                except TimeoutError:
                    failure = "TIMEOUT"
                    break
                except Failure as exc:
                    if exc.error.code != "TRANSIENT_PROVIDER_ERROR":
                        failure = exc.error.code
                        break
                    failure = "PROVIDER_UNAVAILABLE"
                    if retry == 0:
                        stage("retrying")
                        await asyncio.sleep(0.5)
            # Without this, a failing main model looks like poor quality from the fallback.
            event("provider_failed", job_id=key, provider=provider.id, code=failure)
        self.fail(key, failure if failure in ERRORS else "PROVIDER_UNAVAILABLE")

    def cancel(self, key: str) -> None:
        self.fail(key, "CANCELLED")
        if task := self.active.get(key):
            task.cancel()

    async def close(self) -> None:
        active = list(self.active.items())
        for key, task in active:
            if not task.cancelling():
                self.fail(key, "INTERRUPTED")
                task.cancel()
        await asyncio.gather(*(task for _, task in active), return_exceptions=True)
        await WARM.stop()
