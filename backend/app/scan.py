"""Scan mode: many overlapping photos of one object, reconstructed by Apple Object Capture on this Mac.

The geometry is measured from the photos, not inferred, but its scale is arbitrary unless the owner enters a
real measurement. Smooth single-colour surfaces give Object Capture nothing to match and fail."""

from pathlib import Path

import trimesh

from .mesh import MAX_TRIANGLES
from .schemas import Failure

MIN_PHOTOS = 20
MAX_PHOTOS = 120
SCAN_EDGE = 2048
SCAN_DETAIL = "reduced"


def scan_to_glb(folder: Path, target: Path) -> None:
    """Convert Object Capture's textured OBJ into one GLB with its base-colour texture."""
    found = sorted(folder.glob("*.obj"))
    if len(found) != 1:
        raise Failure("PROVIDER_UNAVAILABLE", "The scan did not produce a model.", 503)
    try:
        mesh = trimesh.load(found[0], force="mesh")
    except (ValueError, OSError) as exc:
        raise Failure("INVALID_MODEL", "The scan output could not be read.") from exc
    if not isinstance(mesh, trimesh.Trimesh) or not 0 < len(mesh.faces) <= MAX_TRIANGLES:
        raise Failure("INVALID_MODEL", "The scan output is empty or over the triangle budget.")
    if not isinstance(mesh.visual, trimesh.visual.TextureVisuals):
        raise Failure("INVALID_MODEL", "The scan output has no texture.")
    mesh.export(target, file_type="glb", include_normals=True)
