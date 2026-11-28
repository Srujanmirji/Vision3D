"""Compare a generated model with the photo it came from, seen from the camera that photo was taken from.

Stable Fast 3D conditions on a fixed camera: 1.6 units along -Z from the origin, looking at the origin with
a 40° field of view, Y up. Projecting the output from that camera reproduced the framed input silhouette at
IoU 0.98-0.99 on real photos, so that camera is the photo's own viewpoint, not an estimate.

These figures compare the model with the photo only. They cannot see hidden surfaces or true size, so they
are evidence for a person to read, never an accuracy score."""

import numpy as np
import trimesh
from PIL import Image, ImageDraw
from pydantic import BaseModel

Vector = tuple[float, float, float]
SF3D_CAMERA_DISTANCE = 1.6
SF3D_FOV_DEG = 40.0
COMPARE_SIZE = 256
SILHOUETTE_MATCH = 0.85
PROPORTION_TOLERANCE = 0.1
SHALLOW_DEPTH = 0.15


class PhotoCamera(BaseModel):
    """Where the source photo was taken from, in the model's served coordinates."""

    position: Vector
    target: Vector
    up: Vector
    fov_deg: float


class Fidelity(BaseModel):
    silhouette_iou: float
    width_ratio: float
    height_ratio: float
    depth_to_width: float
    flags: list[str]
    advice: list[str]


SF3D_CAMERA = PhotoCamera(
    position=(0.0, 0.0, -SF3D_CAMERA_DISTANCE), target=(0.0, 0.0, 0.0), up=(0.0, 1.0, 0.0), fov_deg=SF3D_FOV_DEG
)


def project(mesh: trimesh.Trimesh, camera: PhotoCamera, size: int = COMPARE_SIZE) -> np.ndarray:
    """Rasterize the model's silhouette from the camera, as a square boolean mask."""
    position, target = np.array(camera.position), np.array(camera.target)
    forward = (target - position) / np.linalg.norm(target - position)
    right = np.cross(forward, camera.up)
    right /= np.linalg.norm(right)
    up = np.cross(right, forward)
    relative = mesh.vertices - position
    depth = relative @ forward
    if (depth <= 1e-6).any():
        raise ValueError("The model reaches behind the photo camera")
    focal = (size / 2) / np.tan(np.radians(camera.fov_deg / 2))
    x = size / 2 + focal * (relative @ right) / depth
    y = size / 2 - focal * (relative @ up) / depth
    canvas = Image.new("L", (size, size))
    draw = ImageDraw.Draw(canvas)
    for a, b, c in mesh.faces:
        draw.polygon([(x[a], y[a]), (x[b], y[b]), (x[c], y[c])], fill=255)
    return np.asarray(canvas) > 0


def extent(mask: np.ndarray) -> tuple[int, int]:
    rows, cols = np.flatnonzero(mask.any(axis=1)), np.flatnonzero(mask.any(axis=0))
    if not len(rows):
        raise ValueError("Silhouette is empty")
    return int(cols[-1] - cols[0] + 1), int(rows[-1] - rows[0] + 1)


def compare(mesh: trimesh.Trimesh, photo_alpha: Image.Image, camera: PhotoCamera = SF3D_CAMERA) -> Fidelity:
    """Compare the model with the photo's foreground. `photo_alpha` is the square framed input SF3D saw."""
    if photo_alpha.width != photo_alpha.height:
        raise ValueError("The framed input photo must be square")
    expected = np.asarray(photo_alpha.convert("L").resize((COMPARE_SIZE, COMPARE_SIZE))) >= 128
    actual = project(mesh, camera)
    union = int(np.count_nonzero(expected | actual))
    iou = int(np.count_nonzero(expected & actual)) / max(1, union)
    (photo_w, photo_h), (model_w, model_h) = extent(expected), extent(actual)
    width_ratio, height_ratio = model_w / photo_w, model_h / photo_h

    # Depth runs along the photo's line of sight, which the photo never shows.
    sight = np.array(camera.target) - np.array(camera.position)
    sight /= np.linalg.norm(sight)
    across = np.cross(sight, camera.up)
    across /= np.linalg.norm(across)
    span = np.ptp(mesh.vertices @ np.stack([sight, across]).T, axis=0)
    depth_to_width = float(span[0] / span[1])

    flags: list[str] = []
    advice: list[str] = []
    if iou < SILHOUETTE_MATCH:
        flags.append("silhouette_mismatch")
        advice.append(
            "From the photo's viewpoint the outline differs from the photo. Review the background mask, "
            "or retake the photo with the whole object in frame against a plain background."
        )
    if max(abs(width_ratio - 1), abs(height_ratio - 1)) > PROPORTION_TOLERANCE:
        flags.append("proportions_changed")
        advice.append(
            "Width or height differs from the photo by more than 10%. Enter a measured dimension to fix the "
            "size, and compare with the photo before relying on proportions."
        )
    if depth_to_width < SHALLOW_DEPTH:
        flags.append("possibly_too_shallow")
        advice.append(
            "The model is very shallow front to back. Unless the object really is flat, a side photo or a "
            "measured depth is needed; one photo cannot show depth."
        )
    return Fidelity(
        silhouette_iou=round(iou, 3),
        width_ratio=round(width_ratio, 3),
        height_ratio=round(height_ratio, 3),
        depth_to_width=round(depth_to_width, 3),
        flags=flags,
        advice=advice,
    )
