from pathlib import Path

import numpy as np
import pytest
import trimesh
import xatlas  # type: ignore[import-not-found]
from PIL import Image

from app.fidelity import SF3D_CAMERA, project
from app.pose import canonical_pose
from app.texture import refine, replace_base_colour

BRIGHT, DARK = (190, 183, 82), (81, 81, 35)


def textured_box(colour: tuple[int, int, int]) -> trimesh.Trimesh:
    box = trimesh.creation.box(extents=(0.6, 0.4, 0.3))
    mapping, faces, uv = xatlas.parametrize(box.vertices, box.faces)
    mesh = trimesh.Trimesh(box.vertices[mapping], faces, process=False)
    material = trimesh.visual.material.PBRMaterial(  # type: ignore[no-untyped-call]
        baseColorTexture=Image.new("RGB", (256, 256), colour)
    )
    mesh.visual = trimesh.visual.TextureVisuals(uv=uv, material=material)  # type: ignore[no-untyped-call]
    return mesh


def test_refine_replaces_guessed_colour_with_the_photographed_colour() -> None:
    mesh = textured_box(BRIGHT)
    alpha = Image.fromarray(project(mesh, SF3D_CAMERA, 256).astype(np.uint8) * 255)
    cutout = Image.new("RGBA", (256, 256), DARK + (0,))
    cutout.putalpha(alpha)
    texture = Image.new("RGB", (256, 256), BRIGHT)
    atlas, report = refine(mesh, texture, cutout, cutout.convert("RGB"), SF3D_CAMERA)
    # Only the -Z face is photographed; the colour transform still carries the photo colour to hidden faces.
    assert 0.05 < report.observed_fraction < 0.5
    assert report.delta_e_before > 30 and report.delta_e_after < 1
    pixels = np.asarray(atlas).reshape(-1, 3).astype(float)
    assert np.abs(np.median(pixels, axis=0) - DARK).max() < 4


def test_replace_base_colour_keeps_a_loadable_glb(tmp_path: Path) -> None:
    path = tmp_path / "model.glb"
    textured_box(BRIGHT).export(path)
    replace_base_colour(path, Image.new("RGB", (128, 128), DARK))
    loaded = trimesh.load_scene(path, file_type="glb", process=False).to_mesh()
    image = loaded.visual.material.baseColorTexture
    assert image.size == (128, 128) and np.abs(np.asarray(image.convert("RGB"))[0, 0] - DARK).max() <= 2


@pytest.mark.parametrize("pitch, yaw", [(25, 40), (-15, 130), (0, 0)])
def test_canonical_pose_stands_a_tilted_object_on_its_base_facing_the_camera(
    pitch: float, yaw: float
) -> None:
    # 0.6 wide, 0.3 tall, 0.4 deep, resting on its 0.6 x 0.4 base; photographed side at -Z.
    mesh = trimesh.creation.box(extents=(0.6, 0.3, 0.4))
    turn = trimesh.transformations.euler_matrix(  # type: ignore[no-untyped-call]
        np.radians(pitch), np.radians(yaw), 0, "rxyz"
    )
    mesh.apply_transform(turn)
    transform = canonical_pose(mesh, SF3D_CAMERA)
    posed = mesh.copy()
    posed.apply_transform(transform)
    extents = posed.bounds[1] - posed.bounds[0]
    assert extents[1] == pytest.approx(0.3, abs=1e-6)
    assert sorted(extents[[0, 2]]) == pytest.approx([0.4, 0.6], abs=1e-6)
    assert np.abs(posed.bounds.mean(axis=0)).max() < 1e-9
    camera = trimesh.transform_points(np.array([SF3D_CAMERA.position]), transform)[0]
    assert camera[2] > abs(camera[0])
