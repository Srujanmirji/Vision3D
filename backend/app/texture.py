"""Source-guided texture refinement for single-photo models.

SF3D bakes a de-lit albedo guessed by its network, which drifts far from the photographed colour (a dark olive
fabric came back 2.3x brighter). Here the photo's own pixels are projected onto every texel the photo camera can
see (z-buffer occlusion, facing-angle weight, eroded cutout), and a colour transform fitted on those texels in
linear RGB is applied to the rest, so hidden sides keep the generated detail but the observed colour.
Hidden sides stay generated; nothing here claims to have observed them.
"""

import json
import struct
from io import BytesIO
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image, ImageFilter
from pydantic import BaseModel

from .fidelity import PhotoCamera

MIN_FIT_TEXELS = 500
# Facing cosine where projection starts to count and where it fully replaces the generated colour.
GRAZING, FACING = 0.1, 0.5
DEPTH_TOLERANCE = 0.01
GUTTER_DILATION = 6
MAX_ATLAS = 2048
MATERIALS = 4
KMEANS_STEPS = 12
MIN_CLUSTER = 200
BLEND_LAB = 10.0
MAX_GAIN = 8.0


class TextureReport(BaseModel):
    """Share of texels the photo observes, and mean CIE76 colour difference on well-facing observed texels
    between the photo and the colour without projection, before and after the fitted colour correction."""

    observed_fraction: float
    delta_e_before: float
    delta_e_after: float


def to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (0-1) to CIE L*a*b* with a D65 white."""
    xyz = (
        to_linear(rgb)
        @ np.array([[0.4124, 0.2126, 0.0193], [0.3576, 0.7152, 0.1192], [0.1805, 0.0722, 0.9505]])
        / np.array([0.95047, 1.0, 1.08883])
    )
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack(
        [116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1
    )


def delta_e(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.linalg.norm(to_lab(a) - to_lab(b), axis=-1).mean()) if len(a) else 0.0


RASTER_BATCH = 4_000_000  # grid cells evaluated per vectorised batch


def _rasterize(
    tris: np.ndarray, size: int, slack: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Pixel centres covered by each 2D triangle, vectorised over triangles of similar size.

    Returns rows, cols, the triangle index and its barycentric weights [n, 3] for every covered pixel."""
    low = np.clip(np.floor(tris.min(axis=1)).astype(int), 0, size - 1)
    high = np.clip(np.ceil(tris.max(axis=1)).astype(int), 0, size - 1)
    extent = high - low + 1
    order = np.argsort(extent.max(axis=1))
    out: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
    start = 0
    while start < len(order):
        side = int(extent[order[start]].max())
        stop = start
        while (
            stop < len(order)
            and extent[order[stop]].max() <= side * 2
            and (stop - start + 1) * (side * 2) ** 2 <= RASTER_BATCH
        ):
            stop += 1
        stop = max(stop, start + 1)
        batch = order[start:stop]
        grid = int(extent[batch].max())
        offsets = np.arange(grid)
        xs = low[batch, 0, None, None] + offsets[None, None, :] + 0.5
        ys = low[batch, 1, None, None] + offsets[None, :, None] + 0.5
        t = tris[batch]
        ax, ay, bx, by, cx, cy = (t[:, i, j, None, None] for i in range(3) for j in range(2))
        den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        den = np.where(np.abs(den) < 1e-12, np.nan, den)
        l1 = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / den
        l2 = ((cy - ay) * (xs - cx) + (ax - cx) * (ys - cy)) / den
        l3 = 1 - l1 - l2
        inside = (l1 >= -slack) & (l2 >= -slack) & (l3 >= -slack) & (xs < size) & (ys < size)
        which, gy, gx = np.nonzero(inside)
        out.append(
            (
                ys[which, gy, 0].astype(int),
                xs[which, 0, gx].astype(int),
                batch[which],
                np.stack([l1[which, gy, gx], l2[which, gy, gx], l3[which, gy, gx]], axis=-1),
            )
        )
        start = stop
    if not out:
        empty = np.zeros(0, int)
        return empty, empty, empty, np.zeros((0, 3))
    return tuple(np.concatenate(part) for part in zip(*out, strict=True))  # type: ignore[return-value]


class _Camera:
    def __init__(self, camera: PhotoCamera, size: int) -> None:
        self.position = np.array(camera.position)
        forward = np.array(camera.target) - self.position
        self.forward = forward / np.linalg.norm(forward)
        right = np.cross(self.forward, camera.up)
        self.right = right / np.linalg.norm(right)
        self.up = np.cross(self.right, self.forward)
        self.size = size
        self.focal = (size / 2) / np.tan(np.radians(camera.fov_deg / 2))

    def project(self, points: np.ndarray) -> np.ndarray:
        """Image x, y (pixels) and depth along the view axis."""
        relative = points - self.position
        depth = relative @ self.forward
        return np.stack(
            [
                self.size / 2 + self.focal * (relative @ self.right) / depth,
                self.size / 2 - self.focal * (relative @ self.up) / depth,
                depth,
            ],
            axis=-1,
        )


def _depth_buffer(view: _Camera, projected: np.ndarray, faces: np.ndarray) -> np.ndarray:
    depth = np.full((view.size, view.size), np.inf)
    rows, cols, which, weights = _rasterize(projected[faces][:, :, :2], view.size, 1e-4)
    np.minimum.at(depth, (rows, cols), (weights * projected[faces[which], 2]).sum(axis=1))
    return depth


def _surface_atlas(
    mesh: trimesh.Trimesh, size: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """For every texel a triangle covers: rows, cols, 3D position, face normal and face index."""
    coords = np.asarray(mesh.visual.uv)  # type: ignore[union-attr]
    uv = np.stack([coords[:, 0] * size, (1 - coords[:, 1]) * size], axis=-1)
    rows, cols, which, weights = _rasterize(uv[mesh.faces], size, 0.02)
    points = np.einsum("nk,nkd->nd", weights, mesh.vertices[mesh.faces[which]])
    return rows, cols, points, mesh.face_normals[which], which


def _identity(rgb: np.ndarray) -> np.ndarray:
    return rgb


class MaterialGains:
    """Per-material colour correction: the generated colours are clustered in Lab (fabric, wood, metal...)
    and each cluster gets its own linear-RGB gain, the robust ratio of observed to generated colour on the
    texels the photo sees. A gain keeps the generated shading and detail and cannot extrapolate to black the
    way a free affine fit can. Clusters the photo barely sees fall back to the overall gain; texels between
    clusters blend gains by Lab distance, so material borders stay soft."""

    def __init__(self, centres: np.ndarray, gains: np.ndarray) -> None:
        self.centres, self.gains = centres, gains

    @classmethod
    def fit(cls, generated: np.ndarray, observed: np.ndarray) -> "MaterialGains":
        lab = to_lab(generated)
        rng = np.random.default_rng(0)
        centres = lab[rng.choice(len(lab), size=min(MATERIALS, len(lab)), replace=False)]
        for _ in range(KMEANS_STEPS):
            label = np.argmin(((lab[:, None] - centres[None]) ** 2).sum(-1), axis=1)
            centres = np.array(
                [lab[label == k].mean(0) if (label == k).any() else centres[k] for k in range(len(centres))]
            )
        label = np.argmin(((lab[:, None] - centres[None]) ** 2).sum(-1), axis=1)
        overall = _gain(generated, observed)
        gains = np.array(
            [
                _gain(generated[label == k], observed[label == k])
                if (label == k).sum() >= MIN_CLUSTER
                else overall
                for k in range(len(centres))
            ]
        )
        return cls(centres, gains)

    def __call__(self, rgb: np.ndarray) -> np.ndarray:
        flat = rgb.reshape(-1, 3)
        out = np.empty_like(flat)
        for start in range(0, len(flat), 1 << 18):
            part = flat[start : start + (1 << 18)]
            distance = ((to_lab(part)[:, None] - self.centres[None]) ** 2).sum(-1)
            weight = np.exp(-(distance - distance.min(1, keepdims=True)) / (2 * BLEND_LAB**2))
            gain = (weight @ self.gains) / weight.sum(1, keepdims=True)
            out[start : start + len(part)] = to_srgb(to_linear(part) * gain)
        return out.reshape(rgb.shape)


def _gain(generated: np.ndarray, observed: np.ndarray) -> np.ndarray:
    ratio = np.median(to_linear(observed), axis=0) / np.maximum(np.median(to_linear(generated), axis=0), 1e-4)
    clipped: np.ndarray = np.clip(ratio, 1 / MAX_GAIN, MAX_GAIN)
    return clipped


def _dilate(image: np.ndarray, known: np.ndarray, steps: int) -> np.ndarray:
    """Grow known texels into the gutters so bilinear filtering never reaches stale colour at island edges."""
    image, known = image.copy(), known.copy()
    for _ in range(steps):
        total = np.zeros_like(image)
        count = np.zeros(known.shape)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            shifted = np.roll(known, (dy, dx), axis=(0, 1))
            total += np.roll(image * known[..., None], (dy, dx), axis=(0, 1))
            count += shifted
        grow = ~known & (count > 0)
        image[grow] = total[grow] / count[grow, None]
        known |= grow
    return image


def refine(
    mesh: trimesh.Trimesh,
    texture: Image.Image,
    cutout: Image.Image,
    source: Image.Image,
    camera: PhotoCamera,
    correct_colour: bool = True,
) -> tuple[Image.Image, TextureReport]:
    """Return the refined base-colour atlas. `cutout` is the framed RGBA the model saw; `source` is the same
    framing at equal or higher resolution, used for the projected colour."""
    size = min(MAX_ATLAS, max(texture.width, source.width))
    generated = (
        np.asarray(texture.convert("RGB").resize((size, size), Image.Resampling.BICUBIC), np.float32) / 255
    )
    alpha = cutout.getchannel("A").filter(ImageFilter.MinFilter(5))
    view = _Camera(camera, alpha.width)
    mask = np.asarray(alpha) > 230
    colour = np.asarray(source.convert("RGB"), np.float32) / 255
    scale = source.width / alpha.width

    projected = view.project(mesh.vertices)
    depth = _depth_buffer(view, projected, mesh.faces)
    rows, cols, points, normals, _ = _surface_atlas(mesh, size)
    seen = view.project(points)
    px = np.clip(seen[:, 0].astype(int), 0, view.size - 1)
    py = np.clip(seen[:, 1].astype(int), 0, view.size - 1)
    towards = view.position - points
    facing = (normals * towards).sum(axis=1) / np.linalg.norm(towards, axis=1)
    visible = (seen[:, 2] <= depth[py, px] + DEPTH_TOLERANCE) & mask[py, px] & (facing > GRAZING)
    sx = np.clip((seen[:, 0] * scale).astype(int), 0, source.width - 1)
    sy = np.clip((seen[:, 1] * scale).astype(int), 0, source.height - 1)
    observed = colour[sy, sx]
    before = generated[rows, cols]

    fit = visible & (facing > FACING)
    # A texture whose colours are already corrected (the hybrid's) only needs the projection.
    fitted = correct_colour and fit.sum() >= MIN_FIT_TEXELS
    correct = MaterialGains.fit(before[fit], observed[fit]) if fitted else _identity

    corrected = correct(before)
    weight = (np.clip((facing - GRAZING) / (FACING - GRAZING), 0, 1) * visible)[:, None]
    atlas = correct(generated)
    atlas[rows, cols] = weight * observed + (1 - weight) * corrected
    covered = np.zeros((size, size), bool)
    covered[rows, cols] = True
    atlas = _dilate(atlas, covered, GUTTER_DILATION)

    report = TextureReport(
        observed_fraction=round(float(visible.mean()), 3),
        delta_e_before=round(delta_e(before[fit], observed[fit]), 1),
        delta_e_after=round(delta_e(corrected[fit], observed[fit]), 1),
    )
    return Image.fromarray((np.clip(atlas, 0, 1) * 255 + 0.5).astype(np.uint8)), report


def replace_base_colour(path: Path, image: Image.Image) -> None:
    """Swap the GLB's single base-colour image for `image` (JPEG), relaying the binary chunk in place."""
    raw = path.read_bytes()
    json_length = struct.unpack_from("<I", raw, 12)[0]
    data = json.loads(raw[20 : 20 + json_length])
    binary = raw[20 + json_length + 8 :]
    target = data["textures"][data["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["index"]][
        "source"
    ]
    encoded = BytesIO()
    image.save(encoded, format="JPEG", quality=92)
    chunks: list[bytes] = []
    offset = 0
    for index, view in enumerate(data["bufferViews"]):
        start = view.get("byteOffset", 0)
        payload = binary[start : start + view["byteLength"]]
        if index == data["images"][target]["bufferView"]:
            payload = encoded.getvalue()
            data["images"][target]["mimeType"] = "image/jpeg"
        view["byteOffset"], view["byteLength"] = offset, len(payload)
        payload += b"\0" * (-len(payload) % 4)
        chunks.append(payload)
        offset += len(payload)
    data["buffers"] = [{"byteLength": offset}]
    body = b"".join(chunks)
    header = json.dumps(data, separators=(",", ":")).encode()
    header += b" " * (-len(header) % 4)
    total = 12 + 8 + len(header) + 8 + len(body)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(header), b"JSON")
        + header
        + struct.pack("<I4s", len(body), b"BIN\0")
        + body
    )
    temporary.replace(path)
