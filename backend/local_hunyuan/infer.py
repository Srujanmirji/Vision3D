"""Hunyuan3D-2mini shape generation for the hybrid step. Runs inside LOCAL_HUNYUAN_HOME/venv.

Usage: python infer.py <framed RGBA cutout.png> <output.glb>
Prints one JSON line: {"seconds": float}. Weights come from scripts/setup-local-hunyuan.sh; nothing is downloaded
during a job (HF_HUB_OFFLINE). Apple silicon uses Metal in half precision; otherwise CPU in single precision.
Tencent Hunyuan Community License: not licensed for use in the EU, UK or South Korea."""

import json
import os
import sys
import time

sys.path.insert(0, os.environ["HUNYUAN_CODE"])

import torch  # noqa: E402
from hy3dgen.shapegen import (  # noqa: E402
    DegenerateFaceRemover,
    FaceReducer,
    FloaterRemover,
    Hunyuan3DDiTFlowMatchingPipeline,
)
from PIL import Image  # noqa: E402

STEPS = 30
OCTREE_RESOLUTION = 256
MAX_FACES = 40_000
SEED = 2025


def main() -> None:
    source, target = sys.argv[1:3]
    start = time.perf_counter()
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
        "tencent/Hunyuan3D-2mini",
        subfolder="hunyuan3d-dit-v2-mini",
        use_safetensors=True,
        device=device,
        dtype=torch.float16 if device == "mps" else torch.float32,
    )
    with Image.open(source) as image:
        cutout = image.convert("RGBA")
    mesh = pipeline(
        image=cutout,
        num_inference_steps=STEPS,
        octree_resolution=OCTREE_RESOLUTION,
        num_chunks=20_000,
        generator=torch.manual_seed(SEED),
        output_type="trimesh",
    )[0]
    mesh = FaceReducer()(DegenerateFaceRemover()(FloaterRemover()(mesh)), max_facenum=MAX_FACES)
    mesh.export(target)
    print(json.dumps({"seconds": round(time.perf_counter() - start, 2)}), flush=True)


if __name__ == "__main__":
    main()
