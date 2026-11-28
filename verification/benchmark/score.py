"""Score image-to-3D candidates on identical framed cutouts, identically for every engine.

Each engine has its own camera convention, so the outline overlap (IoU) is the best over the 24 axis-aligned
orientations, after fitting scale and centre to the photo outline (orthographic projection). It measures how
well the visible outline is reproduced, not hidden sides, which need the six-view renders to judge.
Usage (repo root): .venv/bin/python verification/benchmark/score.py <cutout dir> <engine>=<glb dir> ...
"""

import itertools
import json
import sys
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.pose import flatness  # noqa: E402

SIZE = 256


def rotations() -> list[np.ndarray]:
    found = []
    for perm in itertools.permutations(range(3)):
        for signs in itertools.product((1, -1), repeat=3):
            matrix = np.zeros((3, 3))
            for row, (col, sign) in enumerate(zip(perm, signs, strict=True)):
                matrix[row, col] = sign
            if np.linalg.det(matrix) > 0:
                found.append(matrix)
    return found


def silhouette(points: np.ndarray, faces: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    xy = points[:, :2] * [1, -1]
    low, high = xy.min(0), xy.max(0)
    left, top, right, bottom = box
    scale = (bottom - top) / max(high[1] - low[1], 1e-9)
    centre = (low + high) / 2
    pixels = (xy - centre) * scale + [(left + right) / 2, (top + bottom) / 2]
    canvas = Image.new("L", (SIZE, SIZE))
    draw = ImageDraw.Draw(canvas)
    for a, b, c in faces:
        draw.polygon([tuple(pixels[a]), tuple(pixels[b]), tuple(pixels[c])], fill=255)
    return np.asarray(canvas) > 0


def best_iou(mesh: trimesh.Trimesh, alpha: np.ndarray) -> float:
    rows, cols = np.nonzero(alpha)
    box = (cols.min(), rows.min(), cols.max(), rows.max())
    faces = mesh.faces[:: max(1, len(mesh.faces) // 40000)]
    best = 0.0
    for rotation in rotations():
        mask = silhouette(mesh.vertices @ rotation.T, faces, box)
        best = max(best, float((mask & alpha).sum() / max((mask | alpha).sum(), 1)))
    return round(best, 3)


def main() -> None:
    cutouts = Path(sys.argv[1])
    engines = dict(arg.split("=", 1) for arg in sys.argv[2:])
    table: dict[str, dict[str, object]] = {}
    for cutout in sorted(cutouts.glob("*-source.png")):
        name = cutout.name.removesuffix("-source.png")
        alpha = np.asarray(Image.open(cutout).convert("RGBA").getchannel("A").resize((SIZE, SIZE))) > 127
        for engine, folder in engines.items():
            path = Path(folder) / f"{name}.glb"
            if not path.is_file():
                continue
            mesh = trimesh.load_scene(path, file_type="glb", process=False).to_mesh()
            table.setdefault(name, {})[engine] = {
                "iou": best_iou(mesh, alpha),
                "flatness": round(flatness(mesh), 3),
                "triangles": len(mesh.faces),
            }
        print(name, json.dumps(table.get(name)), flush=True)
    Path(cutouts.parent / "benchmark-scores.json").write_text(json.dumps(table, indent=2) + "\n")


if __name__ == "__main__":
    main()
