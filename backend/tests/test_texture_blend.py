import numpy as np

from app.multiview import Projection, _source_score
from app.texture import to_linear, to_srgb
from app.texture_blend import TextureSources, exposure_gains, patch_sources


def test_oblique_photo_cannot_ghost_across_clear_print() -> None:
    visible = np.array([True, True])
    near_facing = np.array([0.95, 0.95])
    oblique = np.array([0.55, 0.55])
    source = np.array([[0.08, 0.08, 0.08], [0.68, 0.68, 0.68]])
    displaced = np.array([[0.86, 0.86, 0.86], [0.70, 0.70, 0.70]])
    near_view = Projection(visible, source, near_facing)
    far_view = Projection(visible, displaced, oblique)
    normals = np.array([[0, 0, 1], [0, 0, 1]])
    near = _source_score("front", near_view, normals, 1.0)
    far = _source_score("left", far_view, normals, 1.0)
    assert (near > 5 * far).all()
    bake = TextureSources(2)
    bake.add(0, source, near, near_facing)
    bake.add(1, displaced, far, oblique)
    assert bake.finish() == {0, 1}
    np.testing.assert_allclose(bake.primary[0], source[0])
    assert source[1, 0] < bake.primary[1, 0] < displaced[1, 0]


def test_near_tie_joins_a_surface_patch_without_stealing_an_unseen_face() -> None:
    scores = np.array([[1.0, 0.92, 1.0, 0.0], [0.8, 1.0, 0.8, 1.0]])
    owners = patch_sources(scores, np.array([[0, 1], [1, 2], [2, 3]]))
    np.testing.assert_array_equal(owners, [0, 0, 0, 1])


def test_corrects_overlap_with_front_anchor_and_ignores_disconnected_views() -> None:
    values = np.linspace(0.3, 0.7, 256)
    original = np.column_stack((values, values * 0.86, values * 0.90))
    expected = np.array([1.20, 0.89, 1.10])
    changed = to_srgb(to_linear(original) / expected)
    known = np.ones(len(values), dtype=bool)
    missing = np.zeros(len(values), dtype=bool)
    gains = exposure_gains([original, changed, changed], [known, known, missing])
    np.testing.assert_allclose(gains[0], 1.0)
    np.testing.assert_allclose(gains[1], expected, atol=1e-5)
    np.testing.assert_allclose(gains[2], 1.0)
    np.testing.assert_allclose(to_srgb(to_linear(changed) * gains[1]), original, atol=1e-6)


def test_rejects_flat_or_inconsistent_colour_matches() -> None:
    a = np.repeat(np.linspace(0.2, 0.8, 256)[:, None], 3, axis=1)
    visible = np.ones(len(a), dtype=bool)
    np.testing.assert_allclose(exposure_gains([a, a[::-1]], [visible, visible]), 1)
    flat = np.full((len(a), 3), 0.4)
    np.testing.assert_allclose(exposure_gains([flat, flat * 0.8], [visible, visible]), 1)
