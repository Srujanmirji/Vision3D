"""Align a reconstruction to its ground-truth mesh (similarity ICP) and report surface distance as % of the
reference bounding-box diagonal. Run with a Python that has trimesh and scipy (the SF3D venv).
Usage: geometry.py <reference.glb> <candidate.glb|obj> ..."""
import itertools, json, sys
import numpy as np, trimesh
from scipy.spatial import cKDTree

def points(path, n=20000):
    mesh = trimesh.load(path, force="mesh")
    return trimesh.sample.sample_surface(mesh, n, seed=0)[0]

def normalise(p):
    lo, hi = p.min(0), p.max(0)
    return (p - (lo + hi) / 2) / np.linalg.norm(hi - lo)

def rotations():
    for perm in itertools.permutations(range(3)):
        for signs in itertools.product((1, -1), repeat=3):
            m = np.zeros((3, 3)); m[range(3), perm] = signs
            if np.linalg.det(m) > 0:
                yield m

ref = normalise(points(sys.argv[1])); tree = cKDTree(ref)
out = {}
for path in sys.argv[2:]:
    cand = normalise(points(path)); best = None
    for r in rotations():
        _, moved, cost = trimesh.registration.icp(cand @ r.T, ref, scale=True, max_iterations=60)
        if best is None or cost < best[1]:
            best = (moved, cost)
    moved = best[0]
    d_ref = cKDTree(moved).query(ref)[0]; d_cand = tree.query(moved)[0]
    out[path.split("/")[-1]] = {
        "chamfer_mean_pct": round(100 * (d_ref.mean() + d_cand.mean()) / 2, 2),
        "reference_coverage_p90_pct": round(100 * np.percentile(d_ref, 90), 2),
    }
print(json.dumps(out))
