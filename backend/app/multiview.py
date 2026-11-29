"""Texture a Hunyuan3D-2mv shape from side photos and optional top and bottom photos.

Each photo's camera is fitted to its outline (orthographic: Hunyuan3D-2mv is trained on level orthographic views;
real photos at a few metres are close to that). The fit starts from the view's nominal direction and refines
azimuth, elevation, roll, scale and offset by maximising outline overlap. Strong colour agreement between
neighbours can further refine azimuth. Every texel is then coloured from the photos that see it (z-buffer
occlusion, facing weight). Unseen texels use smooth local medians from reliable visible surfaces.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import trimesh
import xatlas  # type: ignore[import-not-found]
from PIL import Image, ImageDraw, ImageFilter
from pydantic import BaseModel
from scipy.ndimage import map_coordinates  # type: ignore[import-untyped]
from scipy.optimize import minimize  # type: ignore[import-untyped]
from scipy.spatial import cKDTree  # type: ignore[import-untyped]

from .texture import _dilate, _rasterize, _surface_atlas, to_lab, to_linear, to_srgb

# Camera direction for each view, in degrees about +Y; 0 is the model's front (+Z). "left" is a quarter turn to
# the photographer's left, i.e. the camera on +X, which matches Hunyuan3D-2mv's convention.
VIEWS = {"front": 0.0, "left": 90.0, "back": 180.0, "right": 270.0}
# The front edge is at the bottom of the photo in both polar views.
DETAIL_VIEWS = {"top": (0.0, 90.0), "bottom": (180.0, -90.0)}
FIT_SIZE = 192
PROXY_FACES = 3000
ATLAS = 2048
GUTTER = 8
GRAZING, FACING = 0.1, 0.5
DEPTH_TOLERANCE = 0.01
MIN_VIEW_IOU = 0.6
ALIGN_SAMPLES = 6000
ALIGN_LIMIT = 35
ALIGN_FACING = 0.3
MIN_ALIGN_OVERLAP = 160
FILL_SAMPLES = 30_000
FILL_CELL_FRACTION = 0.07
FILL_RADIUS_CELLS = 2.5
FILL_SHADOW_LIGHTNESS = 20


class ViewFit(BaseModel):
    view: str
    outline_iou: float
    azimuth_offset_deg: float | None = None
    used_for_texture: bool | None = None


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
        right = np.array([np.cos(azimuth), 0.0, -np.sin(azimuth)])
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


def fit_view(
    proxy: trimesh.Trimesh, alpha: np.ndarray, azimuth: float, elevation: float = 0.0,
) -> tuple[np.ndarray, float]:
    """Camera parameters for one photo (at FIT_SIZE) and the outline overlap they reach."""
    rows, cols = np.nonzero(alpha)
    start = np.array([azimuth, elevation, 0.0, 0.0, 0.0, 0.0])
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


@dataclass
class FittedPhoto:
    name: str
    params: np.ndarray
    framed: Image.Image
    refined_outline_iou: float | None = None


@dataclass(frozen=True)
class Projection:
    visible: np.ndarray
    pixels: np.ndarray
    facing: np.ndarray


def _project_surface(
    view: OrthoView, mesh: trimesh.Trimesh, points: np.ndarray, normals: np.ndarray,
    alpha: np.ndarray, colour: np.ndarray, min_facing: float,
) -> Projection:
    depth = _depth_buffer(view, mesh)
    seen = view.project(points)
    x, y, z = seen.T
    size = view.size
    px = np.clip(x.astype(int), 0, size - 1)
    py = np.clip(y.astype(int), 0, size - 1)
    facing = normals @ view.toward
    visible = (
        (x >= 0) & (x < size) & (y >= 0) & (y < size)
        & (z <= depth[py, px] + DEPTH_TOLERANCE)
        & np.isfinite(depth[py, px]) & alpha[py, px] & (facing > min_facing)
    )
    return Projection(visible, colour[py, px], facing)


def _overlap_score(reference: Projection, candidate: Projection) -> tuple[int, float]:
    overlap = reference.visible & candidate.visible
    count = int(overlap.sum())
    if count < MIN_ALIGN_OVERLAP:
        return count, float("inf")
    left, right = reference.pixels[overlap], candidate.pixels[overlap]
    luminance = np.array([0.2126, 0.7152, 0.0722])
    left_light = to_linear(left) @ luminance
    right_linear = to_linear(right)
    gain = np.clip(np.median(left_light) / max(float(np.median(right_linear @ luminance)), 1e-4), 0.67, 1.5)
    left_lab = to_lab(left)
    if float(np.linalg.norm(np.std(left_lab, axis=0))) < 5:
        return count, float("inf")  # A uniform patch cannot constrain the angle.
    difference = np.linalg.norm(left_lab - to_lab(to_srgb(right_linear * gain)), axis=1)
    return count, float(difference.mean())


def _refine_photo(
    mesh: trimesh.Trimesh, photo: FittedPhoto, points: np.ndarray, normals: np.ndarray, reference: Projection | None,
) -> tuple[Projection, tuple[float, float] | None]:
    rgba = photo.framed.resize((FIT_SIZE, FIT_SIZE)).convert("RGBA")
    mask = rgba.getchannel("A")
    alpha = np.asarray(mask.filter(ImageFilter.MinFilter(3))) > 230
    colour = np.asarray(rgba.convert("RGB"), dtype=np.float32) / 255
    params = photo.params.copy()

    def project(angle: float) -> Projection:
        params[0] = angle
        return _project_surface(OrthoView(params, FIT_SIZE), mesh, points, normals, alpha, colour, ALIGN_FACING)

    original = float(params[0])
    initial = project(original)
    if reference is None:
        return initial, None
    baseline_overlap, baseline = _overlap_score(reference, initial)
    if not np.isfinite(baseline):
        return initial, None
    minimum = max(MIN_ALIGN_OVERLAP, int(baseline_overlap * 0.72))

    def score(angle: float) -> float:
        overlap, error = _overlap_score(reference, project(angle))
        return error if overlap >= minimum else float("inf")

    nominal = int(VIEWS[photo.name])
    low, high = nominal - ALIGN_LIMIT, nominal + ALIGN_LIMIT
    trials = {float(angle): score(angle) for angle in range(low, high + 1, 5)}
    best = min(trials, key=trials.__getitem__)
    if not np.isfinite(trials[best]):
        return initial, None
    for angle in range(max(low, int(best) - 4), min(high, int(best) + 4) + 1):
        if angle not in trials:
            trials[float(angle)] = score(angle)
    best = min(trials, key=trials.__getitem__)
    error = trials[best]
    alternate = min((value for angle, value in trials.items() if abs(angle - best) >= 9), default=np.inf)
    if not (error < baseline * 0.85 and baseline - error >= 1.5 and alternate - error >= 0.8):
        return initial, None
    outline = np.asarray(mask) > 127
    old_iou = _iou(OrthoView(photo.params, FIT_SIZE).silhouette(mesh), outline)
    proposed = project(best)
    new_iou = _iou(OrthoView(params, FIT_SIZE).silhouette(mesh), outline)
    if new_iou < max(MIN_VIEW_IOU, old_iou - 0.04):
        return initial, None
    photo.params[0] = best
    photo.refined_outline_iou = new_iou
    return proposed, (baseline, error)


def refine_azimuths(mesh: trimesh.Trimesh, photos: list[FittedPhoto]) -> dict[str, tuple[float, float]]:
    """Refine adjacent photo pairs from the front anchor. Return scores for accepted refinements."""
    points, faces = trimesh.sample.sample_surface(mesh, ALIGN_SAMPLES, seed=0)
    normals = mesh.face_normals[faces]
    reference = None
    scores = {}
    for photo in photos:
        reference, improvement = _refine_photo(mesh, photo, points, normals, reference)
        if improvement is not None:
            scores[photo.name] = improvement
    return scores


def _fill_unseen(points: np.ndarray, observed_points: np.ndarray, observed_rgb: np.ndarray) -> np.ndarray:
    """Interpolate a 3D grid of robust local colours. Empty neighbourhoods use the global median."""
    sample = np.random.default_rng(0).choice(
        len(observed_points), size=min(FILL_SAMPLES, len(observed_points)), replace=False,
    )
    sample_points, sample_rgb = observed_points[sample], observed_rgb[sample]
    lightness = to_lab(sample_rgb)[:, 0]
    clean = lightness >= np.median(lightness) - FILL_SHADOW_LIGHTNESS
    sample_points, sample_rgb = sample_points[clean], sample_rgb[clean]
    global_colour = np.median(sample_rgb, axis=0)
    origin = points.min(axis=0)
    cell = max(float(np.linalg.norm(np.ptp(points, axis=0))) * FILL_CELL_FRACTION, 1e-6)
    coordinates = (points - origin) / cell
    grid_shape = tuple(int(n) for n in np.ceil(coordinates.max(axis=0)).astype(int) + 1)
    nodes = np.indices(grid_shape).reshape(3, -1).T
    tree = cKDTree(sample_points)
    neighbours = tree.query_ball_point(origin + nodes * cell, r=FILL_RADIUS_CELLS * cell)
    grid = np.stack([
        np.median(sample_rgb[indices], axis=0) if len(indices) >= 12 else global_colour
        for indices in neighbours
    ]).reshape((*grid_shape, 3))
    return np.stack([
        map_coordinates(grid[..., channel], coordinates.T, order=1, mode="nearest")
        for channel in range(3)
    ], axis=-1)


def texture_from_views(
    shape: trimesh.Trimesh, photos: dict[str, Image.Image]
) -> tuple[trimesh.Trimesh, MultiviewReport] | None:
    """UV-unwrap `shape` and colour it from the photos (RGBA cutouts keyed by view name). None when the front
    photo's outline cannot be matched, i.e. the shape is not the photographed object."""
    proxy = shape.simplify_quadric_decimation(face_count=PROXY_FACES) if len(shape.faces) > PROXY_FACES else shape
    fitted: list[FittedPhoto] = []
    fits: list[ViewFit] = []
    cameras = {**{name: (azimuth, 0.0) for name, azimuth in VIEWS.items()}, **DETAIL_VIEWS}
    for name, (azimuth, elevation) in cameras.items():
        if name not in photos:
            continue
        framed = square(photos[name])
        alpha = np.asarray(framed.getchannel("A").resize((FIT_SIZE, FIT_SIZE))) > 127
        if not alpha.any():
            fits.append(ViewFit(view=name, outline_iou=0, used_for_texture=False))
            continue
        params, iou = fit_view(proxy, alpha, azimuth, elevation)
        fits.append(ViewFit(view=name, outline_iou=round(iou, 3), used_for_texture=False))
        if iou >= MIN_VIEW_IOU:
            fitted.append(FittedPhoto(name, params, framed))
    if not fitted or fitted[0].name != "front":
        return None
    refine_azimuths(proxy, [photo for photo in fitted if photo.name in VIEWS])
    by_name = {photo.name: photo for photo in fitted}
    for fit in fits:
        if photo := by_name.get(fit.view):
            if fit.view in VIEWS:
                fit.azimuth_offset_deg = round(float(photo.params[0]) - VIEWS[fit.view], 1)
            if photo.refined_outline_iou is not None:
                fit.outline_iou = round(photo.refined_outline_iou, 3)

    mapping, faces, uv = xatlas.parametrize(shape.vertices, shape.faces)
    mesh = trimesh.Trimesh(shape.vertices[mapping], faces, process=False)
    mesh.visual = trimesh.visual.TextureVisuals(uv=uv)  # type: ignore[no-untyped-call]
    rows, cols, points, normals = _surface_atlas(mesh, ATLAS)
    total = np.zeros((len(rows), 3))
    weight_sum = np.zeros(len(rows))
    best_facing = np.full(len(rows), FACING, dtype=np.float32)
    fill_colours = np.zeros((len(rows), 3), dtype=np.float32)
    fit_by_name = {fit.view: fit for fit in fits}
    for fitted_photo in fitted:
        params, framed = fitted_photo.params, fitted_photo.framed
        view = OrthoView(params.copy(), framed.width)
        view.scale *= framed.width / FIT_SIZE
        view.offset = params[4:6] * framed.width / FIT_SIZE
        alpha = np.asarray(framed.getchannel("A").filter(ImageFilter.MinFilter(5))) > 230
        colour = np.asarray(framed.convert("RGB"), np.float32) / 255
        projection = _project_surface(view, mesh, points, normals, alpha, colour, GRAZING)
        fit_by_name[fitted_photo.name].used_for_texture = bool(projection.visible.any())
        facing = projection.facing
        weight = np.clip((facing - GRAZING) / (FACING - GRAZING), 0, 1) ** 2 * projection.visible
        total += weight[:, None] * projection.pixels
        weight_sum += weight
        stronger = projection.visible & (facing > best_facing)
        best_facing[stronger] = facing[stronger]
        fill_colours[stronger] = projection.pixels[stronger]
    observed = weight_sum > 0
    colours = np.zeros_like(total)
    colours[observed] = total[observed] / weight_sum[observed, None]
    if (~observed).any():
        reliable = best_facing > FACING
        if not reliable.any():
            return None
        colours[~observed] = _fill_unseen(points[~observed], points[reliable], fill_colours[reliable])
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
    for name in (*VIEWS, *DETAIL_VIEWS):
        path = folder / f"{name}-cutout.png"
        if path.is_file():
            with Image.open(path) as image:
                photos[name] = image.convert("RGBA")
    return photos
