"""Tests for Groups 1, 2 & 3 backend additions: exports, LOD, rename/tags, pins, PBR presets,
Round/Box back photo + custom depth, specular de-lighting, and enclosed-hole cleanup."""

import json
import struct
import zipfile
from io import BytesIO
from pathlib import Path

import numpy as np
import trimesh
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.box import build_box_object
from app.config import Settings, provider_python
from app.delight import delight_pil
from app.images import clear_enclosed_holes
from app.lathe import build_round_object
from app.main import create_app
from app.mesh import document, finish_mesh, load_mesh
from app.providers import Provider
from app.schemas import MeshInfo


def _make_textured_sphere_glb(path: Path) -> None:
    sphere = trimesh.creation.uv_sphere(count=(32, 32))
    angles = np.arctan2(sphere.vertices[:, 0], sphere.vertices[:, 2])
    u = (angles + np.pi) / (2 * np.pi)
    v = (sphere.vertices[:, 1] - sphere.vertices[:, 1].min()) / np.ptp(sphere.vertices[:, 1])
    uv = np.stack([u, v], axis=-1)
    tex = np.zeros((128, 128, 3), dtype=np.uint8)
    tex[:, :64] = [210, 90, 45]
    tex[:, 64:] = [40, 130, 190]
    material = trimesh.visual.material.PBRMaterial(  # type: ignore[no-untyped-call]
        baseColorTexture=Image.fromarray(tex),
        metallicFactor=0.0,
        roughnessFactor=0.8,
    )
    mesh = trimesh.Trimesh(
        vertices=sphere.vertices,
        faces=sphere.faces,
        visual=trimesh.visual.TextureVisuals(uv=uv, material=material),  # type: ignore[no-untyped-call]
        process=False,
    )
    mesh.export(path, file_type="glb", include_normals=True)


def _png_bytes(image: Image.Image) -> bytes:
    buf = BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _test_settings(tmp_path: Path) -> Settings:
    sf3d_home = tmp_path / "sf3d"
    provider_python(sf3d_home).parent.mkdir(parents=True)
    provider_python(sf3d_home).write_text("")
    (sf3d_home / "stable-fast-3d").mkdir()
    local_home = tmp_path / "local"
    provider_python(local_home).parent.mkdir(parents=True)
    provider_python(local_home).write_text("")
    (local_home / "TripoSR").mkdir()
    return Settings(
        data=tmp_path / "data",
        public_app="https://vision3d.example.com",
        api_base="https://vision3d.example.com/api",
        sf3d_home=sf3d_home,
        local_home=local_home,
        uploads_per_minute=30,
    )


def test_exports_lod_rename_tags_annotations_and_pbr_presets(tmp_path: Path) -> None:
    settings = _test_settings(tmp_path)

    async def fake_runner(
        provider: Provider,
        folder: Path,
        remove: bool,
        config: Settings,
        stage: object,
    ) -> MeshInfo:
        raw = folder / "raw.glb"
        _make_textured_sphere_glb(raw)
        return finish_mesh(raw, folder / "model.glb", config.max_model, allow_shape=False)

    app = create_app(settings, runner=fake_runner)
    photo = _png_bytes(Image.new("RGB", (96, 96), (200, 110, 60)))

    with TestClient(app, base_url="https://vision3d.example.com") as client:
        created = client.post(
            "/v1/jobs",
            files={"image": ("item.png", photo, "image/png")},
            data={"delight": "true"},
            headers={"Origin": "https://vision3d.example.com"},
        )
        assert created.status_code == 202
        job_id = created.json()["job_id"]
        job = client.get(f"/v1/jobs/{job_id}").json()
        assert job["status"] == "succeeded"
        model_id = job["model_id"]

        # Rename & tag model
        patched = client.patch(
            f"/v1/models/{model_id}",
            json={"name": "  Copper Espresso Can  ", "tags": ["Kitchen", "packaging", "kitchen"]},
            headers={"Origin": "https://vision3d.example.com"},
        )
        assert patched.status_code == 200
        body = patched.json()
        assert body["name"] == "Copper Espresso Can"
        assert body["tags"] == ["kitchen", "packaging"]

        # Save 3D annotation pins and verify they appear on SharedAsset
        pinned = client.put(
            f"/v1/models/{model_id}/annotations",
            json={
                "annotations": [
                    {
                        "id": "pin-1",
                        "position": [0.0, 0.5, 0.5],
                        "normal": [0.0, 0.707, 0.707],
                        "label": "  Embossed Valve Seam  ",
                    }
                ]
            },
            headers={"Origin": "https://vision3d.example.com"},
        )
        assert pinned.status_code == 200
        assert pinned.json()["annotations"][0]["label"] == "Embossed Valve Seam"

        share = client.post(
            f"/v1/models/{model_id}/share",
            headers={"Origin": "https://vision3d.example.com"},
        ).json()
        shared = client.get(f"/v1/share/{share['token']}").json()
        assert len(shared["annotations"]) == 1
        assert shared["annotations"][0]["label"] == "Embossed Valve Seam"

        # Save PBR material preset + real height measurement (0.12 m = 120 mm)
        placed = client.put(
            f"/v1/models/{model_id}/placement",
            json={
                "rotation": [0.0, 0.0, 0.0, 1.0],
                "on_floor": True,
                "measurements": [{"axis": "height", "meters": 0.12}],
                "stretch": False,
                "unit": "mm",
                "material": "metal",
            },
            headers={"Origin": "https://vision3d.example.com"},
        )
        assert placed.status_code == 200
        assert placed.json()["placement"]["material"] == "metal"

        # Verify served GLB embeds the metallic PBR preset
        served_glb = client.get(f"/v1/models/{model_id}/glb").content
        json_len = struct.unpack_from("<I", served_glb, 12)[0]
        gltf_json = json.loads(served_glb[20 : 20 + json_len])
        pbr = gltf_json["materials"][0]["pbrMetallicRoughness"]
        assert abs(pbr["metallicFactor"] - 0.85) < 1e-4
        assert abs(pbr["roughnessFactor"] - 0.24) < 1e-4

        # Export STL -> scaled from 0.12 m to 120 mm and watertight
        stl_res = client.get(f"/v1/models/{model_id}/export?format=stl")
        assert stl_res.status_code == 200
        assert stl_res.headers["X-Vision3D-Watertight"] == "true"
        stl_mesh = trimesh.load(BytesIO(stl_res.content), file_type="stl")
        assert abs(float(stl_mesh.extents[1]) - 120.0) < 1.5

        # Export OBJ + MTL + texture ZIP
        obj_res = client.get(f"/v1/models/{model_id}/export?format=obj")
        assert obj_res.status_code == 200
        with zipfile.ZipFile(BytesIO(obj_res.content)) as zf:
            names = set(zf.namelist())
            assert "copper-espresso-can.obj" in names
            assert "copper-espresso-can.mtl" in names
            assert "copper-espresso-can.png" in names
            obj_text = zf.read("copper-espresso-can.obj").decode()
            assert "mtllib copper-espresso-can.mtl" in obj_text
            assert "vt " in obj_text

        # Export LOD decimated GLB (target 600 triangles from ~1984 sphere triangles)
        lod_res = client.get(f"/v1/models/{model_id}/export?format=glb&triangles=600")
        assert lod_res.status_code == 200
        lod_path = tmp_path / "lod.glb"
        lod_path.write_bytes(lod_res.content)
        document(lod_path, settings.max_model)
        lod_mesh = load_mesh(lod_path)
        assert len(lod_mesh.faces) <= 650


def test_round_and_box_back_photo_and_custom_depth(tmp_path: Path) -> None:
    front = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    draw_f = ImageDraw.Draw(front)
    draw_f.rectangle((68, 28, 188, 228), fill=(220, 40, 40, 255))

    # Asymmetric back image: left half green, right half blue
    back = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    draw_b = ImageDraw.Draw(back)
    draw_b.rectangle((68, 28, 128, 228), fill=(30, 200, 60, 255))
    draw_b.rectangle((128, 28, 188, 228), fill=(40, 70, 230, 255))

    front_path = tmp_path / "front.png"
    back_path = tmp_path / "back.png"
    front.save(front_path)
    back.save(back_path)

    # Box mode with custom depth_ratio=0.8 and back photo
    box_glb = tmp_path / "box.glb"
    build_box_object(front_path, box_glb, back_cutout=back_path, depth_ratio=0.8, delight=True)
    box_mesh = load_mesh(box_glb)
    w, h, d = box_mesh.extents
    assert abs((d / w) - 0.8) < 0.03
    assert h > 0.9

    # Round mode with back photo: verify un-mirrored orientation on back hemisphere
    round_glb = tmp_path / "round.glb"
    build_round_object(front_path, round_glb, back_cutout=back_path, delight=True)
    scene = trimesh.load_scene(round_glb, file_type="glb", process=False)
    round_mesh = scene.to_mesh()
    tex = np.asarray(round_mesh.visual.material.baseColorTexture.convert("RGB"))
    # Front (theta=0 -> u=0.5) should be red
    mid_y = tex.shape[0] // 2
    front_px = tex[mid_y, tex.shape[1] // 2]
    assert front_px[0] > 180 and front_px[1] < 80
    # Back-right when viewed from behind corresponds to x < 0 (theta in (-pi, -pi/2), u near 0.05 -> blue)
    # and back-left when viewed from behind corresponds to x > 0 (theta in (pi/2, pi), u near 0.95 -> green)
    back_right_px = tex[mid_y, int(tex.shape[1] * 0.05)]
    back_left_px = tex[mid_y, int(tex.shape[1] * 0.95)]
    assert back_right_px[2] > 170 and back_right_px[1] < 110  # blue on right side of back view
    assert back_left_px[1] > 150 and back_left_px[2] < 110  # green on left side of back view


def test_delight_suppresses_specular_glare_while_keeping_base_colour() -> None:
    # Glossy crimson surface with a bright desaturated white glare spot in the centre
    img = np.full((128, 128, 3), [185, 32, 38], dtype=np.uint8)
    yy, xx = np.ogrid[:128, :128]
    glare = ((xx - 64) ** 2 + (yy - 64) ** 2) <= 10**2
    img[glare] = [250, 246, 246]
    cleaned = np.asarray(delight_pil(Image.fromarray(img, mode="RGB")))
    centre_after = cleaned[64, 64]
    # Specular white peak is pulled down and restores red chromaticity
    assert centre_after[0] > centre_after[1] + 60
    assert centre_after[1] < 150
    # Un-glared border stays faithful to original crimson
    assert np.abs(cleaned[16, 16].astype(int) - np.array([185, 32, 38])).max() <= 4


def test_clear_enclosed_holes_opens_mug_handle_without_erasing_border_stripes(tmp_path: Path) -> None:
    # Cream studio background (242, 240, 235), dark mug body + handle loop enclosing background island,
    # plus a cream stripe touching the mug's outer edge (which must NOT be erased).
    bg_rgb = (242, 240, 235)
    mug_rgb = (42, 95, 165)
    photo = Image.new("RGB", (200, 200), bg_rgb)
    draw = ImageDraw.Draw(photo)
    draw.rectangle((45, 40, 125, 165), fill=mug_rgb)
    # Handle outer loop
    draw.rectangle((125, 65, 165, 140), fill=mug_rgb)
    # Enclosed background opening inside the handle
    draw.rectangle((136, 78, 153, 127), fill=bg_rgb)
    # Cream decorative stripe reaching the left edge of the mug body
    draw.rectangle((45, 95, 85, 110), fill=bg_rgb)

    # U2-Net initially fills the whole silhouette including the handle hole as opaque 255
    mask = Image.new("L", (200, 200), 0)
    draw_m = ImageDraw.Draw(mask)
    draw_m.rectangle((45, 40, 125, 165), fill=255)
    draw_m.rectangle((125, 65, 165, 140), fill=255)

    photo_path = tmp_path / "mug.png"
    mask_path = tmp_path / "mask.png"
    photo.save(photo_path)
    mask.save(mask_path)

    cleared = clear_enclosed_holes(photo_path, mask_path)
    assert cleared == 1
    out_mask = np.asarray(Image.open(mask_path))
    # Handle opening centre is now transparent
    assert out_mask[102, 144] == 0
    # Outer cream stripe touching mug border is preserved opaque
    assert out_mask[102, 52] == 255
