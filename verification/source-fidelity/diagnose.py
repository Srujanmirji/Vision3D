"""Run the production SF3D path over real photos and owner-supplied generated images, keeping the framed input
and the model, then compare them from the photo's own camera.

Usage (repo root): .venv/bin/python verification/source-fidelity/diagnose.py <out>
Then: node verification/source-fidelity/photo_view.mjs <out> && .venv/bin/python verification/source-fidelity/appearance.py <out>"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.fidelity import compare  # noqa: E402
from app.images import prepare_image  # noqa: E402
from app.mesh import finish_mesh, load_mesh  # noqa: E402
from app.quality import quality_report  # noqa: E402

REAL = HERE.parent / "reconstruction/inputs"
INPUTS = {
    # Real photographs (sources and hashes in verification/reconstruction/inputs/sources.json and the CC0 bottle).
    "chair": ("real", REAL / "furniture.jpg"),
    "shoe": ("real", REAL / "shoes.jpg"),
    "bottle": ("real", HERE.parent / "reconstruction-quality/bottle.jpg"),
    "toy": ("real", REAL / "toys.jpg"),
    "headphones": ("real", REAL / "electronics.jpg"),
    # AI-generated product images supplied by the owner. Not photographs; no real object exists to measure.
    "radio": ("generated", HERE / "inputs/generated/01-retro-radio.png"),
    "sneaker-generated": ("generated", HERE / "inputs/generated/02-red-sneaker.png"),
    "armchair": ("generated", HERE / "inputs/generated/03-green-armchair.png"),
    "suitcase-bag": ("generated", HERE / "inputs/generated/04-blue-suitcase.png"),
    "robot": ("generated", HERE / "inputs/generated/05-toy-robot.png"),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--home", type=Path, default=Path.home() / "vision3d-sf3d")
    out = parser.parse_args().out.resolve()
    home = parser.parse_args().home
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, SF3D_CODE=str(home / "stable-fast-3d"), HF_HUB_OFFLINE="1")
    env.pop("HF_TOKEN", None)
    results: dict[str, object] = {}
    with (out / "worker.log").open("w") as log, subprocess.Popen(
        [str(home / "venv/bin/python"), "-u", str(ROOT / "backend/local_sf3d/infer.py"), "--serve"],
        env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True,
    ) as worker:
        assert worker.stdin and worker.stdout
        if not json.loads(worker.stdout.readline()).get("ready"):
            raise SystemExit("SF3D did not start; see worker.log")
        for name, (kind, source) in INPUTS.items():
            prepare_image(source.read_bytes(), out / f"{name}-source.png")
            request = {"input": str(out / f"{name}-source.png"), "output": str(out / f"{name}-raw.glb"),
                       "remove": True, "photo": str(out / f"{name}-photo.png")}
            worker.stdin.write(json.dumps(request) + "\n")
            worker.stdin.flush()
            reply = json.loads(worker.stdout.readline())
            if not reply.get("ok"):
                results[name] = {"kind": kind, "error": reply.get("error")}
                continue
            info = finish_mesh(out / f"{name}-raw.glb", out / f"{name}.glb", 10_000_000, False)
            mesh = load_mesh(out / f"{name}.glb")
            with Image.open(out / f"{name}-photo.png") as photo:
                fidelity = compare(mesh, photo.getchannel("A"))
            results[name] = {
                "kind": kind,
                "seconds": round(reply["seconds"], 2),
                "triangles": info.triangles,
                "fidelity": fidelity.model_dump(),
                "pca_thickness": round(quality_report(mesh)["estimates"]["smallest_to_largest_pca_extent"], 3),
            }
            print(name, results[name], flush=True)
        worker.stdin.close()
    (out / "diagnosis.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
