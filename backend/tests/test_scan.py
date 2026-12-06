import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
import trimesh
from fastapi.testclient import TestClient
from PIL import Image
from test_backend import terminal

from app.config import Settings
from app.main import create_app
from app.mesh import document, finish_mesh
from app.providers import Provider
from app.scan import MAX_PHOTOS, MIN_PHOTOS, scan_to_glb
from app.schemas import Failure, MeshInfo

SCAN_SOURCE = Path(__file__).resolve().parents[1] / "local_scan" / "scan.swift"


def jpeg(seed: int) -> bytes:
    image = Image.fromarray(np.random.default_rng(seed).integers(0, 255, (48, 64, 3), dtype=np.uint8))
    output = BytesIO()
    image.save(output, format="JPEG")
    return output.getvalue()


def textured_obj(folder: Path) -> None:
    """A textured OBJ with MTL and PNG, laid out like Object Capture's output folder."""
    mesh = trimesh.creation.box(extents=(0.3, 0.2, 0.1))
    texture = Image.fromarray(np.random.default_rng(1).integers(0, 255, (64, 64, 3), dtype=np.uint8))
    uv = np.random.default_rng(2).random((len(mesh.vertices), 2))
    material = trimesh.visual.material.SimpleMaterial(image=texture)  # type: ignore[no-untyped-call]
    mesh.visual = trimesh.visual.TextureVisuals(uv=uv, material=material)  # type: ignore[no-untyped-call]
    folder.mkdir(parents=True, exist_ok=True)
    mesh.export(folder / "baked_mesh.obj")


def executable(tmp_path: Path) -> Path:
    binary = tmp_path / "vision3d-scan"
    binary.write_text("#!/bin/sh\nexit 0\n")
    binary.chmod(0o755)
    return binary


async def scan_fixture(
    provider: Provider, folder: Path, remove: bool, config: Settings, stage: Callable[[str], None]
) -> MeshInfo:
    assert provider.kind == "scan" and not remove
    photos = sorted((folder.parent / "photos").iterdir())
    assert len(photos) == MIN_PHOTOS and all(Image.open(p).format == "PNG" for p in photos)
    textured_obj(folder / "scan")
    scan_to_glb(folder / "scan", folder / "raw.glb")
    return finish_mesh(folder / "raw.glb", folder / "model.glb", config.max_model, False)


def test_scan_converts_textured_obj_to_native_texture_glb(tmp_path: Path) -> None:
    textured_obj(tmp_path / "scan")
    scan_to_glb(tmp_path / "scan", tmp_path / "raw.glb")
    info = finish_mesh(tmp_path / "raw.glb", tmp_path / "model.glb", 10_000_000, False)
    assert info.appearance == "native_texture" and info.triangles == 12
    document(tmp_path / "model.glb", 10_000_000)


def test_scan_rejects_missing_or_untextured_output(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    with pytest.raises(Failure):
        scan_to_glb(tmp_path / "empty", tmp_path / "raw.glb")
    (tmp_path / "plain").mkdir()
    trimesh.creation.box().export(tmp_path / "plain" / "mesh.obj")
    with pytest.raises(Failure):
        scan_to_glb(tmp_path / "plain", tmp_path / "raw.glb")


@pytest.mark.skipif(sys.platform == "win32", reason="Apple Object Capture is unavailable on Windows")
def test_scan_endpoint_queues_a_local_job_and_validates_the_photo_set(tmp_path: Path) -> None:
    config = Settings(data=tmp_path / "data", scan_binary=executable(tmp_path))
    with TestClient(create_app(config, scan_fixture)) as client:
        assert client.get("/health").json()["scan_mode"] is True
        too_few = [("images", (f"{i}.jpg", jpeg(i), "image/jpeg")) for i in range(MIN_PHOTOS - 1)]
        assert client.post("/v1/scans", files=too_few).status_code == 422
        photos = [("images", (f"{i}.jpg", jpeg(i), "image/jpeg")) for i in range(MIN_PHOTOS)]
        created = client.post("/v1/scans", files=photos)
        assert created.status_code == 202, created.text
        job = terminal(client, created.json()["job_id"])
        assert job["status"] == "succeeded" and job["provider"] == "scan-local"
        model = client.get(f"/v1/models/{job['model_id']}").json()
        assert model["appearance"] == "native_texture" and model["photo_camera"] is None
        broken = photos[:-1] + [("images", ("x.jpg", b"not an image", "image/jpeg"))]
        assert client.post("/v1/scans", files=broken).status_code == 422
        foreign = client.post("/v1/scans", files=photos, headers={"Origin": "https://evil.example"})
        assert foreign.status_code == 403
    assert MAX_PHOTOS >= MIN_PHOTOS


def test_scan_mode_is_unavailable_without_the_helper(tmp_path: Path) -> None:
    with TestClient(create_app(Settings(data=tmp_path, community_demo=True))) as client:
        assert client.get("/health").json()["scan_mode"] is False
        photos = [("images", (f"{i}.jpg", jpeg(i), "image/jpeg")) for i in range(MIN_PHOTOS)]
        assert client.post("/v1/scans", files=photos).json()["error"]["code"] == "SCAN_MODE_UNAVAILABLE"


def test_scan_binary_must_be_executable(tmp_path: Path) -> None:
    plain = tmp_path / "not-executable"
    plain.write_text("")
    with pytest.raises(ValueError):
        Settings(data=tmp_path, scan_binary=plain)


@pytest.mark.skipif(
    os.getenv("VISION3D_RUN_SCAN") != "1" or not shutil.which("swiftc"),
    reason="Set VISION3D_RUN_SCAN=1 and VISION3D_SCAN_PHOTOS to a folder of overlapping photos",
)
def test_live_object_capture_builds_a_valid_model(tmp_path: Path) -> None:
    binary = tmp_path / "vision3d-scan"
    subprocess.run(["swiftc", "-O", str(SCAN_SOURCE), "-o", str(binary)], check=True)
    output = tmp_path / "scan"
    output.mkdir()
    subprocess.run([str(binary), os.environ["VISION3D_SCAN_PHOTOS"], str(output), "reduced"], check=True)
    scan_to_glb(output, tmp_path / "raw.glb")
    assert finish_mesh(tmp_path / "raw.glb", tmp_path / "model.glb", 10_000_000, False).triangles > 1000


async def import_only(
    provider: Provider, folder: Path, remove: bool, config: Settings, stage: Callable[[str], None]
) -> MeshInfo:
    from app.jobs import subprocess_runner

    assert provider.kind == "import"
    return await subprocess_runner(provider, folder, remove, config, stage)


def test_import_validates_an_exact_model_and_rejects_bad_files(tmp_path: Path) -> None:
    textured_obj(tmp_path / "obj")
    scan_to_glb(tmp_path / "obj", tmp_path / "exact.glb")
    dense = tmp_path / "dense.glb"
    trimesh.creation.icosphere(subdivisions=7).export(dense)
    with TestClient(create_app(Settings(data=tmp_path / "data"), import_only)) as client:
        created = client.post("/v1/models/import", files={"model": ("exact.glb", (tmp_path / "exact.glb").read_bytes())})
        assert created.status_code == 202, created.text
        job = terminal(client, created.json()["job_id"])
        assert job["status"] == "succeeded" and job["provider"] == "import"
        model = client.get(f"/v1/models/{job['model_id']}").json()
        assert model["bounds_extent"] == pytest.approx([0.3, 0.2, 0.1])
        assert client.post("/v1/models/import", files={"model": ("a.glb", b"not a model")}).status_code == 422
        too_dense = client.post("/v1/models/import", files={"model": ("d.glb", dense.read_bytes())})
        assert terminal(client, too_dense.json()["job_id"])["error"]["code"] == "INVALID_MODEL"  # type: ignore[index]


@pytest.mark.skipif(sys.platform == "win32", reason="Apple Object Capture is unavailable on Windows")
def test_scan_runner_releases_the_warm_model_before_object_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from app import jobs

    calls: list[str] = []

    async def stop() -> None:
        calls.append("release warm model")

    async def step(args: list[str], env: dict[str, str], failure: str = "") -> None:
        calls.append("scan")
        textured_obj(Path(args[2]))

    monkeypatch.setattr(jobs.WARM, "stop", stop)
    monkeypatch.setattr(jobs, "run_step", step)
    folder = tmp_path / "job" / "0-0"
    folder.mkdir(parents=True)
    scanner = Provider("scan-local", "Scan", str(executable(tmp_path)), "scan", True)
    info = asyncio.run(jobs.scan_runner(scanner, folder, False, Settings(data=tmp_path / "data"), lambda _: None))
    assert calls == ["release warm model", "scan"] and info.appearance == "native_texture"


def test_import_keeps_solid_colour_materials(tmp_path: Path) -> None:
    part = trimesh.creation.box(extents=(0.4, 0.2, 0.1))
    part.visual = trimesh.visual.TextureVisuals(  # type: ignore[no-untyped-call]
        material=trimesh.visual.material.PBRMaterial(  # type: ignore[no-untyped-call]
            baseColorFactor=[200, 30, 30, 255], metallicFactor=0.4
        )
    )
    part.export(tmp_path / "cad.glb")
    with TestClient(create_app(Settings(data=tmp_path / "data"), import_only)) as client:
        created = client.post("/v1/models/import", files={"model": ("cad.glb", (tmp_path / "cad.glb").read_bytes())})
        job = terminal(client, created.json()["job_id"])
        assert job["status"] == "succeeded", job
        model = client.get(f"/v1/models/{job['model_id']}").json()
        assert model["appearance"] == "native_material"
        glb = client.get(f"/v1/models/{job['model_id']}/glb").content
    assert glb == (tmp_path / "cad.glb").read_bytes()


def test_cors_allows_placement_put_from_the_frontend(tmp_path: Path) -> None:
    with TestClient(create_app(Settings(data=tmp_path / "data"), import_only)) as client:
        reply = client.options(
            "/v1/models/x/placement",
            headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "PUT"},
        )
    assert reply.status_code == 200 and "PUT" in reply.headers["access-control-allow-methods"]
