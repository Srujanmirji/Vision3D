"""Hybrid step on the regression set through the production code: the real Hunyuan worker script
(backend/local_hunyuan/infer.py) and jobs.apply_hybrid, on copies of the folders regression.py left.

Usage (repo root): .venv/bin/python verification/quality/hybrid_regression.py <hunyuan home> [cases...]
Set REUSE_SHAPES=1 to keep each case's shape.glb from a previous run and rerun only apply_hybrid."""

import json
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.images import SOURCE_NAME  # noqa: E402
from app.jobs import apply_hybrid  # noqa: E402
from app.providers import HUNYUAN_SCRIPT, hunyuan_env  # noqa: E402
from app.schemas import MeshInfo  # noqa: E402
from app.fidelity import SF3D_CAMERA, Fidelity  # noqa: E402
from app.placement import move_camera  # noqa: E402

RUNS = HERE / "runs"
OUT = HERE / "hybrid-runs"


def main() -> None:
    home = Path(sys.argv[1]).expanduser()
    results = json.loads((RUNS / "results.json").read_text())
    cases = sys.argv[2:] or list(results)
    report: dict[str, object] = {}
    for name in cases:
        base = results[name]
        if base["fidelity_after_pose"] and "flat_reconstruction" in base["fidelity_after_pose"]["flags"]:
            report[name] = {"skipped": "flat SF3D result"}
            continue
        work = OUT / name
        kept = work / "shape.glb"
        reuse = os.getenv("REUSE_SHAPES") == "1" and kept.is_file()
        saved = kept.read_bytes() if reuse else None
        shutil.rmtree(work, ignore_errors=True)
        shutil.copytree(RUNS / name, work)
        shutil.copy(RUNS / f"{name}-refined.glb", work / "model.glb")
        raw = (work / "model.glb").read_bytes()
        nodes = json.loads(raw[20 : 20 + struct.unpack_from("<I", raw, 12)[0]])["nodes"]
        pose = [n for n in nodes if n.get("name") == "Vision3D placement"][0]["matrix"]
        camera = move_camera(SF3D_CAMERA, np.array(pose).reshape(4, 4).T)
        baseline = Fidelity.model_validate(base["fidelity_after_pose"])
        info = MeshInfo(vertices=0, triangles=0, bounds_extent=(0, 0, 0), appearance="baked_texture",
                        byte_size=0, photo_camera=camera, fidelity=baseline)
        started = time.perf_counter()
        if saved is not None:
            kept.write_bytes(saved)
        else:
            subprocess.run(
                [str(home / "venv/bin/python"), str(HUNYUAN_SCRIPT), str(work / "photo.png"), str(kept)],
                env=hunyuan_env(home), check=True, capture_output=True, timeout=600,
            )
        hunyuan_seconds = time.perf_counter() - started
        started = time.perf_counter()
        result = apply_hybrid(info, work, work / SOURCE_NAME, base["frame"], Settings().max_model)
        report[name] = {
            "hunyuan_seconds_with_load": None if saved is not None else round(hunyuan_seconds, 1),
            "sf3d_silhouette_iou": baseline.silhouette_iou,
            "bake_seconds": round(time.perf_counter() - started, 1),
            "hybrid": result.hybrid.model_dump() if result.hybrid else None,
            "silhouette_iou": result.fidelity.silhouette_iou if result.fidelity else None,
            "triangles": result.triangles,
        }
        (OUT / f"{name}.glb").unlink(missing_ok=True)
        if result.hybrid:
            shutil.copy(work / "model.glb", OUT / f"{name}.glb")
        print(name, json.dumps(report[name]), flush=True)
    (OUT / "results.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
