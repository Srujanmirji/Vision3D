"""Multi-format 3D asset export (OBJ+MTL zip, repaired binary STL, and UV-preserving LOD decimation)."""

import zipfile
from io import BytesIO
from pathlib import Path
from typing import Literal

import fast_simplification  # type: ignore[import-untyped]
import numpy as np
import scipy.spatial  # type: ignore[import-untyped]
import trimesh
import xatlas  # type: ignore[import-not-found]
from PIL import Image

from .schemas import Failure
from .texture import _dilate, _surface_atlas

ExportFormat = Literal["glb", "obj", "stl"]
LOD_MIN_TRIANGLES = 500
LOD_MAX_TRIANGLES = 100_000
SAMPLE_DENSITY = 80_000
ATLAS_SIZE = 1024
GUTTER_STEPS = 4


def _load_textured_scene_mesh(path: Path) -> tuple[trimesh.Trimesh, Image.Image | None, float, float]:
    """Load the served GLB (applying node placement matrices) and extract its base-colour texture if present."""
    try:
        scene = trimesh.load_scene(path, file_type="glb", process=False)
        mesh: trimesh.Trimesh = scene.to_mesh()
    except Exception as exc:
        raise Failure("INVALID_MODEL", "The model could not be loaded for export.") from exc
    if not len(mesh.faces) or not np.isfinite(mesh.vertices).all():
        raise Failure("INVALID_MODEL", "The model contains no valid exportable triangles.")
    material = getattr(mesh.visual, "material", None)
    base_tex = getattr(material, "baseColorTexture", None)
    texture = base_tex.convert("RGB") if isinstance(base_tex, Image.Image) else None
    metallic = float(getattr(material, "metallicFactor", 0.0) or 0.0)
    roughness = float(getattr(material, "roughnessFactor", 0.8) or 0.8)
    return mesh, texture, metallic, roughness


def _sample_textured_points(mesh: trimesh.Trimesh, texture: Image.Image) -> tuple[np.ndarray, np.ndarray]:
    """Sample 3D surface positions and their UV-mapped RGB colours (0-1) from a textured mesh."""
    uv_attr = getattr(mesh.visual, "uv", None)
    if uv_attr is None or len(uv_attr) != len(mesh.vertices):
        pts, _ = trimesh.sample.sample_surface(mesh, min(SAMPLE_DENSITY, max(len(mesh.faces) * 2, 4000)), seed=0)
        return pts, np.full((len(pts), 3), 0.75, dtype=np.float32)

    count = min(SAMPLE_DENSITY, max(len(mesh.faces) * 3, 12_000))
    points, face_idx = trimesh.sample.sample_surface(mesh, count, seed=0)
    tri_verts = mesh.vertices[mesh.faces[face_idx]]
    bary = trimesh.triangles.points_to_barycentric(tri_verts, points)  # type: ignore[no-untyped-call]
    tri_uvs = np.asarray(uv_attr, dtype=np.float64)[mesh.faces[face_idx]]
    sampled_uv = np.einsum("nk,nkd->nd", bary, tri_uvs)
    tex_arr = np.asarray(texture.convert("RGB"), dtype=np.float32) / 255.0
    h, w = tex_arr.shape[:2]
    u = np.mod(sampled_uv[:, 0], 1.0) * (w - 1)
    v = (1.0 - np.mod(sampled_uv[:, 1], 1.0)) * (h - 1)
    x0 = np.clip(np.floor(u).astype(int), 0, w - 1)
    y0 = np.clip(np.floor(v).astype(int), 0, h - 1)
    x1 = np.clip(x0 + 1, 0, w - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    fx = (u - x0)[:, None]
    fy = (v - y0)[:, None]
    top = tex_arr[y0, x0] * (1.0 - fx) + tex_arr[y0, x1] * fx
    bot = tex_arr[y1, x0] * (1.0 - fx) + tex_arr[y1, x1] * fx
    colours = top * (1.0 - fy) + bot * fy
    return points, np.asarray(colours, dtype=np.float32)


def _decimate_mesh(
    mesh: trimesh.Trimesh,
    texture: Image.Image | None,
    metallic: float,
    roughness: float,
    target_triangles: int,
) -> tuple[trimesh.Trimesh, Image.Image | None]:
    """Simplify geometry to `target_triangles` while transferring surface texture onto clean UVs."""
    target = max(LOD_MIN_TRIANGLES, min(LOD_MAX_TRIANGLES, target_triangles))
    if len(mesh.faces) <= target:
        return mesh, texture

    # Sample original surface colours before welding and simplifying vertices.
    sample_pts: np.ndarray | None = None
    sample_rgb: np.ndarray | None = None
    if texture is not None:
        sample_pts, sample_rgb = _sample_textured_points(mesh, texture)

    welded = trimesh.Trimesh(vertices=mesh.vertices.copy(), faces=mesh.faces.copy(), process=False)
    welded.merge_vertices()
    welded.update_faces((welded.area_faces > 1e-12) & welded.unique_faces())
    welded.remove_unreferenced_vertices()
    if len(welded.faces) <= target:
        return mesh, texture

    v_in = np.ascontiguousarray(welded.vertices, dtype=np.float32)
    f_in = np.ascontiguousarray(welded.faces, dtype=np.int32)
    v_out, f_out = fast_simplification.simplify(v_in, f_in, target_count=target)
    reduced = trimesh.Trimesh(vertices=v_out, faces=f_out, process=False)
    reduced.update_faces((reduced.area_faces > 1e-12) & reduced.unique_faces())
    reduced.remove_unreferenced_vertices()
    if len(reduced.faces) == 0:
        return mesh, texture

    if sample_pts is None or sample_rgb is None:
        return reduced, None

    remap, indices, uvs = xatlas.parametrize(
        np.ascontiguousarray(reduced.vertices, dtype=np.float32),
        np.ascontiguousarray(reduced.faces, dtype=np.uint32),
    )
    unwrapped = trimesh.Trimesh(
        vertices=reduced.vertices[remap],
        faces=indices,
        vertex_normals=reduced.vertex_normals[remap],
        process=False,
    )
    unwrapped.visual = trimesh.visual.TextureVisuals(uv=uvs)  # type: ignore[no-untyped-call]
    rows, cols, atlas_pts, _, _ = _surface_atlas(unwrapped, ATLAS_SIZE)
    tree = scipy.spatial.cKDTree(sample_pts)
    _, nearest = tree.query(atlas_pts, k=1)
    atlas = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 3), dtype=np.float32)
    atlas[rows, cols] = sample_rgb[nearest]
    covered = np.zeros((ATLAS_SIZE, ATLAS_SIZE), dtype=bool)
    covered[rows, cols] = True
    baked_arr = (np.clip(_dilate(atlas, covered, GUTTER_STEPS), 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    baked_img = Image.fromarray(baked_arr)
    mat = trimesh.visual.material.PBRMaterial(  # type: ignore[no-untyped-call]
        baseColorTexture=baked_img,
        metallicFactor=metallic,
        roughnessFactor=roughness,
    )
    unwrapped.visual = trimesh.visual.TextureVisuals(uv=uvs, material=mat)  # type: ignore[no-untyped-call]
    return unwrapped, baked_img


def export_glb(path: Path, target_triangles: int | None = None) -> tuple[bytes, int]:
    """Export the model as binary glTF, optionally decimated to `target_triangles`."""
    mesh, texture, metallic, roughness = _load_textured_scene_mesh(path)
    if target_triangles is None or len(mesh.faces) <= target_triangles:
        return path.read_bytes(), len(mesh.faces)
    reduced, _ = _decimate_mesh(mesh, texture, metallic, roughness, target_triangles)
    buf = BytesIO()
    reduced.export(buf, file_type="glb", include_normals=True)
    return buf.getvalue(), len(reduced.faces)


def export_stl(
    path: Path,
    *,
    measured: bool,
    target_triangles: int | None = None,
) -> tuple[bytes, bool, int]:
    """Export a hole-repaired binary STL in millimetres (exact mm if measured, else 100 mm nominal longest side)."""
    mesh, texture, metallic, roughness = _load_textured_scene_mesh(path)
    if target_triangles is not None and len(mesh.faces) > target_triangles:
        mesh, _ = _decimate_mesh(mesh, texture, metallic, roughness, target_triangles)

    solid = trimesh.Trimesh(vertices=mesh.vertices.copy(), faces=mesh.faces.copy(), process=False)
    solid.merge_vertices()
    solid.update_faces((solid.area_faces > 1e-12) & solid.unique_faces())
    solid.remove_unreferenced_vertices()
    if measured:
        # Placed GLBs with a real measurement are stored in metres; slicers expect millimetres.
        solid.vertices = solid.vertices * 1000.0
    else:
        longest = float(np.max(solid.extents)) if len(solid.vertices) else 1.0
        if longest > 1e-6:
            solid.vertices = solid.vertices * (100.0 / longest)

    trimesh.repair.fix_winding(solid)  # type: ignore[no-untyped-call]
    trimesh.repair.fix_normals(solid)  # type: ignore[no-untyped-call]
    if not solid.is_watertight:
        trimesh.repair.fill_holes(solid)
        trimesh.repair.fix_normals(solid)  # type: ignore[no-untyped-call]

    buf = BytesIO()
    solid.export(buf, file_type="stl")
    return buf.getvalue(), bool(solid.is_watertight), len(solid.faces)


def export_obj_zip(
    path: Path,
    stem: str,
    target_triangles: int | None = None,
) -> tuple[bytes, int]:
    """Export Wavefront OBJ + MTL + PNG texture packaged inside a single clean ZIP archive."""
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in stem).strip("-") or "vision3d-model"
    mesh, texture, metallic, roughness = _load_textured_scene_mesh(path)
    if target_triangles is not None and len(mesh.faces) > target_triangles:
        mesh, texture = _decimate_mesh(mesh, texture, metallic, roughness, target_triangles)

    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    normals = np.asarray(mesh.vertex_normals, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    uv_attr = getattr(mesh.visual, "uv", None)
    has_uv = texture is not None and uv_attr is not None and len(uv_attr) == len(vertices)
    uvs = np.asarray(uv_attr, dtype=np.float64) if has_uv else None

    mtl_name = f"{safe}.mtl"
    tex_name = f"{safe}.png"
    lines: list[str] = [
        "# Exported by Vision3D",
        f"mtllib {mtl_name}",
        f"o {safe}",
        "usemtl material_0",
    ]
    for vx, vy, vz in vertices:
        lines.append(f"v {vx:.6f} {vy:.6f} {vz:.6f}")
    if uvs is not None:
        for u, v in uvs:
            lines.append(f"vt {u:.6f} {v:.6f}")
    for nx, ny, nz in normals:
        lines.append(f"vn {nx:.6f} {ny:.6f} {nz:.6f}")
    if uvs is not None:
        for a, b, c in faces + 1:
            lines.append(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}")
    else:
        for a, b, c in faces + 1:
            lines.append(f"f {a}//{a} {b}//{b} {c}//{c}")

    ks = 0.04 + 0.76 * metallic
    ns = max(4.0, (1.0 - roughness) ** 2 * 500.0)
    mtl_lines = [
        "# Exported by Vision3D",
        "newmtl material_0",
        "Ka 1.000 1.000 1.000",
        "Kd 1.000 1.000 1.000",
        f"Ks {ks:.3f} {ks:.3f} {ks:.3f}",
        f"Ns {ns:.1f}",
        "d 1.0",
        "illum 2",
    ]
    if texture is not None:
        mtl_lines.append(f"map_Kd {tex_name}")

    archive = BytesIO()
    with zipfile.ZipFile(archive, mode="w", compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr(f"{safe}.obj", "\n".join(lines) + "\n")
        bundle.writestr(mtl_name, "\n".join(mtl_lines) + "\n")
        if texture is not None:
            tex_buf = BytesIO()
            texture.save(tex_buf, format="PNG")
            bundle.writestr(tex_name, tex_buf.getvalue())
    return archive.getvalue(), len(faces)
