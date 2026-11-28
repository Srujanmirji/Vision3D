"""Four-photo mode: texture a Hunyuan3D-2mv shape from front, left, back and right photos.

Each photo's camera is fitted to its outline (orthographic: Hunyuan3D-2mv is trained on level orthographic views;
real photos at a few metres are close to that). The fit starts from the view's nominal direction and refines
azimuth, elevation, roll, scale and offset by maximising outline overlap. Every texel is then coloured from the
photos that see it (z-buffer occlusion, facing weight); texels no photo sees (mostly top and bottom) take the
colour of the nearest observed surface and are reported as unobserved.
"""

from pathlib import Path

import numpy as np
import trimesh
import xatlas  # type: ignore[import-not-found]
from PIL import Image, ImageDraw, ImageFilter
from pydantic import BaseModel
from scipy.optimize import minimize  # type: ignore[import-untyped]
from scipy.spatial import cKDTree  # type: ignore[import-untyped]

from .texture import _dilate, _rasterize, _surface_atlas

# Camera direction for each view, in degrees about +Y; 0 is the model's front (+Z). "left" is a quarter turn to
# the photographer's left, i.e. the camera on +X, which matches Hunyuan3D-2mv's convention.
VIEWS = {"front": 0.0, "left": 90.0, "back": 180.0, "right": 270.0}
FIT_SIZE = 192
PROXY_FACES = 3000
ATLAS = 2048
GUTTER = 8
GRAZING, FACING = 0.1, 0.5
DEPTH_TOLERANCE = 0.01
MIN_VIEW_IOU = 0.6
FILL_SAMPLES = 30_000
# Enough neighbours that unseen areas blend smoothly instead of streaking towards single observed texels.
FILL_NEIGHBOURS = 24


class ViewFit(BaseModel):
    view: str
    outline_iou: float


class MultiviewReport(BaseModel):
    observed_fraction: float
    views: list[ViewFit]


class OrthoView:
    """Orthographic camera: azimuth/elevation/roll in degrees, pixels per model unit and an image offset."""

    def __init__(self, params: np.ndarray, size: int) -> None:
        azimuth, elevation, roll = np.radians(params[:3])
        self.scale, self.offset, self.size = float(np.exp(params[3])), params[4:6], size
        self.toward = np.array(
            [np.cos(elevation) * np.sin(azimuth), np.sin(elevation), np.cos(elevation) * np.cos(azimuth)]
        )
        right = np.cross(-self.toward, [0.0, 1.0, 0.0])
        right /= np.linalg.norm(right)
        up = np.cross(right, -self.toward)
        self.right = np.cos(roll) * right + np.sin(roll) * up
        self.up = np.cos(roll) * up - np.sin(roll) * right

    def project(self, points: np.ndarray) -> np.ndarray:
        """Image x, y and depth (larger is farther from the camera)."""
        return np.stack(
            [
                self.size / 2 + self.scale * (points @ self.right) + self.offset[0],
                self.size / 2 - self.scale * (points @ self.up) + self.offset[1],
                -(points @ self.toward),
            ],
            axis=-1,
        )

    def silhouette(self, mesh: trimesh.Trimesh) -> np.ndarray:
        xy = self.project(mesh.vertices)[:, :2]
        canvas = Image.new("L", (self.size, self.size))
        draw = ImageDraw.Draw(canvas)
        for a, b, c in mesh.faces:
            draw.polygon([tuple(xy[a]), tuple(xy[b]), tuple(xy[c])], fill=255)
        return np.asarray(canvas) > 0


def square(image: Image.Image) -> Image.Image:
    """Pad an RGBA cutout to a centred square, so every view shares one pixel grid."""
    side = max(image.size)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    return canvas


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    return float((a & b).sum() / max((a | b).sum(), 1))


def fit_view(proxy: trimesh.Trimesh, alpha: np.ndarray, azimuth: float) -> tuple[np.ndarray, float]:
    """Camera parameters for one photo (at FIT_SIZE) and the outline overlap they reach."""
    rows, cols = np.nonzero(alpha)
    start = np.array([azimuth, 0.0, 0.0, 0.0, 0.0, 0.0])
    xy = OrthoView(start, FIT_SIZE).project(proxy.vertices)[:, :2]
    start[3] = np.log((rows.max() - rows.min() + 1) / max(np.ptp(xy[:, 1]), 1e-6))
    xy = OrthoView(start, FIT_SIZE).project(proxy.vertices)[:, :2]
    start[4] = (cols.min() + cols.max()) / 2 - (xy[:, 0].min() + xy[:, 0].max()) / 2
    start[5] = (rows.min() + rows.max()) / 2 - (xy[:, 1].min() + xy[:, 1].max()) / 2

    def cost(params: np.ndarray) -> float:
        drift = ((params[:3] - start[:3]) / np.array([20.0, 25.0, 10.0])) ** 2
        return -_iou(OrthoView(params, FIT_SIZE).silhouette(proxy), alpha) + 0.01 * float(drift.sum())

    steps = np.diag([6.0, 6.0, 3.0, 0.05, 4.0, 4.0])
    best = minimize(
        cost, start, method="Nelder-Mead",
        options={"initial_simplex": np.vstack([start, start + steps]), "maxfev": 500, "xatol": 1e-3, "fatol": 1e-4},
    )
    return best.x, _iou(OrthoView(best.x, FIT_SIZE).silhouette(proxy), alpha)


def _depth_buffer(view: OrthoView, mesh: trimesh.Trimesh) -> np.ndarray:
    projected = view.project(mesh.vertices)
    depth = np.full((view.size, view.size), np.inf)
    rows, cols, which, weights = _rasterize(projected[mesh.faces][:, :, :2], view.size, 1e-4)
    np.minimum.at(depth, (rows, cols), (weights * projected[mesh.faces[which], 2]).sum(axis=1))
    return depth


def texture_from_views(
    shape: trimesh.Trimesh, photos: dict[str, Image.Image]
) -> tuple[trimesh.Trimesh, MultiviewReport] | None:
    """UV-unwrap `shape` and colour it from the photos (RGBA cutouts keyed by view name). None when the front
    photo's outline cannot be matched, i.e. the shape is not the photographed object."""
    proxy = shape.simplify_quadric_decimation(face_count=PROXY_FACES) if len(shape.faces) > PROXY_FACES else shape
    fitted: list[tuple[str, np.ndarray, Image.Image]] = []
    fits: list[ViewFit] = []
    for name, photo in photos.items():
        framed = square(photo)
        alpha = np.asarray(framed.getchannel("A").resize((FIT_SIZE, FIT_SIZE))) > 127
        params, iou = fit_view(proxy, alpha, VIEWS[name])
        fits.append(ViewFit(view=name, outline_iou=round(iou, 3)))
        if iou >= MIN_VIEW_IOU:
            fitted.append((name, params, framed))
    if not any(name == "front" for name, _, _ in fitted):
        return None

    mapping, faces, uv = xatlas.parametrize(shape.vertices, shape.faces)
    mesh = trimesh.Trimesh(shape.vertices[mapping], faces, process=False)
    mesh.visual = trimesh.visual.TextureVisuals(uv=uv)  # type: ignore[no-untyped-call]
    rows, cols, points, normals = _surface_atlas(mesh, ATLAS)
    total = np.zeros((len(rows), 3))
    weight_sum = np.zeros(len(rows))
    for _, params, framed in fitted:
        view = OrthoView(params.copy(), framed.width)
        view.scale *= framed.width / FIT_SIZE
        view.offset = params[4:6] * framed.width / FIT_SIZE
        depth = _depth_buffer(view, mesh)
        alpha = np.asarray(framed.getchannel("A").filter(ImageFilter.MinFilter(5))) > 230
        colour = np.asarray(framed.convert("RGB"), np.float32) / 255
        seen = view.project(points)
        px = np.clip(seen[:, 0].astype(int), 0, view.size - 1)
        py = np.clip(seen[:, 1].astype(int), 0, view.size - 1)
        facing = normals @ view.toward
        visible = (seen[:, 2] <= depth[py, px] + DEPTH_TOLERANCE) & alpha[py, px] & (facing > GRAZING)
        weight = np.clip((facing - GRAZING) / (FACING - GRAZING), 0, 1) ** 2 * visible
        total += weight[:, None] * colour[py, px]
        weight_sum += weight
    observed = weight_sum > 0
    colours = np.zeros_like(total)
    colours[observed] = total[observed] / weight_sum[observed, None]
    if (~observed).any() and observed.any():
        # Unseen texels sit far from the observed ones, which makes k-d queries slow; a sample keeps it fast.
        seen = np.flatnonzero(observed)
        sample = np.random.default_rng(0).choice(seen, size=min(FILL_SAMPLES, len(seen)), replace=False)
        distance, nearest = cKDTree(points[sample]).query(points[~observed], k=FILL_NEIGHBOURS)
        inverse = 1 / np.maximum(distance, 1e-6)
        colours[~observed] = (colours[sample][nearest] * inverse[..., None]).sum(1) / inverse.sum(1, keepdims=True)
    atlas = np.zeros((ATLAS, ATLAS, 3), np.float32)
    atlas[rows, cols] = colours
    covered = np.zeros((ATLAS, ATLAS), bool)
    covered[rows, cols] = True
    image = Image.fromarray((np.clip(_dilate(atlas, covered, GUTTER), 0, 1) * 255 + 0.5).astype(np.uint8))
    material = trimesh.visual.material.PBRMaterial(  # type: ignore[no-untyped-call]
        baseColorTexture=image, metallicFactor=0.0, roughnessFactor=1.0
    )
    mesh.visual = trimesh.visual.TextureVisuals(uv=uv, material=material)  # type: ignore[no-untyped-call]
    return mesh, MultiviewReport(observed_fraction=round(float(observed.mean()), 3), views=fits)


def load_photos(folder: Path) -> dict[str, Image.Image]:
    photos: dict[str, Image.Image] = {}
    for name in VIEWS:
        path = folder / f"{name}-cutout.png"
        if path.is_file():
            with Image.open(path) as image:
                photos[name] = image.convert("RGBA")
    return photos
