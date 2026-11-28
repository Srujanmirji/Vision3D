"""Hunyuan3D-2mini shape generation (Tencent Hunyuan Community License; excludes the EU, UK and South
Korea) on the regression set's framed cutouts. Its texture stage needs CUDA rasterisers, so only shape runs
here. ~/vision3d-bench/venv/bin/python run_hunyuan.py <cutout dir> <out dir> [steps]"""

import json
import resource
import sys
import time
from pathlib import Path

import torch
from PIL import Image

sys.path.insert(0, str(Path.home() / "vision3d-bench/Hunyuan3D-2"))
from hy3dgen.shapegen import FaceReducer, FloaterRemover, DegenerateFaceRemover  # noqa: E402
from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline  # noqa: E402

source, out = Path(sys.argv[1]), Path(sys.argv[2])
steps = int(sys.argv[3]) if len(sys.argv) > 3 else 30
out.mkdir(parents=True, exist_ok=True)
device = "mps" if torch.backends.mps.is_available() else "cpu"
start = time.perf_counter()
pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
    "tencent/Hunyuan3D-2mini", subfolder="hunyuan3d-dit-v2-mini", use_safetensors=True, device=device,
    dtype=torch.float16 if device == "mps" else torch.float32,
)
results = {"load_seconds": round(time.perf_counter() - start, 1), "device": device, "steps": steps}
for cutout in sorted(source.glob("*-source.png")):
    name = cutout.name.removesuffix("-source.png")
    image = Image.open(cutout).convert("RGBA")
    started = time.perf_counter()
    mesh = pipeline(image=image, num_inference_steps=steps, octree_resolution=256, num_chunks=20000,
                    generator=torch.manual_seed(2025), output_type="trimesh")[0]
    for clean in (FloaterRemover(), DegenerateFaceRemover(), FaceReducer()):
        mesh = clean(mesh)
    seconds = time.perf_counter() - started
    mesh.export(out / f"{name}.glb")
    results[name] = {"seconds": round(seconds, 1), "triangles": len(mesh.faces)}
    print(name, results[name], flush=True)
results["peak_rss_mb"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 2**20
(out / "results.json").write_text(json.dumps(results, indent=2) + "\n")
