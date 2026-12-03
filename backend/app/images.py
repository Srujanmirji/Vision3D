import base64
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError
from scipy.ndimage import binary_dilation, binary_erosion, label, sobel  # type: ignore[import-untyped]

from local_sf3d.foreground import apply_mask, foreground_box, frame_foreground

from .schemas import Failure, ForegroundPreview
from .texture import to_lab

FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_PIXELS = 25_000_000
MAX_EDGE = 8192
OUTPUT_EDGE = 1024
# A larger copy of the upload, used only to project photo colour onto single-photo textures.
SOURCE_EDGE = 2048
SOURCE_NAME = "source.png"
MAX_MASK_BYTES = 1_100_000


def prepare_image(raw: bytes, output: Path, edge: int = OUTPUT_EDGE) -> None:
    try:
        with Image.open(BytesIO(raw)) as image:
            if (
                image.format not in FORMATS
                or getattr(image, "n_frames", 1) != 1
                or min(image.size) < 16
                or max(image.size) > MAX_EDGE
                or image.width * image.height > MAX_PIXELS
            ):
                raise Failure("INVALID_IMAGE", "Upload a single JPEG, PNG or WebP within image limits.", 422)
            image.verify()
        with Image.open(BytesIO(raw)) as image:
            image.load()
            oriented = ImageOps.exif_transpose(image)
            mode = "RGBA" if "A" in oriented.getbands() or "transparency" in oriented.info else "RGB"
            oriented.thumbnail((edge, edge), Image.Resampling.LANCZOS)
            converted = oriented.convert(mode)
            stripped = Image.frombytes(mode, converted.size, converted.tobytes())
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise Failure("INVALID_IMAGE", "The image could not be decoded.", 422) from exc
    stripped.save(output, format="PNG")


def apply_reviewed_mask(photo: Path, raw: bytes) -> None:
    try:
        with Image.open(photo) as image, Image.open(BytesIO(raw), formats=["PNG"]) as mask:
            if mask.size != image.size or getattr(mask, "n_frames", 1) != 1:
                raise ValueError("Unexpected mask dimensions")
            if "A" in mask.getbands() and mask.getchannel("A").getextrema() != (255, 255):
                raise ValueError("PNG mask must use grayscale values with opaque pixels")
            framed = frame_foreground(apply_mask(image, mask.convert("L")))
        framed.save(photo, format="PNG")
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise Failure("INVALID_MASK", "Use a nonempty PNG mask matching the oriented photo.", 422) from exc


def clear_enclosed_holes(photo: Path, mask_path: Path) -> int:
    """Clear strictly interior background islands (e.g., mug handle or headphone arch openings) in `mask_path`.

    Only removes components completely enclosed inside the eroded foreground silhouette that closely match the
    outer background CIE L*a*b* distribution and have a strong Lab edge gradient along their perimeter.
    Returns the number of cleared hole components."""
    with Image.open(photo) as img_file, Image.open(mask_path) as mask_file:
        rgb = np.asarray(img_file.convert("RGB"), dtype=np.float32) / 255.0
        alpha = np.asarray(mask_file.convert("L"), dtype=np.uint8).copy()

    fg = alpha >= 128
    bg = alpha <= 16
    fg_area = int(fg.sum())
    if fg_area < 256 or int(bg.sum()) < 128:
        return 0

    lab = to_lab(rgb)
    bg_samples = lab[bg]
    bg_median = np.median(bg_samples, axis=0)
    bg_spread = float(np.clip(np.quantile(np.linalg.norm(bg_samples - bg_median, axis=-1), 0.85), 4.5, 11.0))

    interior = binary_erosion(fg, iterations=4)
    if not interior.any():
        return 0

    dist_to_bg = np.linalg.norm(lab - bg_median, axis=-1)
    candidates = interior & (dist_to_bg <= bg_spread + 2.5)
    if not candidates.any():
        return 0

    grad_l = np.hypot(sobel(lab[..., 0], axis=0), sobel(lab[..., 0], axis=1)) / 8.0
    grad_ab = np.hypot(sobel(lab[..., 1], axis=0), sobel(lab[..., 1], axis=1)) / 8.0
    edge_strength = np.maximum(grad_l, grad_ab)

    components, count = label(candidates)
    outer_guard = ~binary_erosion(fg, iterations=2)
    cleared = 0
    for comp_id in range(1, int(count) + 1):
        region = components == comp_id
        area = int(region.sum())
        if not (max(16, int(fg_area * 0.0008)) <= area <= int(fg_area * 0.28)):
            continue
        if (region & outer_guard).any():
            continue
        rim = binary_dilation(region, iterations=2) & ~region
        if not rim.any() or float(np.median(edge_strength[rim])) < 3.5:
            continue
        alpha[region] = 0
        soft_rim = binary_dilation(region, iterations=1) & ~region
        alpha[soft_rim] = np.minimum(alpha[soft_rim], 96)
        cleared += 1

    if cleared > 0:
        Image.fromarray(alpha, mode="L").save(mask_path, format="PNG")
    return cleared


def foreground_preview(photo: Path, mask_path: Path) -> ForegroundPreview:
    def png_data(image: Image.Image) -> str:
        data = BytesIO()
        image.save(data, format="PNG")
        return base64.b64encode(data.getvalue()).decode("ascii")

    with Image.open(photo) as image, Image.open(mask_path) as mask:
        try:
            cutout = apply_mask(image, mask)
            box = foreground_box(mask)
        except ValueError as exc:
            raise Failure("EMPTY_FOREGROUND", "No clear foreground found. Try a simpler background.", 422) from exc
        return ForegroundPreview(
            width=image.width, height=image.height, crop=box,
            mask_png=png_data(mask), cutout_png=png_data(cutout),
        )
