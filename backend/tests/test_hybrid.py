from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
import trimesh
import xatlas  # type: ignore[import-not-found]
from PIL import Image

from app.config import Settings, provider_python
from app.fidelity import SF3D_CAMERA, project
from app.hybrid import build, register
from app.jobs import apply_hybrid
from app.mesh import finish_mesh
from app.schemas import MeshInfo

BROWN = (120, 80, 40)


def chair_like() -> trimesh.Trimesh:
    """A seat on four legs: thin parts that registration must not ignore."""
    seat = trimesh.creation.box(extents=(0.6, 0.1, 0.5))
    seat.apply_translation((0, 0.4, 0))
    legs = [trimesh.creation.box(extents=(0.06, 0.35, 0.06)) for _ in range(4)]
    for leg, (x, z) in zip(legs, [(-0.25, -0.2), (0.25, -0.2), (-0.25, 0.2), (0.25, 0.2)], strict=True):
        leg.apply_translation((x, 0.175, z))
    return trimesh.util.concatenate([seat, *legs])  # type: ignore[return-value]


def textured(mesh: trimesh.Trimesh, colour: tuple[int, int, int]) -> trimesh.Trimesh:
    mapping, faces, uv = xatlas.parametrize(mesh.vertices, mesh.faces)
    out = trimesh.Trimesh(mesh.vertices[mapping], faces, process=False)
    material = trimesh.visual.material.PBRMaterial(  # type: ignore[no-untyped-call]
        baseColorTexture=Image.new("RGB", (128, 128), colour)
    )
    out.visual = trimesh.visual.TextureVisuals(uv=uv, material=material)  # type: ignore[no-untyped-call]
    return out


def turned_and_scaled(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """The same object as a different engine returns it: quarter turn, other scale and centre, retessellated."""
    other = mesh.subdivide()
    other.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))  # type: ignore[no-untyped-call]
    other.apply_scale(1.7)  # type: ignore[no-untyped-call]
    other.apply_translation((0.3, -0.2, 0.1))
    return other


def test_register_recovers_turn_scale_and_offset() -> None:
    target = chair_like()
    transform, error = register(turned_and_scaled(target), target)
    assert error < 0.01
    placed = turned_and_scaled(target)
    placed.apply_transform(transform)
    assert np.abs(placed.bounds - target.bounds).max() < 0.02


def test_build_colours_the_shape_and_refuses_a_different_object() -> None:
    coloured = textured(chair_like(), BROWN)
    alpha = Image.fromarray(project(coloured, SF3D_CAMERA, 128).astype(np.uint8) * 255)
    cutout = Image.new("RGBA", (128, 128), BROWN + (0,))
    cutout.putalpha(alpha)
    built = build(turned_and_scaled(chair_like()), coloured, cutout, cutout.convert("RGB"), SF3D_CAMERA)
    assert built is not None
    mesh, report = built
    assert report.registration_error < 0.01 and report.texture.observed_fraction > 0
    pixels = np.asarray(mesh.visual.material.baseColorTexture).reshape(-1, 3)  # type: ignore[union-attr]
    assert np.abs(np.median(pixels, axis=0) - BROWN).max() < 6
    assert report.outline_iou >= report.outline_iou_before_fit
    # Kept as SF3D when the hybrid cannot match the photo outline nearly as well.
    assert (
        build(turned_and_scaled(chair_like()), coloured, cutout, cutout.convert("RGB"), SF3D_CAMERA, 1.1)
        is None
    )
    sphere = trimesh.creation.icosphere(subdivisions=3)
    assert build(sphere, coloured, cutout, cutout.convert("RGB"), SF3D_CAMERA) is None


def test_apply_hybrid_replaces_the_model_and_keeps_it_on_failure(tmp_path: Path) -> None:
    coloured = textured(chair_like(), BROWN)
    coloured.export(tmp_path / "raw.glb")
    info = finish_mesh(tmp_path / "raw.glb", tmp_path / "model.glb", Settings().max_model, False)
    info = info.model_copy(update={"photo_camera": SF3D_CAMERA})
    alpha = Image.fromarray(project(coloured, SF3D_CAMERA, 128).astype(np.uint8) * 255)
    cutout = Image.new("RGBA", (128, 128), BROWN + (0,))
    cutout.putalpha(alpha)
    cutout.save(tmp_path / "photo.png")

    assert (
        apply_hybrid(info, tmp_path, tmp_path / "source.png", None, Settings().max_model) == info
    )  # no shape yet
    turned_and_scaled(chair_like()).export(tmp_path / "shape.glb")
    result = apply_hybrid(info, tmp_path, tmp_path / "source.png", None, Settings().max_model)
    assert result.hybrid is not None and result.texture_match is not None
    assert result.photo_camera == SF3D_CAMERA and result.fidelity is not None
    assert result.fidelity.silhouette_iou > 0.9


@pytest.mark.parametrize("home", ["missing"])
def test_hunyuan_home_must_be_installed(tmp_path: Path, home: str) -> None:
    with pytest.raises(ValueError, match="LOCAL_HUNYUAN_HOME"):
        Settings(hunyuan_home=tmp_path / home)


def test_improve_shape_copies_the_model_and_reports_a_failed_improvement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from fastapi.testclient import TestClient
    from test_backend import photo, terminal
    from test_fidelity_placement import photo_runner

    from app.jobs import improve_runner
    from app.main import create_app
    from app.providers import Provider
    from app.schemas import Failure

    home = tmp_path / "hunyuan"
    provider_python(home).parent.mkdir(parents=True)
    provider_python(home).touch()
    (home / "Hunyuan3D-2").mkdir()
    seen: dict[str, object] = {}

    async def runner(
        provider: Provider, folder: Path, remove: bool, config: Settings, stage: Callable[[str], None]
    ) -> MeshInfo:
        if provider.kind == "improve":
            seen["files"] = sorted(p.name for p in folder.parent.iterdir() if p.is_file())
        return await photo_runner(provider, folder, remove, config, stage)

    config = Settings(data=tmp_path / "data", hunyuan_home=home, community_demo=True)
    with TestClient(create_app(config, runner)) as client:
        job = client.post(
            "/v1/jobs",
            files={"image": ("p.jpg", photo(), "image/jpeg")},
            data={"allow_external_processing": "true"},
        ).json()["job_id"]
        model = terminal(client, job)["model_id"]
        improved = client.post(f"/v1/models/{model}/better-shape")
        assert improved.status_code == 202, improved.text
        assert terminal(client, improved.json()["job_id"])["status"] == "succeeded"
        assert client.post("/v1/models/missing/better-shape").status_code == 404
    assert seen["files"] == ["base.glb", "info.json", "photo.png"]

    async def not_improved(*args: object) -> MeshInfo:
        return MeshInfo.model_validate_json((folder.parent / "info.json").read_text())

    folder = tmp_path / "job" / "0-0"
    folder.mkdir(parents=True)
    for name in ("base.glb", "photo.png"):
        (folder.parent / name).write_bytes(b"x")
    (folder.parent / "info.json").write_text(
        MeshInfo(
            vertices=1, triangles=1, bounds_extent=(1, 1, 1), appearance="baked_texture", byte_size=1
        ).model_dump_json()
    )
    monkeypatch.setattr("app.jobs.refine_shape", not_improved)
    provider = Provider("improve-local", "x", str(home), "improve", True)
    with pytest.raises(Failure) as failure:
        asyncio.run(improve_runner(provider, folder, False, config, lambda _: None))
    assert failure.value.error.code == "SHAPE_NOT_IMPROVED"
