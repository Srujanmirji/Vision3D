"""Hybrid model: Hunyuan3D-2mini's shape, coloured from the photo and from SF3D.

Hunyuan3D-2mini (shape only on Apple silicon) reproduces form, proportions and hidden sides far better than SF3D,
but has no texture stage on this hardware and no known camera. SF3D, already posed upright with its photo camera,
supplies both: the Hunyuan shape is registered onto the posed SF3D model (four quarter turns, then similarity ICP),
which places it in the photo camera's frame. It is then UV-unwrapped, coloured from the nearest SF3D surface
(already photo-corrected) and finally textured from the photo wherever the camera sees it.

Tencent Hunyuan Community License: not licensed for use in the EU, UK or South Korea. Off unless configured.
"""

import numpy as np
import trimesh
import xatlas  # type: ignore[import-not-found]
from PIL import Image
from pydantic import BaseModel
from scipy.optimize import minimize  # type: ignore[import-untyped]
from scipy.spatial import cKDTree  # type: ignore[import-untyped]

from .fidelity import PhotoCamera, project
from .texture import TextureReport, _dilate, _surface_atlas, refine

SAMPLES = 8000
ICP_STEPS = 40
COLOUR_SAMPLES = 400_000
ATLAS = 2048
GUTTER = 8
# Mean symmetric surface distance, as a fraction of the SF3D model's diagonal, above which the two shapes
# disagree too much to trust the transfer (the SF3D result is kept instead).
MAX_REGISTRATION_ERROR = 0.035
# Photo-outline fit: bounded nudges only (degrees, scale factor), penalised so unseen depth stays put.
OUTLINE_SIZE = 160
OUTLINE_PROXY_FACES = 3000
MAX_TURN_DEG = 10.0
MAX_STRETCH = 0.2
OUTLINE_PENALTY = 0.5
# The hybrid must reproduce the photo's outline nearly as well as SF3D, or SF3D is kept. On the regression set,
# hybrids that looked right fitted within 0.04-0.06 of SF3D; a wrong shape (headphones) was 0.26 behind.
IOU_MARGIN = 0.06


class HybridReport(BaseModel):
    registration_error: float
    outline_iou_before_fit: float
    outline_iou: float
    texture: TextureReport


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    return float((a & b).sum() / max((a | b).sum(), 1))


def _nudge(params: np.ndarray, centre: np.ndarray) -> np.ndarray:
    """Small rotation (degrees), per-axis log-scale and offset about `centre`, as one 4x4 transform."""
    rx, ry, rz = np.radians(np.clip(params[:3], -MAX_TURN_DEG, MAX_TURN_DEG))
    cx, sx, cy, sy, cz, sz = np.cos(rx), np.sin(rx), np.cos(ry), np.sin(ry), np.cos(rz), np.sin(rz)
    rotation = (
        np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
        @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
        @ np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    )
    stretch = np.exp(np.clip(params[3:6], np.log(1 - MAX_STRETCH), np.log(1 + MAX_STRETCH)))
    transform = np.eye(4)
    transform[:3, :3] = rotation @ np.diag(stretch)
    transform[:3, 3] = centre - transform[:3, :3] @ centre + params[6:9]
    return transform


def fit_outline(mesh: trimesh.Trimesh, alpha: Image.Image, camera: PhotoCamera) -> tuple[np.ndarray, float, float]:
    """Nudge the registered shape so its outline from the photo camera matches the photo's.
    Returns the transform and the outline IoU before and after."""
    target = np.asarray(alpha.resize((OUTLINE_SIZE, OUTLINE_SIZE))) > 127
    proxy = mesh
    if len(mesh.faces) > OUTLINE_PROXY_FACES:
        proxy = mesh.simplify_quadric_decimation(face_count=OUTLINE_PROXY_FACES)
    centre = mesh.bounds.mean(0)
    size = float(np.linalg.norm(mesh.extents))

    def outline(params: np.ndarray) -> float:
        moved = trimesh.Trimesh(_apply(_nudge(params, centre), proxy.vertices), proxy.faces, process=False)
        return _iou(project(moved, camera, OUTLINE_SIZE), target)

    def cost(params: np.ndarray) -> float:
        drift = (params[:3] / MAX_TURN_DEG) ** 2 + (params[3:6] / MAX_STRETCH) ** 2 + (params[6:9] / size / 0.1) ** 2
        return -outline(params) + OUTLINE_PENALTY * 0.01 * float(drift.sum())

    start = np.zeros(9)
    before = outline(start)
    steps = np.array([3.0, 3.0, 3.0, 0.05, 0.05, 0.05, 0.02 * size, 0.02 * size, 0.02 * size])
    best = minimize(cost, start, method="Nelder-Mead", options={
        "initial_simplex": np.vstack([start, np.diag(steps)]), "maxfev": 600, "xatol": 1e-3, "fatol": 1e-4,
    })
    after = outline(best.x)
    if after <= before:
        return np.eye(4), before, before
    return _nudge(best.x, centre), before, after


def _umeyama(source: np.ndarray, target: np.ndarray) -> np.ndarray:
    """Least-squares similarity transform (rotation, uniform scale, translation) mapping source onto target."""
    mu_s, mu_t = source.mean(0), target.mean(0)
    s, t = source - mu_s, target - mu_t
    u, d, vt = np.linalg.svd(t.T @ s / len(s))
    sign = np.eye(3)
    sign[2, 2] = np.sign(np.linalg.det(u @ vt)) or 1.0
    rotation = u @ sign @ vt
    scale = float(np.trace(np.diag(d) @ sign) / max(s.var(0).sum(), 1e-12))
    transform = np.eye(4)
    transform[:3, :3] = scale * rotation
    transform[:3, 3] = mu_t - scale * rotation @ mu_s
    return transform


def _apply(transform: np.ndarray, points: np.ndarray) -> np.ndarray:
    moved: np.ndarray = points @ transform[:3, :3].T + transform[:3, 3]
    return moved


def _chamfer(a: np.ndarray, b: np.ndarray, tree_a: cKDTree, tree_b: cKDTree) -> float:
    return float((tree_b.query(a)[0].mean() + tree_a.query(b)[0].mean()) / 2)


def register(shape: trimesh.Trimesh, target: trimesh.Trimesh) -> tuple[np.ndarray, float]:
    """Similarity transform placing `shape` onto `target`, and the mean symmetric surface distance relative to
    the target's diagonal. Both are expected upright (+Y); the facing direction may differ by quarter turns."""
    rng = np.random.default_rng(0)
    src = trimesh.sample.sample_surface_even(shape, SAMPLES, seed=rng)[0]
    dst = trimesh.sample.sample_surface_even(target, SAMPLES, seed=rng)[0]
    tree_dst = cKDTree(dst)
    diagonal = float(np.linalg.norm(target.extents))
    start = np.eye(4)
    start[:3, :3] *= diagonal / float(np.linalg.norm(shape.extents))
    start[:3, 3] = target.bounds.mean(0) - start[:3, :3] @ shape.bounds.mean(0)
    best, best_error = start, np.inf
    for quarter in range(4):
        angle = quarter * np.pi / 2
        turn = np.eye(4)
        turn[[0, 0, 2, 2], [0, 2, 0, 2]] = [np.cos(angle), np.sin(angle), -np.sin(angle), np.cos(angle)]
        centre = np.eye(4)
        centre[:3, 3] = -shape.bounds.mean(0)
        back = np.eye(4)
        back[:3, 3] = shape.bounds.mean(0)
        transform = start @ back @ turn @ centre
        for _ in range(ICP_STEPS):
            moved = _apply(transform, src)
            _, nearest = tree_dst.query(moved)
            # Symmetric correspondences keep thin parts (legs) from being ignored.
            _, back_nearest = cKDTree(moved).query(dst)
            pairs_src = np.vstack([src, src[back_nearest]])
            pairs_dst = np.vstack([dst[nearest], dst])
            transform = _umeyama(pairs_src, pairs_dst)
        moved = _apply(transform, src)
        error = _chamfer(moved, dst, cKDTree(moved), tree_dst) / diagonal
        if error < best_error:
            best, best_error = transform, error
    return best, float(best_error)


def _surface_colours(mesh: trimesh.Trimesh, count: int) -> tuple[np.ndarray, np.ndarray]:
    points, faces = trimesh.sample.sample_surface(mesh, count, seed=np.random.default_rng(1))
    uv = np.asarray(mesh.visual.uv)  # type: ignore[union-attr]
    corners = mesh.vertices[mesh.faces[faces]]
    weights = trimesh.triangles.points_to_barycentric(corners, points)  # type: ignore[no-untyped-call]
    coords = np.einsum("nk,nkd->nd", weights, uv[mesh.faces[faces]])
    image = np.asarray(mesh.visual.material.baseColorTexture.convert("RGB"), np.float32) / 255  # type: ignore[union-attr]
    height, width = image.shape[:2]
    x = np.clip((coords[:, 0] % 1) * width, 0, width - 1).astype(int)
    y = np.clip((1 - coords[:, 1] % 1) * height, 0, height - 1).astype(int)
    return points, image[y, x]


def build(
    shape: trimesh.Trimesh,
    coloured: trimesh.Trimesh,
    cutout: Image.Image,
    source: Image.Image,
    camera: PhotoCamera,
    baseline_iou: float = 0.0,
) -> tuple[trimesh.Trimesh, HybridReport] | None:
    """The textured hybrid mesh in `coloured`'s frame, or None when the shapes do not agree or the hybrid
    reproduces the photo's outline clearly worse than SF3D (`baseline_iou`)."""
    transform, error = register(shape, coloured)
    if error > MAX_REGISTRATION_ERROR:
        return None
    placed = shape.copy()
    placed.apply_transform(transform)
    nudge, before, iou = fit_outline(placed, cutout.getchannel("A"), camera)
    if iou < baseline_iou - IOU_MARGIN:
        return None
    placed.apply_transform(nudge)
    if placed.volume < 0:
        placed.invert()
    mapping, faces, uv = xatlas.parametrize(placed.vertices, placed.faces)
    mesh = trimesh.Trimesh(placed.vertices[mapping], faces, process=False)
    mesh.visual = trimesh.visual.TextureVisuals(uv=uv)  # type: ignore[no-untyped-call]

    points, colours = _surface_colours(coloured, COLOUR_SAMPLES)
    rows, cols, texels, _, _ = _surface_atlas(mesh, ATLAS)
    distance, nearest = cKDTree(points).query(texels, k=4)
    weight = 1 / np.maximum(distance, 1e-6)
    atlas = np.zeros((ATLAS, ATLAS, 3), np.float32)
    atlas[rows, cols] = (colours[nearest] * weight[..., None]).sum(1) / weight.sum(1, keepdims=True)
    covered = np.zeros((ATLAS, ATLAS), bool)
    covered[rows, cols] = True
    base = Image.fromarray((np.clip(_dilate(atlas, covered, GUTTER), 0, 1) * 255 + 0.5).astype(np.uint8))

    refined, report = refine(mesh, base, cutout, source, camera, correct_colour=False)
    material = trimesh.visual.material.PBRMaterial(  # type: ignore[no-untyped-call]
        baseColorTexture=refined, metallicFactor=0.0, roughnessFactor=1.0
    )
    mesh.visual = trimesh.visual.TextureVisuals(uv=uv, material=material)  # type: ignore[no-untyped-call]
    return mesh, HybridReport(
        registration_error=round(error, 4),
        outline_iou_before_fit=round(before, 3),
        outline_iou=round(iou, 3),
        texture=report,
    )
