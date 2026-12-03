"""Specular highlight and reflection suppression in CIE L*a*b* and linear RGB.

Glossy plastic, glass, ceramic and lacquered packaging produce localized mirror highlights where lightness spikes
and chroma collapses toward white, while printed white labels remain broad, sharp-edged regions over neutral stock.
This module attenuates specular peaks toward surrounding diffuse chromaticity and lightness without blurring text."""

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, uniform_filter  # type: ignore[import-untyped]

from .texture import to_lab, to_linear, to_srgb

WINDOW = 21
CHROMA_FLOOR = 10.0
GLARE_L_MIN = 78.0


def from_lab(lab: np.ndarray) -> np.ndarray:
    """CIE L*a*b* (D65) back to clipped sRGB in [0, 1]."""
    fy = (lab[..., 0] + 16.0) / 116.0
    fx = fy + lab[..., 1] / 500.0
    fz = fy - lab[..., 2] / 200.0

    def inv(t: np.ndarray) -> np.ndarray:
        return np.where(t > 6.0 / 29.0, t**3, (t - 16.0 / 116.0) / 7.787)

    xyz = np.stack([inv(fx) * 0.95047, inv(fy) * 1.0, inv(fz) * 1.08883], axis=-1)
    linear = xyz @ np.array(
        [
            [3.2406, -0.9689, 0.0557],
            [-1.5372, 1.8758, -0.2040],
            [-0.4986, 0.0415, 1.0570],
        ]
    )
    return to_srgb(np.clip(linear, 0.0, 1.0))


def _masked_local_mean(channel: np.ndarray, valid: np.ndarray, size: int) -> np.ndarray:
    num = uniform_filter(channel * valid, size=size, mode="nearest")
    den = np.maximum(uniform_filter(valid, size=size, mode="nearest"), 1e-5)
    result: np.ndarray = num / den
    return result


def suppress_glare_srgb(rgb: np.ndarray, mask: np.ndarray | None = None) -> np.ndarray:
    """Attenuate localized specular glare on an sRGB float32 image in [0, 1]."""
    clipped = np.clip(np.asarray(rgb, dtype=np.float32), 0.0, 1.0)
    h, w = clipped.shape[:2]
    if h < 8 or w < 8:
        return clipped
    fg = np.ones((h, w), dtype=np.float32) if mask is None else mask.astype(np.float32)
    if float(fg.sum()) < 32:
        return clipped

    lab = to_lab(clipped)
    lightness = lab[..., 0]
    a_ch = lab[..., 1]
    b_ch = lab[..., 2]
    chroma = np.hypot(a_ch, b_ch)

    # Exclude extreme bright saturated glare from the diffuse neighbourhood estimate itself.
    non_glare = fg * ((lightness < 88.0) | (chroma > 18.0)).astype(np.float32)
    weights = np.where(uniform_filter(non_glare, size=WINDOW, mode="nearest") > 0.08, non_glare, fg)

    win = min(WINDOW, max(5, min(h, w) // 3 * 2 + 1))
    local_l = _masked_local_mean(lightness, weights, win)
    local_a = _masked_local_mean(a_ch, weights, win)
    local_b = _masked_local_mean(b_ch, weights, win)
    local_c = np.hypot(local_a, local_b)

    # Case 1: dielectric highlight over a coloured surface (lightness jump + chroma drop).
    l_excess_colour = np.clip((lightness - np.maximum(GLARE_L_MIN, local_l + 12.0)) / 16.0, 0.0, 1.0)
    c_drop = np.clip((0.55 * local_c - chroma) / np.maximum(0.35 * local_c, 4.0), 0.0, 1.0)
    coloured_glare = l_excess_colour * c_drop * (local_c >= CHROMA_FLOOR)

    # Case 2: mirror streak over a dark/mid-tone neutral glossy surface.
    neutral_glare = (
        np.clip((lightness - np.maximum(82.0, local_l + 22.0)) / 14.0, 0.0, 1.0)
        * (local_l <= 65.0)
        * (chroma <= 10.0)
    )

    strength = np.clip(np.maximum(coloured_glare, neutral_glare) * fg, 0.0, 1.0)
    if float(strength.max()) < 0.05:
        return clipped
    smooth_w = np.clip(gaussian_filter(strength, sigma=1.1) * fg, 0.0, 0.92)

    target_l = local_l + 0.22 * np.maximum(lightness - local_l, 0.0)
    repaired_lab = np.stack(
        [
            (1.0 - smooth_w) * lightness + smooth_w * target_l,
            (1.0 - smooth_w) * a_ch + smooth_w * local_a,
            (1.0 - smooth_w) * b_ch + smooth_w * local_b,
        ],
        axis=-1,
    )
    repaired = from_lab(repaired_lab)
    out: np.ndarray = np.where(fg[..., None] > 0.5, repaired, clipped).astype(np.float32)
    return out


def glare_confidence(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Per-pixel specular glare confidence in [0, 1] used to down-weight shiny views in multiview baking."""
    fg = alpha.astype(np.float32)
    if float(fg.sum()) < 32:
        return np.zeros(alpha.shape, dtype=np.float32)
    lab = to_lab(np.clip(rgb, 0.0, 1.0))
    lightness = lab[..., 0]
    chroma = np.hypot(lab[..., 1], lab[..., 2])
    win = min(WINDOW, max(5, min(alpha.shape) // 4 * 2 + 1))
    local_l = _masked_local_mean(lightness, fg, win)
    local_c = _masked_local_mean(chroma, fg, win)
    spike = np.clip((lightness - np.maximum(82.0, local_l + 14.0)) / 16.0, 0.0, 1.0)
    desat = np.where(local_c >= CHROMA_FLOOR, np.clip((0.6 * local_c - chroma) / np.maximum(0.4 * local_c, 4.0), 0.0, 1.0), 0.7)
    result: np.ndarray = (spike * desat * fg).astype(np.float32)
    return result


def delight_pil(image: Image.Image) -> Image.Image:
    """Return a copy of `image` (RGB or RGBA) with localized specular glare suppressed."""
    has_alpha = "A" in image.getbands()
    rgba = np.asarray(image.convert("RGBA"), dtype=np.float32)
    rgb = rgba[..., :3] / 255.0
    mask = (rgba[..., 3] > 32) if has_alpha else None
    cleaned = (np.clip(suppress_glare_srgb(rgb, mask), 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    if has_alpha:
        out = np.dstack([cleaned, rgba[..., 3].astype(np.uint8)])
        return Image.fromarray(out, mode="RGBA")
    return Image.fromarray(cleaned, mode="RGB")


def blend_diffuse_linear(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Conservative diffuse combination helper in linear light."""
    return to_srgb(np.minimum(to_linear(a), to_linear(b)))
