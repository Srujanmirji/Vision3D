"""Four-photo mode on SYNTHETIC view sets with exact ground truth (fourviews.mjs renders of complete models).
Runs the production worker (backend/local_hunyuan/multiview.py) and jobs.texture_views, plus single-photo
Hunyuan on the front view alone for comparison. Shape error: mean symmetric surface distance after similarity
alignment to the ground truth, as % of its diagonal.

Usage (repo root): .venv/bin/python verification/quality/fourview_regression.py <hunyuan home> [cases...]"""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))

import trimesh  # noqa: E402

from app.config import Settings  # noqa: E402
from app.hybrid import register  # noqa: E402
from app.jobs import texture_views  # noqa: E402
from app.providers import HUNYUAN_SCRIPT, MULTIVIEW_SCRIPT, hunyuan_env  # noqa: E402

SETS = HERE / "fourview"
TRUTH = HERE / "hybrid-runs"


def load(path: Path) -> trimesh.Trimesh:
    return trimesh.load_scene(path, file_type="glb", process=False).to_mesh()


def main() -> None:
    home = Path(sys.argv[1]).expanduser()
    cases = sys.argv[2:] or sorted(p.name for p in SETS.iterdir() if p.is_dir())
    python = str(home / "venv/bin/python")
    report: dict[str, object] = {}
    for name in cases:
        work = SETS / name / "work"
        shutil.rmtree(work, ignore_errors=True)
        (work / "job").mkdir(parents=True)
        shutil.copytree(SETS / name / "views", work / "views")
        started = time.perf_counter()
        subprocess.run([python, str(MULTIVIEW_SCRIPT), str(work / "views"), str(work / "job" / "shape.glb")],
                       env=hunyuan_env(home), check=True, capture_output=True, timeout=900)
        shape_seconds = time.perf_counter() - started
        started = time.perf_counter()
        info = texture_views(work / "job", work / "views", Settings().max_model)
        texture_seconds = time.perf_counter() - started
        shutil.copy(work / "job" / "model.glb", SETS / f"{name}-fourview.glb")
        subprocess.run([python, str(HUNYUAN_SCRIPT), str(work / "views" / "front-cutout.png"), str(work / "single.glb")],
                       env=hunyuan_env(home), check=True, capture_output=True, timeout=900)
        truth = load(TRUTH / f"{name}.glb")
        _, four_error = register(load(work / "job" / "model.glb"), truth)
        _, single_error = register(load(work / "single.glb"), truth)
        report[name] = {
            "synthetic": True,
            "shape_error_pct_four_photos": round(100 * four_error, 2),
            "shape_error_pct_front_only": round(100 * single_error, 2),
            "shape_seconds_with_load": round(shape_seconds, 1),
            "texture_seconds": round(texture_seconds, 1),
            "multiview": info.multiview.model_dump() if info.multiview else None,
            "triangles": info.triangles,
        }
        print(name, json.dumps(report[name]), flush=True)
    (SETS / "results.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
