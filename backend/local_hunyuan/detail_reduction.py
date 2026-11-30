"""Allocate the existing Hunyuan triangle budget to geometric detail."""

from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module
from types import ModuleType

import numpy as np
import trimesh

DETAIL_STRENGTH = 2.0
MIN_CREASE_SCORE = 0.1
MIN_DETAIL_SAMPLES = 16


@dataclass(frozen=True)
class Reduction:
    mesh: trimesh.Trimesh
    method: str


def crease_weights(mesh: trimesh.Trimesh) -> np.ndarray:
    """Give the strongest penalty to folds and discount very short, potentially noisy edges."""
    scores = np.zeros(len(mesh.vertices))
    edges = mesh.face_adjacency_edges
    if len(edges):
        crease = np.clip((mesh.face_adjacency_angles - np.radians(15)) / np.radians(55), 0, 1)
        lengths = np.linalg.norm(mesh.vertices[edges[:, 0]] - mesh.vertices[edges[:, 1]], axis=1)
        crease *= np.clip(lengths / max(float(np.median(lengths)), 1e-8), 0, 1)
        np.maximum.at(scores, edges.ravel(), np.repeat(crease, 2))
    return scores


def accepts_errors(
    baseline_detail: float, candidate_detail: float, baseline_surface: float, candidate_surface: float, diagonal: float,
) -> bool:
    return (
        baseline_detail > 0
        and 0 <= candidate_detail <= baseline_detail * 0.9
        and 0 <= candidate_surface <= baseline_surface * 1.1 + diagonal * 1e-6
    )


def _compatible(
    candidate: trimesh.Trimesh, baseline: trimesh.Trimesh, dense: trimesh.Trimesh, budget: int, diagonal: float,
) -> bool:
    return bool(
        0 < len(candidate.faces) <= budget
        and np.isfinite(candidate.vertices).all()
        and (candidate.area_faces > 0).all()
        and candidate.euler_number == baseline.euler_number
        and candidate.body_count == baseline.body_count
        and candidate.is_watertight == baseline.is_watertight
        and np.max(np.abs(candidate.bounds - dense.bounds)) <= diagonal * 0.001
    )


def _weighted_reduce(ml: ModuleType, mesh: trimesh.Trimesh, quality: np.ndarray, budget: int) -> trimesh.Trimesh:
    meshes = ml.MeshSet()
    meshes.add_mesh(ml.Mesh(vertex_matrix=mesh.vertices, face_matrix=mesh.faces, v_scalar_array=quality))
    # Same topology, normal and boundary settings as Hunyuan's FaceReducer.
    meshes.apply_filter(
        "meshing_decimation_quadric_edge_collapse",
        targetfacenum=budget, qualitythr=1.0, preserveboundary=True, boundaryweight=3,
        preservenormal=True, preservetopology=True, autoclean=True, qualityweight=True,
    )
    result = meshes.current_mesh()
    vertices = np.array(result.vertex_matrix())
    faces = np.array(result.face_matrix())
    return trimesh.Trimesh(vertices=vertices, faces=faces, process=False)


def _surface_error(ml: ModuleType, points: np.ndarray, mesh: trimesh.Trimesh) -> float:
    meshes = ml.MeshSet()
    meshes.add_mesh(ml.Mesh(vertex_matrix=points), "probes")
    meshes.add_mesh(ml.Mesh(vertex_matrix=mesh.vertices, face_matrix=mesh.faces), "candidate")
    measured = meshes.apply_filter(
        "get_hausdorff_distance", sampledmesh=0, targetmesh=1, samplenum=len(points),
        samplevert=True, sampleface=False, maxdist=ml.PercentageValue(100),
    )
    rms = float(measured["RMS"])
    if int(measured["n_samples"]) != len(points) or not np.isfinite(rms):
        raise ValueError("The reducer could not evaluate every surface probe")
    return rms


def reduce_detail(
    mesh: trimesh.Trimesh, budget: int, baseline_reduce: Callable[[trimesh.Trimesh, int], trimesh.Trimesh],
) -> Reduction:
    """Use the detail candidate only when it preserves topology and measurably improves crease fit."""
    if len(mesh.faces) <= budget:
        return Reduction(mesh, "unchanged")
    baseline = baseline_reduce(mesh, budget)
    weights = crease_weights(mesh)
    detail_vertices = np.flatnonzero(weights > MIN_CREASE_SCORE)
    if len(detail_vertices) < MIN_DETAIL_SAMPLES:
        return Reduction(baseline, "baseline")
    diagonal = float(np.linalg.norm(mesh.extents))
    try:
        ml = import_module("pymeshlab")
    except ImportError:
        return Reduction(baseline, "baseline_import")
    try:
        candidate = _weighted_reduce(ml, mesh, weights * DETAIL_STRENGTH, budget)
        if not _compatible(candidate, baseline, mesh, budget, diagonal):
            return Reduction(baseline, "baseline_topology")
        rng = np.random.default_rng(0)
        if len(detail_vertices) > 4000:
            detail_vertices = rng.choice(detail_vertices, 4000, replace=False)
        detail = mesh.vertices[detail_vertices]
        surface, _ = trimesh.sample.sample_surface(mesh, 6000, seed=0)
        if accepts_errors(
            _surface_error(ml, detail, baseline), _surface_error(ml, detail, candidate),
            _surface_error(ml, surface, baseline), _surface_error(ml, surface, candidate), diagonal,
        ):
            return Reduction(candidate, "detail")
    except (ml.PyMeshLabException, ValueError, RuntimeError) as failure:
        # PyMeshLab can reject imported topology or produce incomplete measurements. The upstream
        # reducer already succeeded, so retain it and record why the optional path was discarded.
        return Reduction(baseline, f"baseline_{type(failure).__name__}")
    return Reduction(baseline, "baseline_quality")
