"""Box mode: a rectangular product (packaging, book, phone) from one front photo.

The front face is the photo itself, so printed text stays sharp. One photo cannot show the
other faces or the depth: the sides, back, top and bottom take the product's own colour at each
height, and the depth is an estimate (DEPTH_RATIO of the width).
"""

from pathlib import Path

import numpy as np
import trimesh
from PIL import Image

from .delight import delight_pil
from .lathe import row_colours, silhouette
from .schemas import Failure

DEPTH_RATIO = 0.35
MIN_DEPTH_RATIO = 0.05
MAX_DEPTH_RATIO = 2.0
FACE = 1024  # texture size per atlas tile


def _crop_face(image: Image.Image) -> tuple[Image.Image, np.ndarray, np.ndarray, np.ndarray, np.ndarray, int, int]:
    rgba = np.asarray(image, dtype=np.float64)
    rows, centre, half = silhouette(rgba[..., 3])
    top, bottom = int(rows[0]), int(rows[-1])
    left, right = int((centre - half).min()), int((centre + half).max())
    height = bottom - top + 1
    width = right - left + 1
    cropped = image.crop((left, top, right + 1, bottom + 1))
    backdrop = Image.new("RGBA", cropped.size, (0, 0, 0, 255))
    tile = Image.alpha_composite(backdrop, cropped).convert("RGB").resize((FACE, FACE), Image.Resampling.LANCZOS)
    return tile, rgba, rows, centre, half, width, height


def build_box_object(
    cutout: Path,
    output: Path,
    *,
    back_cutout: Path | None = None,
    depth_ratio: float = DEPTH_RATIO,
    delight: bool = False,
) -> None:
    if not MIN_DEPTH_RATIO <= depth_ratio <= MAX_DEPTH_RATIO:
        raise Failure("INVALID_REQUEST", "Box depth ratio must be between 0.05 and 2.0.", 422)
    with Image.open(cutout) as source:
        image = delight_pil(source.convert("RGBA")) if delight else source.convert("RGBA")
    front, rgba, rows, centre, half, width, height = _crop_face(image)
    top, bottom = int(rows[0]), int(rows[-1])
    tex_y = np.linspace(top, bottom, FACE)
    bands = row_colours(rgba, np.interp(tex_y, rows, centre), np.interp(tex_y, rows, half), tex_y)

    has_back = back_cutout is not None and back_cutout.is_file()
    if has_back and back_cutout is not None:
        with Image.open(back_cutout) as back_source:
            back_img = delight_pil(back_source.convert("RGBA")) if delight else back_source.convert("RGBA")
        back_tile, b_rgba, b_rows, b_centre, b_half, _, _ = _crop_face(back_img)
        b_tex_y = np.linspace(int(b_rows[0]), int(b_rows[-1]), FACE)
        b_bands = row_colours(b_rgba, np.interp(b_tex_y, b_rows, b_centre), np.interp(b_tex_y, b_rows, b_half), b_tex_y)
        side_bands = (0.5 * (bands + b_bands)).clip(0, 255).astype(np.uint8)
        atlas = Image.new("RGB", (3 * FACE, FACE))
        atlas.paste(front, (0, 0))
        atlas.paste(back_tile, (FACE, 0))
        atlas.paste(Image.fromarray(np.repeat(side_bands[:, None, :], FACE, axis=1)), (2 * FACE, 0))
        front_uv = [(0.0, 0.0), (1 / 3, 0.0), (1 / 3, 1.0), (0.0, 1.0)]
        back_uv = [(1 / 3, 0.0), (2 / 3, 0.0), (2 / 3, 1.0), (1 / 3, 1.0)]
        side_uv = [(0.68, 0.0), (0.98, 0.0), (0.98, 1.0), (0.68, 1.0)]
        top_uv = [(0.68, 0.995), (0.98, 0.995), (0.98, 0.999), (0.68, 0.999)]
        bottom_uv = [(0.68, 0.001), (0.98, 0.001), (0.98, 0.005), (0.68, 0.005)]
    else:
        side_bands = bands.clip(0, 255).astype(np.uint8)
        atlas = Image.new("RGB", (2 * FACE, FACE))
        atlas.paste(front, (0, 0))
        atlas.paste(Image.fromarray(np.repeat(side_bands[:, None, :], FACE, axis=1)), (FACE, 0))
        front_uv = [(0.0, 0.0), (0.5, 0.0), (0.5, 1.0), (0.0, 1.0)]
        back_uv = [(0.52, 0.0), (0.98, 0.0), (0.98, 1.0), (0.52, 1.0)]
        side_uv = back_uv
        top_uv = [(0.52, 0.995), (0.98, 0.995), (0.98, 0.999), (0.52, 0.999)]
        bottom_uv = [(0.52, 0.001), (0.98, 0.001), (0.98, 0.005), (0.52, 0.005)]

    w, d = width / height, depth_ratio * width / height
    x0, x1, z0, z1 = -w / 2, w / 2, -d / 2, d / 2
    # Each face: four corners counter-clockwise seen from outside, bottom-left first.
    faces = [
        ([(x0, 0, z1), (x1, 0, z1), (x1, 1, z1), (x0, 1, z1)], front_uv),  # front, facing +z
        ([(x1, 0, z0), (x0, 0, z0), (x0, 1, z0), (x1, 1, z0)], back_uv),  # back, facing -z
        ([(x0, 0, z0), (x0, 0, z1), (x0, 1, z1), (x0, 1, z0)], side_uv),  # left
        ([(x1, 0, z1), (x1, 0, z0), (x1, 1, z0), (x1, 1, z1)], side_uv),  # right
        ([(x0, 1, z1), (x1, 1, z1), (x1, 1, z0), (x0, 1, z0)], top_uv),  # top
        ([(x0, 0, z0), (x1, 0, z0), (x1, 0, z1), (x0, 0, z1)], bottom_uv),  # bottom
    ]
    vertices = np.array([corner for quad, _ in faces for corner in quad], dtype=np.float64)
    uv = np.array([coord for _, coords in faces for coord in coords], dtype=np.float64)
    triangles = np.array([[4 * i, 4 * i + 1, 4 * i + 2] for i in range(6)] + [[4 * i, 4 * i + 2, 4 * i + 3] for i in range(6)])
    material = trimesh.visual.material.PBRMaterial(  # type: ignore[no-untyped-call]
        baseColorTexture=atlas, metallicFactor=0.0, roughnessFactor=0.7
    )
    trimesh.Trimesh(
        vertices=vertices,
        faces=triangles,
        visual=trimesh.visual.TextureVisuals(uv=uv, material=material),  # type: ignore[no-untyped-call]
        process=False,
    ).export(output, file_type="glb")
