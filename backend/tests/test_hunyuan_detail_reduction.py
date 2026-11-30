import numpy as np
import trimesh

from local_hunyuan.detail_reduction import _compatible, accepts_errors, crease_weights, reduce_detail


def test_weights_corners_and_leaves_planar_surface_unweighted() -> None:
    mesh = trimesh.creation.box().subdivide().subdivide()
    crease = crease_weights(mesh)
    on_corner = (np.abs(mesh.vertices) == 0.5).sum(axis=1) == 3
    face_interior = (np.abs(mesh.vertices) == 0.5).sum(axis=1) == 1
    assert on_corner.any() and face_interior.any()
    assert np.all(crease[on_corner] > 0.5)
    assert np.all(crease[face_interior] == 0)


def test_detail_candidate_needs_an_improvement_and_guarded_surface_error() -> None:
    assert accepts_errors(0.001, 0.0006, 0.001, 0.00107, 1)
    assert not accepts_errors(0.001, 0.00099, 0.001, 0.001, 1)
    assert not accepts_errors(0.001, 0.0006, 0.001, 0.0013, 1)
    assert not accepts_errors(0.0, 0.0, 0.001, 0.001, 1)
    assert not accepts_errors(0.001, np.nan, 0.001, 0.001, 1)


def test_rejects_a_candidate_that_loses_a_ring_opening_or_exceeds_budget() -> None:
    ring = trimesh.creation.torus(major_radius=0.5, minor_radius=0.15, major_sections=16, minor_sections=16)
    assert _compatible(ring, ring, ring, len(ring.faces), 1.3)
    assert not _compatible(ring, ring, ring, len(ring.faces) - 1, 1.3)
    closed_shape = trimesh.creation.icosphere(subdivisions=2, radius=0.65)
    assert len(closed_shape.faces) <= len(ring.faces)
    assert not _compatible(closed_shape, ring, ring, len(ring.faces), 1.3)


def test_compares_bounds_to_dense_input_not_a_shrunken_baseline() -> None:
    dense = trimesh.creation.box()
    shrunken = dense.copy()
    shrunken.apply_scale([0.97, 1, 1])
    assert _compatible(dense, shrunken, dense, len(dense.faces), 2)
    assert not _compatible(shrunken, dense, dense, len(dense.faces), 2)


def test_smaller_mesh_skips_reduction() -> None:
    mesh = trimesh.creation.box()

    def unexpected(_: trimesh.Trimesh, __: int) -> trimesh.Trimesh:
        raise AssertionError("A mesh within budget should skip reduction")

    reduced = reduce_detail(mesh, len(mesh.faces), unexpected)
    assert reduced.mesh is mesh and reduced.method == "unchanged"
