"""Stand a single-photo model upright and turn the photographed side to face +Z.

SF3D returns the object in its photo camera's frame, so a product shot from above at three-quarters comes back
pitched and yawed, with the hidden back facing the viewer's default front. Down is the largest flat face of the
convex hull the object can rest on near the camera's down; the yaw aligns the footprint's minimum-area rectangle
with the axes and picks the quarter turn that points the photographed side at +Z.
"""

import numpy as np
import trimesh

from .fidelity import PhotoCamera

MAX_TILT_DEG = 60.0
# Smallest-to-largest principal extent below which a result is a sheet, not a solid (regression set: a
# failed toy photo gave 0.105; every usable result was 0.27 or more).
FLAT_LIMIT = 0.15
COPLANAR_DEG = 3.0


def flatness(mesh: trimesh.Trimesh) -> float:
    """Smallest over largest extent along the principal axes of the surface points."""
    points = mesh.vertices - mesh.vertices.mean(axis=0)
    _, _, axes = np.linalg.svd(points, full_matrices=False)
    extents = np.ptp(points @ axes.T, axis=0)
    return float(extents.min() / max(extents.max(), 1e-12))


def _axis_angle(axis: np.ndarray, angle: float) -> np.ndarray:
    """3x3 rotation about `axis` by `angle` radians (Rodrigues)."""
    x, y, z = axis / np.linalg.norm(axis)
    cross = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]])
    rotation: np.ndarray = np.eye(3) + np.sin(angle) * cross + (1 - np.cos(angle)) * cross @ cross
    return rotation


def _rotation_between(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    axis, cos = np.cross(a, b), float(a @ b)
    if np.linalg.norm(axis) < 1e-9:
        if cos > 0:
            return np.eye(3)
        return _axis_angle(np.cross(a, [1.0, 0.0, 0.0] if abs(a[0]) < 0.9 else [0.0, 0.0, 1.0]), np.pi)
    return _axis_angle(axis, float(np.arctan2(np.linalg.norm(axis), cos)))


def footprint_angle(points: np.ndarray) -> float:
    """Angle (radians, about +Y) of the minimum-area rectangle around the XZ footprint of `points`.
    Candidate angles are the hull's edge directions; the minimum-area rectangle has a side on one of them."""
    flat = points[:, [0, 2]]
    hull = trimesh.convex.hull_points(flat) if len(flat) > 2 else flat  # type: ignore[no-untyped-call]
    edges = np.diff(np.vstack([hull, hull[:1]]), axis=0)
    candidates = np.unique(np.round(np.mod(np.arctan2(edges[:, 1], edges[:, 0]), np.pi / 2), 6))
    best, best_area = 0.0, np.inf
    for angle in candidates:
        c, s = np.cos(angle), np.sin(angle)
        turned = flat @ np.array([[c, -s], [s, c]])
        area = float(np.prod(np.ptp(turned, axis=0)))
        if area < best_area:
            best, best_area = float(angle), area
    return best


def upright_axis(mesh: trimesh.Trimesh, prior: np.ndarray) -> np.ndarray:
    """Up direction (model coordinates) the object rests on: the largest flat face of its convex hull whose
    downward normal is within MAX_TILT_DEG of `-prior`. Coplanar hull triangles are pooled by normal."""
    hull = mesh.convex_hull
    normals, areas = hull.face_normals, hull.area_faces
    downward = normals @ -prior > np.cos(np.radians(MAX_TILT_DEG))
    if not downward.any():
        return prior
    candidates = normals[downward]
    pooled = (candidates @ normals.T > np.cos(np.radians(COPLANAR_DEG))) @ areas
    return np.asarray(-candidates[int(np.argmax(pooled))], float)


def canonical_pose(mesh: trimesh.Trimesh, camera: PhotoCamera) -> np.ndarray:
    """4x4 transform: upright (+Y), photographed side towards +Z, bounds centred on the origin."""
    prior = np.array(camera.up, float)
    stand = _rotation_between(upright_axis(mesh, prior / np.linalg.norm(prior)), np.array([0.0, 1.0, 0.0]))
    hull = mesh.convex_hull.vertices @ stand.T
    angle = footprint_angle(hull)
    sight = stand @ (np.array(camera.position) - mesh.bounds.mean(axis=0))
    best: np.ndarray = np.eye(3)
    best_alignment = -np.inf
    for quarter in range(4):
        # Rotation about +Y by -(angle + k*90deg) in the XZ plane.
        turn = _axis_angle(np.array([0.0, 1.0, 0.0]), angle + quarter * np.pi / 2)
        towards = turn @ sight
        alignment = towards[2] / max(np.hypot(towards[0], towards[2]), 1e-9)
        if alignment > best_alignment:
            best, best_alignment = turn, alignment
    rotation = best @ stand
    transform = np.eye(4)
    transform[:3, :3] = rotation
    rotated = mesh.vertices @ rotation.T
    transform[:3, 3] = -(rotated.min(axis=0) + rotated.max(axis=0)) / 2
    return transform
