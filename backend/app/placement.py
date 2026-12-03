"""Saved front, upright, floor and measured-size settings, baked into the GLB every viewer receives.

The original model file is never changed. The placement is written as a parent node's matrix in a
separate file, so the viewer, downloads and AR all receive identical geometry."""

import json
import math
import struct
from pathlib import Path
from typing import Any, Literal

import numpy as np
import trimesh
from pydantic import BaseModel, Field, field_validator, model_validator

from .fidelity import PhotoCamera

Axis = Literal["width", "height", "depth"]
AXES: dict[Axis, int] = {"width": 0, "height": 1, "depth": 2}
Unit = Literal["mm", "cm", "m", "in"]
MaterialPreset = Literal["default", "matte", "plastic", "metal", "ceramic", "frosted_glass"]
MATERIAL_FACTORS: dict[MaterialPreset, tuple[float, float, float]] = {
    "default": (0.0, 1.0, 1.0),
    "matte": (0.0, 0.92, 1.0),
    "plastic": (0.0, 0.28, 1.0),
    "ceramic": (0.04, 0.16, 1.0),
    "metal": (0.85, 0.24, 1.0),
    "frosted_glass": (0.0, 0.18, 0.68),
}


class Measurement(BaseModel):
    axis: Axis
    meters: float = Field(gt=0.001, le=50)


class Placement(BaseModel):
    """Quaternion (x, y, z, w) applied first, then the measured scale, then the floor offset.

    One measurement scales the model uniformly. With `stretch`, every measured side is matched exactly and
    unmeasured sides take the geometric mean of the measured factors. `unit` is only how sizes are shown."""

    rotation: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)
    on_floor: bool = False
    measurements: list[Measurement] = Field(default_factory=list, max_length=3)
    stretch: bool = False
    unit: Unit = "cm"
    material: MaterialPreset = "default"

    @model_validator(mode="before")
    @classmethod
    def legacy_single_measurement(cls, data: Any) -> Any:
        if isinstance(data, dict) and "measurement" in data:
            data = dict(data)
            single = data.pop("measurement")
            data.setdefault("measurements", [single] if single else [])
        return data

    @model_validator(mode="after")
    def consistent_measurements(self) -> "Placement":
        axes = [m.axis for m in self.measurements]
        if len(set(axes)) != len(axes):
            raise ValueError("measure each side at most once")
        if len(axes) > 1 and not self.stretch:
            raise ValueError("more than one measured side needs independent stretching")
        return self

    @field_validator("rotation")
    @classmethod
    def unit_quaternion(cls, value: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
        norm = math.sqrt(sum(part * part for part in value))
        if not math.isfinite(norm) or abs(norm - 1) > 1e-3:
            raise ValueError("rotation must be a unit quaternion")
        x, y, z, w = (part / norm for part in value)
        return (x, y, z, w)

    @property
    def is_identity(self) -> bool:
        return (
            self.rotation == (0.0, 0.0, 0.0, 1.0)
            and not self.on_floor
            and not self.measurements
            and self.unit == "cm"
            and self.material == "default"
        )

    @property
    def measured_axes(self) -> list[Axis]:
        return [m.axis for m in self.measurements]


def matrix(placement: Placement, vertices: np.ndarray) -> np.ndarray:
    """The 4x4 transform for this placement, given the model's original vertices."""
    x, y, z, w = placement.rotation
    transform = np.identity(4)
    transform[:3, :3] = [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]
    rotated = vertices @ transform[:3, :3].T
    low, high = rotated.min(axis=0), rotated.max(axis=0)
    if placement.measurements:
        span = high - low
        ratios = {AXES[m.axis]: m.meters / span[AXES[m.axis]] for m in placement.measurements}
        uniform = float(np.exp(np.mean(np.log(list(ratios.values())))))
        scale = np.array([ratios.get(axis, uniform) for axis in range(3)])
        transform = np.diag([*scale, 1.0]) @ transform
        low, high = low * scale, high * scale
    if placement.on_floor:
        centre = (low + high) / 2
        transform[:3, 3] = (-centre[0], -low[1], -centre[2])
    return transform


def dimensions(placement: Placement, vertices: np.ndarray) -> tuple[float, float, float]:
    moved = trimesh.transform_points(vertices, matrix(placement, vertices))
    width, height, depth = np.ptp(moved, axis=0)
    return (float(width), float(height), float(depth))


def move_camera(camera: PhotoCamera, transform: np.ndarray) -> PhotoCamera:
    """Express the photo camera in the placed model's coordinates. The field of view is unchanged."""
    position, target = trimesh.transform_points(np.array([camera.position, camera.target]), transform)
    up = transform[:3, :3] @ np.array(camera.up)
    up /= np.linalg.norm(up)
    return PhotoCamera(
        position=(float(position[0]), float(position[1]), float(position[2])),
        target=(float(target[0]), float(target[1]), float(target[2])),
        up=(float(up[0]), float(up[1]), float(up[2])),
        fov_deg=camera.fov_deg,
    )


def write_placed(
    source: Path,
    target: Path,
    transform: np.ndarray,
    material: MaterialPreset = "default",
) -> None:
    """Copy a validated GLB, wrapping the scene's root nodes in one node that carries the transform."""
    raw = source.read_bytes()
    json_length = struct.unpack_from("<I", raw, 12)[0]
    data = json.loads(raw[20 : 20 + json_length])
    binary = raw[20 + json_length :]
    scene = data.get("scene", 0)
    roots = data["scenes"][scene]["nodes"]
    data["nodes"].append({"name": "Vision3D placement", "matrix": transform.T.ravel().tolist(), "children": roots})
    data["scenes"][scene]["nodes"] = [len(data["nodes"]) - 1]
    if material != "default":
        metallic, roughness, alpha = MATERIAL_FACTORS[material]
        materials = data.setdefault("materials", [{"pbrMetallicRoughness": {}}])
        for entry in materials:
            pbr = entry.setdefault("pbrMetallicRoughness", {})
            pbr["metallicFactor"] = metallic
            pbr["roughnessFactor"] = roughness
            if alpha < 1.0:
                base = list(pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0]))
                while len(base) < 4:
                    base.append(1.0)
                base[3] = alpha
                pbr["baseColorFactor"] = base[:4]
                entry["alphaMode"] = "BLEND"
                entry["doubleSided"] = True
    encoded = json.dumps(data, separators=(",", ":")).encode()
    encoded += b" " * (-len(encoded) % 4)
    header = struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(encoded) + len(binary))
    temporary = target.with_suffix(".tmp")
    temporary.write_bytes(header + struct.pack("<I4s", len(encoded), b"JSON") + encoded + binary)
    temporary.replace(target)
