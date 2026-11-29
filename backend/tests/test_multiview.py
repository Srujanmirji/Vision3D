from collections.abc import Callable
from pathlib import Path

import numpy as np
import trimesh
from fastapi.testclient import TestClient
from PIL import Image
from test_backend import colored_box, photo, terminal

from app.config import Settings
from app.main import create_app
from app.mesh import finish_mesh
from app.multiview import FIT_SIZE, VIEWS, OrthoView, texture_from_views
from app.providers import Provider
from app.schemas import MeshInfo

COLOURS = {"front": (200, 40, 40), "left": (40, 160, 40), "back": (40, 40, 200), "right": (220, 200, 40)}


def photos_of(mesh: trimesh.Trimesh, size: int = 256) -> dict[str, Image.Image]:
    """Level orthographic photos of a box whose visible face has each view's colour (a synthetic set)."""
    photos = {}
    for name, azimuth in VIEWS.items():
        view = OrthoView(np.array([azimuth, 0.0, 0.0, np.log(size * 0.6), 0.0, 0.0]), size)
        alpha = Image.fromarray(view.silhouette(mesh).astype(np.uint8) * 255)
        photo = Image.new("RGBA", (size, size), COLOURS[name] + (0,))
        photo.putalpha(alpha)
        photos[name] = photo
    return photos


def test_each_side_is_coloured_from_its_own_photo() -> None:
    box = trimesh.creation.box(extents=(0.8, 0.6, 0.5))
    built = texture_from_views(box.subdivide().subdivide(), photos_of(box))
    assert built is not None
    mesh, report = built
    assert all(fit.outline_iou > 0.95 for fit in report.views)
    assert 0.5 < report.observed_fraction < 1  # top and bottom are not photographed
    texture = np.asarray(mesh.visual.material.baseColorTexture.convert("RGB")).astype(float)  # type: ignore[union-attr]
    uv = np.asarray(mesh.visual.uv)  # type: ignore[union-attr]
    for name, azimuth in VIEWS.items():
        direction = np.array([np.sin(np.radians(azimuth)), 0, np.cos(np.radians(azimuth))])
        faces = np.flatnonzero(mesh.face_normals @ direction > 0.99)
        corners = uv[mesh.faces[faces]].mean(axis=1)
        x = (corners[:, 0] * texture.shape[1]).astype(int)
        y = ((1 - corners[:, 1]) * texture.shape[0]).astype(int)
        assert np.abs(np.median(texture[y, x], axis=0) - COLOURS[name]).max() < 12, name


def test_refuses_a_shape_that_does_not_match_the_front_photo() -> None:
    photos = photos_of(trimesh.creation.box(extents=(1.0, 0.1, 0.1)))
    wrong = trimesh.creation.icosphere(subdivisions=2)
    assert texture_from_views(wrong, {"front": photos["front"], "back": photos["back"]}) is None
    assert FIT_SIZE > 0


def test_views_endpoint_needs_the_install_front_and_one_more_side(tmp_path: Path) -> None:
    seen: dict[str, object] = {}

    async def runner(
        provider: Provider, folder: Path, remove: bool, config: Settings, stage: Callable[[str], None]
    ) -> MeshInfo:
        seen["kind"] = provider.kind
        seen["views"] = sorted(p.name for p in (folder.parent / "views").iterdir())
        colored_box(folder / "raw.glb")
        return finish_mesh(folder / "raw.glb", folder / "model.glb", config.max_model, False)

    files = {"front": ("f.jpg", photo(), "image/jpeg"), "back": ("b.jpg", photo(), "image/jpeg")}
    with TestClient(create_app(Settings(data=tmp_path / "a"), runner)) as client:
        assert client.get("/health").json()["four_view_mode"] is False
        assert client.post("/v1/views", files=files).json()["error"]["code"] == "FOUR_VIEW_UNAVAILABLE"

    home = tmp_path / "hunyuan"
    (home / "venv" / "bin").mkdir(parents=True)
    (home / "venv" / "bin" / "python").touch()
    (home / "Hunyuan3D-2").mkdir()
    with TestClient(create_app(Settings(data=tmp_path / "b", hunyuan_home=home), runner)) as client:
        assert client.get("/health").json()["four_view_mode"] is True
        only_front = client.post("/v1/views", files={"front": files["front"]})
        assert only_front.status_code == 422
        accepted = client.post("/v1/views", files=files)
        assert accepted.status_code == 202, accepted.text
        assert terminal(client, accepted.json()["job_id"])["status"] == "succeeded"
    assert seen == {"kind": "views", "views": ["back.png", "front.png"]}


def test_phone_link_sends_four_photos_to_the_desktop_session(tmp_path: Path) -> None:
    async def runner(
        provider: Provider, folder: Path, remove: bool, config: Settings, stage: Callable[[str], None]
    ) -> MeshInfo:
        colored_box(folder / "raw.glb")
        return finish_mesh(folder / "raw.glb", folder / "model.glb", config.max_model, False)

    home = tmp_path / "hunyuan"
    (home / "venv" / "bin").mkdir(parents=True)
    (home / "venv" / "bin" / "python").touch()
    (home / "Hunyuan3D-2").mkdir()
    origin = "https://vision.example.com"
    config = Settings(data=tmp_path / "data", hunyuan_home=home, public_app=origin)
    files = {view: (f"{view}.jpg", photo(), "image/jpeg") for view in ("front", "left", "back", "right")}
    with TestClient(create_app(config, runner), base_url=origin) as client:
        token = client.post("/v1/captures").json()["token"]
        owner_cookies = dict(client.cookies)
        client.cookies.clear()
        sent = client.post(f"/v1/captures/{token}/views", files=files, headers={"Origin": origin})
        assert sent.status_code == 202, sent.text
        again = client.post(f"/v1/captures/{token}/views", files=files, headers={"Origin": origin})
        assert again.status_code == 409
        client.cookies.update(owner_cookies)
        job = client.get(f"/v1/captures/{token}/job").json()["job_id"]
        assert job and terminal(client, job)["status"] == "succeeded"


def test_better_shape_is_opt_in_per_photo_job(tmp_path: Path) -> None:
    asked: list[bool] = []

    async def runner(
        provider: Provider, folder: Path, remove: bool, config: Settings, stage: Callable[[str], None]
    ) -> MeshInfo:
        asked.append((folder.parent / "better-shape").is_file())
        colored_box(folder / "raw.glb")
        return finish_mesh(folder / "raw.glb", folder / "model.glb", config.max_model, False)

    image = {"image": ("p.jpg", photo(), "image/jpeg")}
    with TestClient(create_app(Settings(data=tmp_path / "a", community_demo=True), runner)) as client:
        refused = client.post(
            "/v1/jobs", files=image, data={"allow_external_processing": "true", "better_shape": "true"}
        )
        assert refused.json()["error"]["code"] == "BETTER_SHAPE_UNAVAILABLE"

    home = tmp_path / "hunyuan"
    (home / "venv" / "bin").mkdir(parents=True)
    (home / "venv" / "bin" / "python").touch()
    (home / "Hunyuan3D-2").mkdir()
    config = Settings(data=tmp_path / "b", hunyuan_home=home, community_demo=True)
    with TestClient(create_app(config, runner)) as client:
        assert client.get("/health").json()["better_shape"] is True
        for wanted in ("false", "true"):
            sent = client.post(
                "/v1/jobs", files=image, data={"allow_external_processing": "true", "better_shape": wanted}
            )
            assert sent.status_code == 202, sent.text
            assert terminal(client, sent.json()["job_id"])["status"] == "succeeded"
    assert asked == [False, True]


def test_four_photos_may_together_exceed_the_single_photo_limit(tmp_path: Path) -> None:
    """Regression: four-photo uploads were held to one photo's size limit, which cut phones off mid-upload."""
    from io import BytesIO

    async def runner(
        provider: Provider, folder: Path, remove: bool, config: Settings, stage: Callable[[str], None]
    ) -> MeshInfo:
        colored_box(folder / "raw.glb")
        return finish_mesh(folder / "raw.glb", folder / "model.glb", config.max_model, False)

    def noisy_jpeg() -> bytes:
        out = BytesIO()
        Image.fromarray(np.random.default_rng(1).integers(0, 255, (420, 420, 3), dtype=np.uint8)).save(
            out, format="JPEG", quality=95
        )
        return out.getvalue()

    data = noisy_jpeg()
    home = tmp_path / "hunyuan"
    (home / "venv" / "bin").mkdir(parents=True)
    (home / "venv" / "bin" / "python").touch()
    (home / "Hunyuan3D-2").mkdir()
    origin = "https://vision.example.com"
    limit = len(data) + 20_000  # one photo fits; four together are well over
    config = Settings(data=tmp_path / "d", hunyuan_home=home, public_app=origin, max_upload=limit)
    files = {view: (f"{view}.jpg", data, "image/jpeg") for view in ("front", "left", "back", "right")}
    with TestClient(create_app(config, runner), base_url=origin) as client:
        assert client.post("/v1/views", files=files, headers={"Origin": origin}).status_code == 202
        token = client.post("/v1/captures").json()["token"]
        client.cookies.clear()
        sent = client.post(f"/v1/captures/{token}/views", files=files, headers={"Origin": origin})
        assert sent.status_code == 202, sent.text
