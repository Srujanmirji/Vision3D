"""TripoSR (MIT) on the regression set's framed cutouts. Run with the bench venv:
~/vision3d-bench/venv/bin/python run_triposr.py <cutout dir> <out dir>
torchmcubes does not build on this Mac, so marching cubes uses scikit-image (same isosurface, CPU)."""

import json
import resource
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from skimage.measure import marching_cubes

sys.path.insert(0, str(Path.home() / "vision3d-bench/TripoSR"))
import types  # noqa: E402


def skimage_mc(level: torch.Tensor, threshold: float) -> tuple[torch.Tensor, torch.Tensor]:
    verts, faces, _, _ = marching_cubes(level.cpu().numpy(), threshold)
    # torchmcubes returns vertices as (k, j, i) of the grid; TripoSR reverses them back, so match that order.
    return torch.from_numpy(verts[:, ::-1].copy()).float(), torch.from_numpy(faces.copy()).long()


stub = types.ModuleType("torchmcubes")
stub.marching_cubes = skimage_mc  # type: ignore[attr-defined]
sys.modules["torchmcubes"] = stub
from tsr.system import TSR  # noqa: E402

source, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
device = "mps" if torch.backends.mps.is_available() else "cpu"
start = time.perf_counter()
model = TSR.from_pretrained("stabilityai/TripoSR", config_name="config.yaml", weight_name="model.ckpt")
model.renderer.set_chunk_size(8192)
model.to(device)
results = {"load_seconds": round(time.perf_counter() - start, 1), "device": device}
for cutout in sorted(source.glob("*-source.png")):
    name = cutout.name.removesuffix("-source.png")
    rgba = np.asarray(Image.open(cutout).convert("RGBA")).astype(np.float32) / 255
    rgb = rgba[..., :3] * rgba[..., 3:] + 0.5 * (1 - rgba[..., 3:])
    image = Image.fromarray((rgb * 255).astype(np.uint8))
    started = time.perf_counter()
    with torch.no_grad():
        codes = model([image], device=device)
        mesh = model.extract_mesh(codes, True, resolution=256)[0]
    seconds = time.perf_counter() - started
    mesh.export(out / f"{name}.glb")
    results[name] = {"seconds": round(seconds, 1), "triangles": len(mesh.faces)}
    print(name, results[name], flush=True)
results["peak_rss_mb"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 2**20
(out / "results.json").write_text(json.dumps(results, indent=2) + "\n")
