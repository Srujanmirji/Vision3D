"""Photometric matching and source selection for photo-projected mesh textures."""

from itertools import combinations

import numpy as np

from .texture import to_linear, to_srgb

# Neighbours can move a seam when their preferred source is nearly as good.
PATCH_SCORE_RATIO = 0.88
BLEND_RGB_TOLERANCE = 12 / 255
MIN_GAIN_PAIRS = 64
MAX_GAIN = 1.35


def _gain_between(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, int] | None:
    """Estimate log-linear RGB gain to map a second observation onto the first."""
    reliable = ((a > 0.08) & (a < 0.94) & (b > 0.08) & (b < 0.94)).all(axis=1)
    if reliable.sum() < MIN_GAIN_PAIRS:
        return None
    a, b = to_linear(a[reliable]), to_linear(b[reliable])
    if np.ptp(a, axis=0).max() < 0.05 or np.ptp(b, axis=0).max() < 0.05:
        return None  # A flat region alone cannot distinguish exposure from a false match.
    log_ratio = np.log(a) - np.log(b)
    gain = np.median(log_ratio[::2], axis=0)
    held_out = log_ratio[1::2]
    if np.quantile(np.abs(held_out - gain), 0.75, axis=0).max() > 0.14:
        return None  # The views disagree too much for a global exposure correction.
    offset = np.clip(gain, -np.log(MAX_GAIN), np.log(MAX_GAIN))
    before = np.median(np.linalg.norm(held_out, axis=1))
    after = np.median(np.linalg.norm(held_out - offset, axis=1))
    if after > 0.85 * before + 0.005:
        return None
    return offset, len(held_out)


def exposure_gains(pixels: list[np.ndarray], visible: list[np.ndarray]) -> np.ndarray:
    """Solve bounded exposure and white balance on the overlap graph anchored to the front photo."""
    gains = np.ones((len(pixels), 3), dtype=np.float32)
    edges: list[tuple[int, int, np.ndarray, int]] = []
    for left, right in combinations(range(len(pixels)), 2):
        overlap = visible[left] & visible[right]
        result = _gain_between(pixels[left][overlap], pixels[right][overlap])
        if result is not None:
            edges.append((left, right, *result))

    anchored = {0}
    for _ in pixels:
        for left, right, _, _ in edges:
            if left in anchored or right in anchored:
                anchored.update((left, right))
    if len(anchored) < 2:
        return gains

    rows, targets = [], []
    for left, right, offset, count in edges:
        if left not in anchored:
            continue
        factor = np.sqrt(count)
        row = np.zeros(len(pixels))
        row[left], row[right] = -factor, factor
        rows.append(row)
        targets.append(offset * factor)
    # Omit column zero: the front photo's log gain is fixed at zero.
    solved = np.linalg.lstsq(np.asarray(rows)[:, 1:], np.asarray(targets), rcond=None)[0]
    gains[1:] = np.exp(np.clip(solved, -np.log(MAX_GAIN), np.log(MAX_GAIN)))
    return gains


def patch_sources(scores: np.ndarray, adjacency: np.ndarray) -> np.ndarray:
    """Choose one camera per face and regularise near-ties across neighbouring faces."""
    face_index = np.arange(scores.shape[1])
    strongest = scores.argmax(axis=0)
    best_score = scores[strongest, face_index]
    eligible = (scores >= PATCH_SCORE_RATIO * best_score) & (scores > 0)
    owners = strongest.copy()
    if len(adjacency):
        left, right = adjacency.T
        visible = (best_score[left] > 0) & (best_score[right] > 0)
        left, right = left[visible], right[visible]
        votes = np.zeros_like(scores)
        np.add.at(votes, (strongest[right], left), 1)
        np.add.at(votes, (strongest[left], right), 1)
        quality = scores / np.maximum(best_score, 1e-12)
        owners = (quality + 0.12 * votes * eligible).argmax(axis=0)
    return np.where(best_score > 0, owners, -1)


def agreeing_blend(
    primary: np.ndarray, secondary: np.ndarray, first_score: np.ndarray, second_score: np.ndarray,
) -> np.ndarray:
    """Blend only close colours in linear light, retaining one observation at registration edges."""
    agree = (second_score > 0) & (np.max(np.abs(primary - secondary), axis=1) <= BLEND_RGB_TOLERANCE)
    weights = (second_score[agree] / (first_score[agree] + second_score[agree]))[:, None]
    primary[agree] = to_srgb(to_linear(primary[agree]) * (1 - weights) + to_linear(secondary[agree]) * weights)
    return agree


class TextureSources:
    """Keep the strongest two eligible observations per texel without stacking every view."""

    def __init__(self, size: int) -> None:
        self.primary = np.zeros((size, 3), dtype=np.float32)
        self.secondary = np.zeros_like(self.primary)
        self.first_score = np.zeros(size, dtype=np.float32)
        self.second_score = np.zeros_like(self.first_score)
        self.first_view = np.full(size, -1, dtype=np.int8)
        self.second_view = np.full_like(self.first_view, -1)
        self.primary_facing = np.zeros_like(self.first_score)

    def add(self, view: int, rgb: np.ndarray, score: np.ndarray, facing: np.ndarray) -> None:
        first = score > self.first_score
        second = ~first & (score > self.second_score)
        self.secondary[first] = self.primary[first]
        self.second_score[first] = self.first_score[first]
        self.second_view[first] = self.first_view[first]
        self.secondary[second] = rgb[second]
        self.second_score[second] = score[second]
        self.second_view[second] = view
        self.primary[first] = rgb[first]
        self.first_score[first] = score[first]
        self.primary_facing[first] = facing[first]
        self.first_view[first] = view

    def finish(self) -> set[int]:
        """Composite the final texture in place and report the sources it actually uses."""
        blended = agreeing_blend(self.primary, self.secondary, self.first_score, self.second_score)
        return set(np.unique(self.first_view[self.first_view >= 0]).tolist()) | set(
            np.unique(self.second_view[blended]).tolist()
        )
