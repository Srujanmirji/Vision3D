"""Bake replacement photos onto a saved multiview mesh in a cancellable local worker."""

import sys
from json import loads
from pathlib import Path

import numpy as np
import trimesh
from numpy.typing import NDArray

from .jobs import texture_views
from .placement import Placement, matrix, write_placed
from .schemas import Failure


def triangle_coordinates(mesh: trimesh.Trimesh) -> NDArray[np.float64]:
    """Compare oriented triangles independently of UV seams and export order."""
    triangles = np.asarray(mesh.triangles, dtype=np.float64)
    first = np.lexsort((triangles[:, :, 2], triangles[:, :, 1], triangles[:, :, 0]), axis=1)[:, :1]
    rotated = np.take_along_axis(triangles, ((first + np.arange(3)) % 3)[:, :, None], axis=1)
    rows = rotated.reshape(-1, 9)
    return np.asarray(rows[np.lexsort(rows.T)], dtype=np.float64)


def rebuild(folder: Path, limit: int) -> None:
    original = trimesh.load_scene(folder.parent / "base.glb", file_type="glb", process=False).to_mesh()
    vertices, inverse = np.unique(original.vertices, axis=0, return_inverse=True)
    shape = trimesh.Trimesh(vertices=vertices, faces=inverse[original.faces], process=False)
    shape.export(folder / "shape.glb")
    try:
        info = texture_views(folder, folder.parent / "views", limit)
    except Failure as exc:
        if exc.error.code == "INVALID_MODEL":
            return
        raise

    model = folder / "model.glb"
    rebuilt = trimesh.load_scene(model, file_type="glb", process=False).to_mesh()
    if not np.array_equal(triangle_coordinates(original), triangle_coordinates(rebuilt)):
        raise RuntimeError("A texture bake changed triangle coordinates")
    placement_path = folder.parent / "placement.json"
    if placement_path.is_file():
        placement = Placement.model_validate(loads(placement_path.read_text())["placement"])
        placed = folder / "model.placed.glb"
        write_placed(model, placed, matrix(placement, original.vertices), placement.material)
        if placed.stat().st_size > limit:
            raise RuntimeError("Placed texture version exceeds byte limit")
    (folder / "info.json").write_text(info.model_dump_json())


if __name__ == "__main__":
    rebuild(Path(sys.argv[1]), int(sys.argv[2]))
