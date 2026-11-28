"""Real SF3D inference over the regression inputs through the production path: SF3D, finish_mesh, then
match_photo (photo projection, colour correction, upright pose). Keeps the unrefined baseline for comparison.

Usage (repo root): .venv/bin/python verification/quality/regression.py <out>
Then:  for f in <out>/*.glb; do node verification/quality/views.mjs $f ${f%.glb}-views.jpg; done
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.fidelity import SF3D_CAMERA, compare  # noqa: E402
from app.images import SOURCE_EDGE, SOURCE_NAME, prepare_image  # noqa: E402
from app.jobs import match_photo  # noqa: E402
from app.mesh import finish_mesh, load_mesh  # noqa: E402
from PIL import Image  # noqa: E402

REAL = ROOT / "verification/reconstruction/inputs"
GENERATED = ROOT / "verification/source-fidelity/inputs/generated"
INPUTS = {
    # Real photographs (sources and hashes in verification/reconstruction/inputs/sources.json; CC0 bottle).
    "chair": ("real photo", REAL / "furniture.jpg"),
    "shoe": ("real photo", REAL / "shoes.jpg"),
    "bottle": ("real photo", ROOT / "verification/reconstruction-quality/bottle.jpg"),
    "toy": ("real photo", REAL / "toys.jpg"),
    "headphones": ("real photo", REAL / "electronics.jpg"),
    # AI-generated product images supplied by the owner. Not photographs; no physical object to measure.
    "armchair": ("generated image", GENERATED / "03-green-armchair.png"),
    "radio": ("generated image", GENERATED / "01-retro-radio.png"),
    "sneaker": ("generated image", GENERATED / "02-red-sneaker.png"),
    "suitcase": ("generated image", GENERATED / "04-blue-suitcase.png"),
    "robot": ("generated image", GENERATED / "05-toy-robot.png"),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--home", type=Path, default=Path.home() / "vision3d-sf3d")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, SF3D_CODE=str(args.home / "stable-fast-3d"), HF_HUB_OFFLINE="1")
    env.pop("HF_TOKEN", None)
    results: dict[str, object] = {}
    with (out / "worker.log").open("w") as log, subprocess.Popen(
        [str(args.home / "venv/bin/python"), "-u", str(ROOT / "backend/local_sf3d/infer.py"), "--serve"],
        env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True,
    ) as worker:
        assert worker.stdin and worker.stdout
        if not json.loads(worker.stdout.readline()).get("ready"):
            raise SystemExit("SF3D did not start; see worker.log")
        for name, (kind, path) in INPUTS.items():
            work = out / name
            work.mkdir(exist_ok=True)
            raw = path.read_bytes()
            prepare_image(raw, work / "input.png")
            prepare_image(raw, work / SOURCE_NAME, SOURCE_EDGE)
            request = {"input": str(work / "input.png"), "output": str(work / "raw.glb"), "remove": True,
                       "photo": str(work / "photo.png")}
            worker.stdin.write(json.dumps(request) + "\n")
            worker.stdin.flush()
            reply = json.loads(worker.stdout.readline())
            if not reply.get("ok"):
                results[name] = {"kind": kind, "error": reply.get("error")}
                continue
            info = finish_mesh(work / "raw.glb", work / "model.glb", 10_000_000, False)
            shutil.copy(work / "model.glb", out / f"{name}-baseline.glb")
            with Image.open(work / "photo.png") as photo:
                baseline_iou = compare(load_mesh(work / "model.glb"), photo.getchannel("A"), SF3D_CAMERA)
            started = time.perf_counter()
            refined = match_photo(info, work / "model.glb", work / "photo.png", work / SOURCE_NAME, reply["frame"])
            refine_seconds = time.perf_counter() - started
            shutil.copy(work / "model.glb", out / f"{name}-refined.glb")
            Image.open(work / "photo.png").convert("RGBA").save(out / f"{name}-source.png")
            results[name] = {
                "kind": kind,
                "sf3d_seconds": round(reply["seconds"], 1),
                "frame": reply["frame"],
                "refine_and_pose_seconds": round(refine_seconds, 1),
                "triangles": info.triangles,
                "texture_match": refined.texture_match.model_dump() if refined.texture_match else None,
                "silhouette_iou_baseline": baseline_iou.silhouette_iou,
                "fidelity_after_pose": refined.fidelity.model_dump() if refined.fidelity else None,
                "bounds_extent_after_pose": [round(v, 3) for v in refined.bounds_extent],
            }
            print(name, json.dumps(results[name]), flush=True)
        worker.stdin.close()
    (out / "results.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
