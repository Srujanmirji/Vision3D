import shutil
from collections.abc import Callable
from pathlib import Path

import numpy as np
import trimesh
from fastapi.testclient import TestClient
from PIL import Image
from test_backend import colored_box, photo, terminal

from app.config import Settings
from app.main import create_app
from app.mesh import finish_mesh, load_mesh
from app.multiview import (
    DETAIL_VIEWS,
    FIT_SIZE,
    VIEWS,
    FittedPhoto,
    MultiviewReport,
    OrthoView,
    ViewFit,
    fit_view,
    refine_azimuths,
    texture_from_views,
)
from app.providers import Provider
from app.retexture import triangle_coordinates
from app.schemas import MeshInfo
from app.texture import to_lab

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


def labelled_cylinder_photo(azimuth: float, gain: float = 1.0) -> Image.Image:
    """Analytic orthographic projection of a unit cylinder with a nonrepeating wrap."""
    size = FIT_SIZE
    rows, cols = np.mgrid[:size, :size]
    x = (cols + 0.5 - size / 2) / 110
    y = (size / 2 - rows - 0.5) / 110
    angle = (np.arcsin(np.clip(x / 0.42, -1, 1)) + np.radians(azimuth)) % (2 * np.pi)
    stripes = np.digitize(angle, [0.18, 0.65, 1.05, 1.86, 2.42, 3.0, 3.19, 3.8, 4.41, 4.9, 5.54, 6.08])
    palette = np.array([
        [186, 49, 62], [230, 171, 61], [50, 169, 175], [64, 49, 150], [220, 166, 161],
        [46, 89, 134], [134, 179, 60], [225, 96, 53], [141, 72, 146], [41, 130, 86],
        [200, 165, 75], [119, 83, 100], [213, 139, 116],
    ])
    rgb = palette[stripes].astype(float)
    # A broken horizontal band introduces visual structure across the label height.
    rgb[(y > 0.18) & (y < 0.26) & (stripes % 2 == 0)] *= 0.64
    alpha = ((np.abs(x) <= 0.42) & (np.abs(y) <= 0.5)) * 255
    return Image.fromarray(np.dstack((np.clip(rgb * gain, 0, 255), alpha)).astype(np.uint8))


def test_labelled_cylinder_recovers_non_quarter_angles_and_reduces_ghosting() -> None:
    cylinder = trimesh.creation.cylinder(radius=0.42, height=1.0, sections=128)
    cylinder.apply_transform(np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]]))
    angles = (0, 80, 170, 250)
    photos = []
    for name, angle, gain in zip(VIEWS, angles, (1.0, 0.92, 1.04, 0.97), strict=True):
        image = labelled_cylinder_photo(angle, gain)
        params, iou = fit_view(cylinder, np.asarray(image.getchannel("A")) > 127, VIEWS[name])
        assert iou > 0.95
        photos.append(FittedPhoto(name, params, image))
    scores = refine_azimuths(cylinder, photos)
    assert set(scores) == {"left", "back", "right"}
    for fitted, angle in zip(photos, angles, strict=True):
        assert abs(fitted.params[0] - angle) <= 5, (fitted.name, fitted.params[0])
        if fitted.name != "front":
            assert fitted.refined_outline_iou is not None and fitted.refined_outline_iou > 0.95
    assert all(after < before * 0.65 for before, after in scores.values()), scores


def test_alignment_keeps_outline_fit_when_overlap_has_no_colour_detail() -> None:
    cylinder = trimesh.creation.cylinder(radius=0.42, height=1.0, sections=64)
    cylinder.apply_transform(np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]]))
    photos = []
    for name in ("front", "left"):
        image = Image.new("RGBA", (FIT_SIZE, FIT_SIZE), (132, 106, 82, 255))
        image.putalpha(labelled_cylinder_photo(VIEWS[name]).getchannel("A"))
        photos.append(FittedPhoto(name, np.array([VIEWS[name], 0, 0, np.log(110), 0, 0]), image))
    assert refine_azimuths(cylinder, photos) == {}
    assert photos[1].params[0] == 90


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


def test_unseen_bottom_uses_unshadowed_bottle_colour() -> None:
    bottle = trimesh.creation.cylinder(radius=0.42, height=1.0, sections=64)
    bottle.apply_transform(np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]]))
    dominant = (180, 125, 70)
    pixels = np.empty((FIT_SIZE, FIT_SIZE, 4), dtype=np.uint8)
    pixels[..., :3] = dominant
    pixels[139:, :, :3] = (14, 9, 5)
    pixels[..., 3] = np.asarray(labelled_cylinder_photo(0).getchannel("A"))
    photo = Image.fromarray(pixels)
    built = texture_from_views(bottle, {"front": photo, "back": photo})
    assert built is not None
    mesh, report = built
    assert 0.5 < report.observed_fraction < 1
    texture = np.asarray(mesh.visual.material.baseColorTexture.convert("RGB"))  # type: ignore[union-attr]
    uv = np.asarray(mesh.visual.uv)  # type: ignore[union-attr]
    bottom = uv[mesh.faces[mesh.face_normals[:, 1] < -0.99]]
    samples = np.array([[1/3, 1/3, 1/3], [0.7, 0.15, 0.15], [0.15, 0.7, 0.15], [0.15, 0.15, 0.7]])
    coordinates = (samples @ bottom).reshape(-1, 2)
    x = (coordinates[:, 0] * texture.shape[1]).astype(int)
    y = ((1 - coordinates[:, 1]) * texture.shape[0]).astype(int)
    bottom_lightness = to_lab(texture[y, x] / 255)[:, 0]
    dominant_lightness = to_lab(np.array([dominant]) / 255)[0, 0]
    assert bottom_lightness.size == 256
    assert (dominant_lightness - bottom_lightness).max() < 12


def test_optional_top_and_bottom_colour_existing_surfaces() -> None:
    shape = trimesh.creation.box(extents=(0.85, 0.6, 0.5)).subdivide().subdivide()
    base_photos = photos_of(shape)
    colours = {"top": (50, 185, 160), "bottom": (140, 60, 165)}
    detail_photos = {}
    for name, (azimuth, elevation) in DETAIL_VIEWS.items():
        view = OrthoView(np.array([azimuth, elevation, 0.0, np.log(155), 0.0, 0.0]), 256)
        photo = Image.new("RGBA", (256, 256), colours[name] + (0,))
        photo.putalpha(Image.fromarray(view.silhouette(shape).astype(np.uint8) * 255))
        detail_photos[name] = photo
    baseline = texture_from_views(shape, base_photos)
    revised = texture_from_views(shape, {**base_photos, **detail_photos})
    assert baseline is not None and revised is not None
    before, old_report = baseline
    after, new_report = revised
    np.testing.assert_array_equal(before.faces, after.faces)
    np.testing.assert_array_equal(before.vertices, after.vertices)
    assert new_report.observed_fraction > old_report.observed_fraction + 0.15
    for fit in new_report.views[-2:]:
        assert fit.used_for_texture and fit.outline_iou > 0.95 and fit.azimuth_offset_deg is None
    for name, direction in (("top", 1), ("bottom", -1)):
        errors = []
        for mesh in (before, after):
            atlas = np.asarray(mesh.visual.material.baseColorTexture.convert("RGB"))  # type: ignore[union-attr]
            uv = np.asarray(mesh.visual.uv)  # type: ignore[union-attr]
            corners = uv[mesh.faces[mesh.face_normals[:, 1] * direction > 0.99]].mean(axis=1)
            x = (corners[:, 0] * atlas.shape[1]).astype(int)
            y = ((1 - corners[:, 1]) * atlas.shape[0]).astype(int)
            expected = to_lab(np.array([colours[name]]) / 255)
            errors.append(float(np.linalg.norm(to_lab(atlas[y, x] / 255) - expected, axis=1).mean()))
        assert errors[0] > 20 and errors[1] < 1, (name, errors)


def test_bottom_photo_with_good_outline_cannot_stain_the_side_bevel() -> None:
    section = np.array([[0, -0.5], [0.30, -0.5], [0.42, -0.32], [0.42, 0.30], [0.36, 0.50], [0, 0.50]])
    bottle = trimesh.creation.revolve(section, sections=64)
    bottle.apply_transform(np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]]))
    side_colour = (180, 125, 70)
    bottom_colour = (220, 38, 111)

    def reference(azimuth: float, elevation: float, colour: tuple[int, int, int]) -> Image.Image:
        view = OrthoView(np.array([azimuth, elevation, 0.0, np.log(130), 0.0, 0.0]), FIT_SIZE)
        image = Image.new("RGBA", (FIT_SIZE, FIT_SIZE), (*colour, 255))
        image.putalpha(Image.fromarray(view.silhouette(bottle).astype(np.uint8) * 255))
        return image

    sides = {name: reference(azimuth, 0, side_colour) for name, azimuth in VIEWS.items()}
    built = texture_from_views(bottle, {**sides, "bottom": reference(*DETAIL_VIEWS["bottom"], bottom_colour)})
    assert built is not None
    mesh, report = built
    assert report.views[-1].outline_iou == 1.0 and report.views[-1].used_for_texture
    y_facing = mesh.face_normals[:, 1]
    uv = np.asarray(mesh.visual.uv)  # type: ignore[union-attr]
    atlas = np.asarray(mesh.visual.material.baseColorTexture.convert("RGB"))  # type: ignore[union-attr]
    for faces, expected, sample_count in (
        ((y_facing < -0.30) & (y_facing > -0.90), side_colour, 128),
        (y_facing < -0.99, bottom_colour, 64),
    ):
        samples = uv[mesh.faces[faces]].mean(axis=1)
        x = (samples[:, 0] * atlas.shape[1]).astype(int)
        y = ((1 - samples[:, 1]) * atlas.shape[0]).astype(int)
        assert len(samples) == sample_count
        distance = np.linalg.norm(to_lab(atlas[y, x] / 255) - to_lab(np.array([expected]) / 255), axis=1)
        assert distance.max() < 1, distance.max()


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
        assert client.get("/health").json()["surface_detail_views"] is False
        assert client.post("/v1/views", files=files).json()["error"]["code"] == "FOUR_VIEW_UNAVAILABLE"

    home = tmp_path / "hunyuan"
    (home / "venv" / "bin").mkdir(parents=True)
    (home / "venv" / "bin" / "python").touch()
    (home / "Hunyuan3D-2").mkdir()
    with TestClient(create_app(Settings(data=tmp_path / "b", hunyuan_home=home), runner)) as client:
        assert client.get("/health").json()["four_view_mode"] is True
        assert client.get("/health").json()["surface_detail_views"] is True
        only_front = client.post("/v1/views", files={"front": files["front"]})
        assert only_front.status_code == 422
        top = ("top.jpg", photo(), "image/jpeg")
        assert client.post("/v1/views", files={"front": files["front"], "top": top}).status_code == 422
        accepted = client.post("/v1/views", files={**files, "top": top})
        assert accepted.status_code == 202, accepted.text
        assert terminal(client, accepted.json()["job_id"])["status"] == "succeeded"
    assert seen == {"kind": "views", "views": ["back.png", "front.png", "top.png"]}


def test_texture_preview_is_private_until_saved(tmp_path: Path) -> None:
    async def runner(
        provider: Provider, folder: Path, remove: bool, config: Settings, stage: Callable[[str], None],
    ) -> MeshInfo:
        report = MultiviewReport(observed_fraction=1, views=[ViewFit(view="front", outline_iou=1)])
        if provider.kind == "retexture":
            assert (folder.parent / "views/top.png").is_file()
            shutil.copyfile(folder.parent / "base.glb", folder / "model.glb")
            mesh = load_mesh(folder / "model.glb")
            return MeshInfo(
                triangles=len(mesh.faces), vertices=len(mesh.vertices), appearance="native_texture",
                bounds_extent=(1, 1, 1), byte_size=(folder / "model.glb").stat().st_size, multiview=report,
            )
        colored_box(folder / "raw.glb")
        return finish_mesh(folder / "raw.glb", folder / "model.glb", config.max_model, False).model_copy(
            update={"multiview": report},
        )

    home = tmp_path / "hunyuan"
    (home / "venv/bin").mkdir(parents=True)
    (home / "venv/bin/python").touch()
    (home / "Hunyuan3D-2").mkdir()
    config = Settings(data=tmp_path / "data", hunyuan_home=home)
    uploads = {view: (f"{view}.jpg", photo(), "image/jpeg") for view in ("front", "back", "top")}
    with TestClient(create_app(config, runner)) as client:
        source = client.post("/v1/views", files=uploads).json()["job_id"]
        original = terminal(client, source)["model_id"]
        original_glb = client.get(f"/v1/models/{original}/glb").content
        endpoint = f"/v1/models/{original}/texture/views"
        assert client.post(endpoint, files={"front": uploads["front"]}).status_code == 422
        draft = client.post(endpoint, files=uploads).json()["job_id"]
        completed = terminal(client, draft)
        assert completed["status"] == "succeeded" and completed["model_id"] is None
        preview = f"/v1/jobs/{draft}/texture"
        assert [m["id"] for m in client.get("/v1/models").json()["models"]] == [original]
        assert client.get(f"/v1/models/{draft}/glb").status_code == 404
        assert client.get(f"{preview}/glb").content == original_glb
        owner_cookie = dict(client.cookies)
        client.cookies.clear()
        assert client.get(f"{preview}/glb").status_code == 404
        assert client.post(f"{preview}/save").status_code == 404
        client.cookies.update(owner_cookie)
    with TestClient(create_app(config, runner), cookies=owner_cookie) as client:
        assert client.get(f"{preview}/glb").status_code == 200
        assert client.post(f"{preview}/save").json()["id"] == draft
        assert client.post(f"{preview}/save").json()["id"] == draft
        assert client.get(f"{preview}/glb").status_code == 404
        assert client.get(f"/v1/models/{original}/glb").content == original_glb
        assert client.get(f"/v1/models/{draft}/glb").content == original_glb
        another = client.post(endpoint, files=uploads).json()["job_id"]
        assert terminal(client, another)["status"] == "succeeded"
        assert client.delete(f"/v1/jobs/{another}/texture").status_code == 204
        assert client.post(f"/v1/jobs/{another}/texture/save").status_code == 404


def test_exact_triangle_comparison_is_independent_of_export_order() -> None:
    mesh = trimesh.creation.box()
    reordered = trimesh.Trimesh(mesh.vertices, np.roll(mesh.faces[::-1], 1, axis=1), process=False)
    flipped = trimesh.Trimesh(mesh.vertices, mesh.faces[:, ::-1], process=False)
    assert np.array_equal(triangle_coordinates(mesh), triangle_coordinates(reordered))
    assert not np.array_equal(triangle_coordinates(mesh), triangle_coordinates(flipped))


def test_phone_link_sends_six_photos_to_the_desktop_session(tmp_path: Path) -> None:
    async def runner(
        provider: Provider, folder: Path, remove: bool, config: Settings, stage: Callable[[str], None]
    ) -> MeshInfo:
        assert {p.name for p in (folder.parent / "views").iterdir()} == {f"{name}.png" for name in files}
        colored_box(folder / "raw.glb")
        return finish_mesh(folder / "raw.glb", folder / "model.glb", config.max_model, False)

    home = tmp_path / "hunyuan"
    (home / "venv" / "bin").mkdir(parents=True)
    (home / "venv" / "bin" / "python").touch()
    (home / "Hunyuan3D-2").mkdir()
    origin = "https://vision.example.com"
    config = Settings(data=tmp_path / "data", hunyuan_home=home, public_app=origin)
    files = {view: (f"{view}.jpg", photo(), "image/jpeg") for view in (*VIEWS, *DETAIL_VIEWS)}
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


def test_six_photo_uploads_respect_the_multiview_body_limit(tmp_path: Path) -> None:
    """Desktop and phone accept six photos even when they exceed the old four-photo body cap."""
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
    limit = len(data) + 20_000
    config = Settings(data=tmp_path / "d", hunyuan_home=home, public_app=origin, max_upload=limit)
    files = {view: (f"{view}.jpg", data, "image/jpeg") for view in (*VIEWS, *DETAIL_VIEWS)}
    assert len(files) * len(data) > 4 * limit + 64 * 1024
    with TestClient(create_app(config, runner), base_url=origin) as client:
        assert client.post("/v1/views", files=files, headers={"Origin": origin}).status_code == 202
        token = client.post("/v1/captures").json()["token"]
        client.cookies.clear()
        sent = client.post(f"/v1/captures/{token}/views", files=files, headers={"Origin": origin})
        assert sent.status_code == 202, sent.text
