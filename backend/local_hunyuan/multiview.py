"""Hunyuan3D-2mv: one shape from front, left, back and right photos. Runs inside LOCAL_HUNYUAN_HOME/venv.

Usage: python multiview.py <views dir> <output.glb>
The views dir holds front.png and any of left.png, back.png, right.png ("left" is a quarter turn to the
photographer's left, showing the object's right side). Optional top.png and bottom.png are texture references.
Each view's background is removed unless the photo
already has transparency, and the cutout is saved as <view>-cutout.png for texturing. Prints one JSON line.
Tencent Hunyuan Community License: not licensed for use in the EU, UK or South Korea."""

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.environ["HUNYUAN_CODE"])

import torch  # noqa: E402
from hy3dgen.rembg import BackgroundRemover  # noqa: E402
from hy3dgen.shapegen import (  # noqa: E402
    DegenerateFaceRemover,
    FaceReducer,
    FloaterRemover,
    Hunyuan3DDiTFlowMatchingPipeline,
)
from PIL import Image  # noqa: E402

VIEWS = ("front", "left", "back", "right")
DETAIL_VIEWS = ("top", "bottom")
STEPS = 30
OCTREE_RESOLUTION = 256
MAX_FACES = 40_000
SEED = 2025


def cutout(path: Path, remover: BackgroundRemover | None) -> tuple[Image.Image, BackgroundRemover | None]:
    with Image.open(path) as image:
        rgba = image.convert("RGBA")
    if rgba.getchannel("A").getextrema()[0] == 255:
        remover = remover or BackgroundRemover()
        rgba = remover(rgba.convert("RGB")).convert("RGBA")
    return rgba, remover


def main() -> None:
    folder, target = Path(sys.argv[1]), sys.argv[2]
    start = time.perf_counter()
    images: dict[str, Image.Image] = {}
    remover = None
    for view in (*VIEWS, *DETAIL_VIEWS):
        if (folder / f"{view}.png").is_file():
            framed, remover = cutout(folder / f"{view}.png", remover)
            framed.save(folder / f"{view}-cutout.png")
            if view in VIEWS:
                images[view] = framed
    if "front" not in images:
        raise SystemExit("front.png is required")
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
        "tencent/Hunyuan3D-2mv",
        subfolder="hunyuan3d-dit-v2-mv",
        use_safetensors=True,
        device=device,
        dtype=torch.float16 if device == "mps" else torch.float32,
    )
    mesh = pipeline(
        image=images,
        num_inference_steps=STEPS,
        octree_resolution=OCTREE_RESOLUTION,
        num_chunks=20_000,
        generator=torch.manual_seed(SEED),
        output_type="trimesh",
    )[0]
    mesh = FaceReducer()(DegenerateFaceRemover()(FloaterRemover()(mesh)), max_facenum=MAX_FACES)
    mesh.export(target)
    print(json.dumps({"seconds": round(time.perf_counter() - start, 2), "views": list(images)}), flush=True)


if __name__ == "__main__":
    main()
