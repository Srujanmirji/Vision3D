import math
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
import trimesh
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError
from test_backend import colored_box, submit, terminal

from app.config import Settings
from app.fidelity import SF3D_CAMERA, compare, project
from app.jobs import match_photo
from app.main import create_app
from app.mesh import document, finish_mesh, load_mesh
from app.placement import Measurement, Placement, dimensions, matrix, move_camera
from app.providers import Provider
from app.schemas import MeshInfo

QUARTER_TURN_Y = (0.0, math.sin(math.pi / 4), 0.0, math.cos(math.pi / 4))


def box(width: float, height: float, depth: float) -> trimesh.Trimesh:
    return trimesh.creation.box(extents=(width, height, depth))  # type: ignore[no-any-return]


def small_colored_box(path: Path) -> None:
    """A coloured 0.6 x 0.4 x 0.3 box: small enough to sit inside the photo camera's frame like SF3D output."""
    colored_box(path)
    mesh = trimesh.load(path, force="mesh")
    mesh.apply_scale((0.6, 0.4, 0.3))  # type: ignore[no-untyped-call]
    mesh.export(path)  # type: ignore[no-untyped-call]


def photo_of(mesh: trimesh.Trimesh, size: int = 512) -> Image.Image:
    """A framed cutout whose alpha is exactly what the photo camera sees."""
    alpha = Image.fromarray(project(mesh, SF3D_CAMERA, size).astype(np.uint8) * 255)
    cutout = Image.new("RGBA", (size, size), (180, 60, 40, 0))
    cutout.putalpha(alpha)
    return cutout


def test_matching_model_scores_clean_and_unflagged() -> None:
    shoe_like = box(0.6, 0.4, 0.3)
    result = compare(shoe_like, photo_of(shoe_like).getchannel("A"))
    assert result.silhouette_iou > 0.97
    assert abs(result.width_ratio - 1) < 0.02 and abs(result.height_ratio - 1) < 0.02
    assert result.depth_to_width == pytest.approx(0.5)
    assert result.flags == [] and result.advice == []


def test_flat_or_stretched_models_are_flagged_with_advice() -> None:
    photographed = box(0.6, 0.4, 0.3)
    stretched = box(0.6, 0.6, 0.03)
    result = compare(stretched, photo_of(photographed).getchannel("A"))
    assert set(result.flags) == {"silhouette_mismatch", "proportions_changed", "possibly_too_shallow"}
    assert len(result.advice) == 3 and any("side photo" in line for line in result.advice)


def test_comparison_needs_a_square_framed_photo() -> None:
    with pytest.raises(ValueError):
        compare(box(1, 1, 1), Image.new("L", (40, 20), 255))


def test_measured_height_scales_uniformly_and_floor_rests_at_zero() -> None:
    vertices = box(0.6, 0.4, 0.3).vertices + (0.2, 0.1, 0.0)
    placement = Placement(on_floor=True, measurements=[Measurement(axis="height", meters=0.12)])
    moved = trimesh.transform_points(vertices, matrix(placement, vertices))
    assert moved[:, 1].min() == pytest.approx(0) and moved[:, 1].max() == pytest.approx(0.12)
    assert dimensions(placement, vertices) == pytest.approx((0.18, 0.12, 0.09))
    assert moved[:, 0].mean() == pytest.approx(0) and moved[:, 2].mean() == pytest.approx(0)


def test_stretch_matches_each_measured_side_and_estimates_the_rest() -> None:
    vertices = box(0.6, 0.4, 0.3).vertices
    measured = [Measurement(axis="width", meters=0.9), Measurement(axis="height", meters=0.4)]
    placement = Placement(measurements=measured, stretch=True, unit="in")
    width, height, depth = dimensions(placement, vertices)
    assert (width, height) == pytest.approx((0.9, 0.4))
    # Unmeasured depth takes the geometric mean of the measured factors (1.5 and 1.0).
    assert depth == pytest.approx(0.3 * (1.5 * 1.0) ** 0.5)
    assert placement.measured_axes == ["width", "height"] and not placement.is_identity
    with pytest.raises(ValidationError):
        Placement(measurements=measured)
    with pytest.raises(ValidationError):
        Placement(measurements=[measured[0], measured[0]], stretch=True)
    legacy = Placement.model_validate({"measurement": {"axis": "depth", "meters": 0.5}})
    assert legacy.measured_axes == ["depth"]


def test_set_front_quarter_turn_swaps_width_and_depth_and_moves_photo_camera() -> None:
    vertices = box(0.6, 0.4, 0.3).vertices
    placement = Placement(rotation=QUARTER_TURN_Y)
    assert dimensions(placement, vertices) == pytest.approx((0.3, 0.4, 0.6))
    camera = move_camera(SF3D_CAMERA, matrix(placement, vertices))
    assert camera.position == pytest.approx((-1.6, 0.0, 0.0), abs=1e-9)
    assert camera.up == pytest.approx((0.0, 1.0, 0.0)) and camera.fov_deg == 40.0


def test_placement_rejects_non_unit_rotation_and_impossible_sizes() -> None:
    with pytest.raises(ValidationError):
        Placement(rotation=(0.0, 0.0, 0.0, 2.0))
    with pytest.raises(ValidationError):
        Measurement(axis="height", meters=0)
    assert Placement(rotation=(0.0, 0.0, 0.0, 1.0004)).rotation[3] == pytest.approx(1.0)


def test_compare_with_photo_keeps_framed_cutouts_and_drops_plain_photos(tmp_path: Path) -> None:
    model = tmp_path / "model.glb"
    small_colored_box(tmp_path / "raw.glb")
    info = finish_mesh(tmp_path / "raw.glb", model, 10_000_000, False)
    framed = tmp_path / "photo.png"
    photo_of(load_mesh(model)).save(framed)
    kept = match_photo(info, model, framed, tmp_path / "source.png", None)
    # The box already rests on its bottom; the pose turns its photographed side (-Z) to face +Z.
    assert kept.photo_camera and kept.photo_camera.position == pytest.approx((0.0, 0.0, 1.6), abs=1e-9)
    assert kept.fidelity and kept.fidelity.silhouette_iou > 0.97
    Image.new("RGB", (64, 32)).save(framed)
    assert match_photo(info, model, framed, tmp_path / "source.png", None).photo_camera is None
    assert not framed.exists()


def test_match_photo_flags_a_flat_result_and_does_not_repose_it(tmp_path: Path) -> None:
    raw, model = tmp_path / "raw.glb", tmp_path / "model.glb"
    colored_box(raw)
    sheet = trimesh.load(raw, force="mesh")
    sheet.apply_scale((0.6, 0.6, 0.02))  # type: ignore[no-untyped-call]
    sheet.export(raw)  # type: ignore[no-untyped-call]
    info = finish_mesh(raw, model, 10_000_000, False)
    photo_of(load_mesh(model)).save(tmp_path / "photo.png")
    result = match_photo(info, model, tmp_path / "photo.png", tmp_path / "source.png", None)
    assert result.photo_camera == SF3D_CAMERA
    assert result.fidelity and "flat_reconstruction" in result.fidelity.flags


def test_match_photo_keeps_the_model_when_an_enhancement_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError("pose failed")

    monkeypatch.setattr("app.jobs.canonical_pose", broken)
    monkeypatch.setattr("app.jobs.refine", broken)
    model = tmp_path / "model.glb"
    small_colored_box(tmp_path / "raw.glb")
    info = finish_mesh(tmp_path / "raw.glb", model, 10_000_000, False)
    photo_of(load_mesh(model)).save(tmp_path / "photo.png")
    result = match_photo(info, model, tmp_path / "photo.png", tmp_path / "source.png", None)
    assert result.photo_camera == SF3D_CAMERA and result.fidelity and result.texture_match is None
    assert load_mesh(model).vertices.shape[0] > 0


async def photo_runner(
    provider: Provider, folder: Path, remove: bool, config: Settings, stage: Callable[[str], None]
) -> MeshInfo:
    small_colored_box(folder / "raw.glb")
    info = finish_mesh(folder / "raw.glb", folder / "model.glb", config.max_model, False)
    photo_of(load_mesh(folder / "model.glb")).save(folder / "photo.png")
    return match_photo(info, folder / "model.glb", folder / "photo.png", folder / "source.png", None)


def test_saved_placement_reaches_viewer_download_and_ar_share(tmp_path: Path) -> None:
    origin = "https://vision.example.com"
    config = Settings(data=tmp_path, community_demo=True, public_app=origin)
    with TestClient(create_app(config, photo_runner), base_url=origin) as client:
        model = client.get(f"/v1/models/{terminal(client, submit(client))['model_id']}").json()
        key = model["id"]
        assert model["photo_camera"]["position"] == pytest.approx([0.0, 0.0, 1.6], abs=1e-9)
        assert model["fidelity"]["flags"] == [] and model["measured_dimensions_m"] is None
        assert client.get(f"/v1/models/{key}/photo").headers["content-type"] == "image/png"
        original = client.get(f"/v1/models/{key}/glb").content

        body = {"rotation": list(QUARTER_TURN_Y), "on_floor": True, "measurement": {"axis": "height", "meters": 0.25}}
        placed = client.put(f"/v1/models/{key}/placement", json=body)
        assert placed.status_code == 200, placed.text
        assert placed.json()["measured_dimensions_m"] == pytest.approx([0.1875, 0.25, 0.375])
        assert placed.json()["photo_camera"]["position"] == pytest.approx([1.0, 0.125, 0.0], abs=1e-6)
        assert client.get(f"/v1/models/{key}").json()["placement"]["on_floor"] is True

        share = client.post(f"/v1/models/{key}/share").json()["token"]
        for url in (f"/v1/models/{key}/glb", f"/v1/models/{key}/glb?download=true", f"/v1/share/{share}/glb"):
            served = tmp_path / "served.glb"
            served.write_bytes(client.get(url).content)
            document(served, config.max_model)
            bounds = load_mesh(served).bounds
            assert bounds[0][1] == pytest.approx(0) and bounds[1][1] == pytest.approx(0.25)

        # Owner sees live links by id only; a visitor without the owner's cookies gets the read-only view.
        links = client.get(f"/v1/models/{key}/shares").json()
        assert len(links) == 1 and share not in str(links)
        owner_cookies = dict(client.cookies)
        client.cookies.clear()
        public = client.get(f"/v1/share/{share}").json()
        assert public["measured_axes"] == ["height"] and public["unit"] == "cm"
        assert public["measured_dimensions_m"] == pytest.approx([0.1875, 0.25, 0.375])
        assert client.get(f"/v1/models/{key}").status_code in (401, 403, 404)
        assert client.get(f"/v1/models/{key}/shares").status_code in (401, 403, 404)
        client.cookies.update(owner_cookies)
        assert client.delete(f"/v1/models/{key}/shares/{'0' * 16}").status_code == 404
        assert client.delete(f"/v1/models/{key}/shares/{links[0]['share_id']}").status_code == 204
        assert client.get(f"/v1/share/{share}").status_code == 404

        reset = client.put(f"/v1/models/{key}/placement", json={})
        assert reset.json()["placement"]["on_floor"] is False
        assert client.get(f"/v1/models/{key}/glb").content == original
        assert client.put(f"/v1/models/{key}/placement", json={"rotation": [0, 0, 0, 3]}).status_code == 422
        foreign = client.put(f"/v1/models/{key}/placement", json={}, headers={"Origin": "https://evil.example"})
        assert foreign.status_code == 403

        client.put(f"/v1/models/{key}/placement", json=body)
        assert client.delete(f"/v1/models/{key}").status_code == 204
        assert not list((tmp_path / "models").iterdir())
        client.cookies.clear()
        assert client.put(f"/v1/models/{key}/placement", json={}).status_code == 404
        assert client.get(f"/v1/models/{key}/photo").status_code == 404
