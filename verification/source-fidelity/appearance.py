"""Colour difference between each unlit photo-view render and the framed photo, where both show the object.
Mean CIE76 ΔE in Lab (about 2.3 is a just-noticeable difference). Also writes side-by-side comparison sheets."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image


def lab(image: Image.Image) -> np.ndarray:
    """Pillow stores L as 0-255 and a/b as signed bytes; return true CIE L*a*b*."""
    raw = np.asarray(image.convert("RGB").convert("LAB"))
    return np.dstack([raw[:, :, 0].astype(float) * 100 / 255, raw[:, :, 1].view(np.int8), raw[:, :, 2].view(np.int8)]).astype(float)

folder = Path(sys.argv[1])
results = json.loads((folder / "diagnosis.json").read_text())
sheets = []
for name, record in results.items():
    render_path = folder / f"{name}-photoview.png"
    if "fidelity" not in record or not render_path.exists():
        continue
    photo = Image.open(folder / f"{name}-photo.png").convert("RGBA").resize((512, 512), Image.Resampling.LANCZOS)
    render = Image.open(render_path).convert("RGBA")
    both = (np.asarray(photo)[:, :, 3] >= 200) & (np.asarray(render)[:, :, 3] >= 200)
    lab_photo, lab_render = lab(photo), lab(render)
    delta = np.linalg.norm(lab_photo[both] - lab_render[both], axis=1)
    lightness = float((lab_render[both][:, 0] - lab_photo[both][:, 0]).mean())
    record["appearance"] = {"mean_delta_e": round(float(delta.mean()), 2), "p90_delta_e": round(float(np.percentile(delta, 90)), 2),
                            "mean_lightness_shift": round(lightness, 2)}
    sheet = Image.new("RGB", (1024 + 8, 512), (40, 40, 44))
    for x, image in ((0, photo), (520, render)):
        sheet.paste(image, (x, 0), image)
    sheets.append(sheet.resize((516, 256)))
    print(name, record["appearance"])
(folder / "diagnosis.json").write_text(json.dumps(results, indent=2) + "\n")
contact = Image.new("RGB", (516 * 2, 256 * ((len(sheets) + 1) // 2)), (24, 24, 27))
for index, sheet in enumerate(sheets):
    contact.paste(sheet, ((index % 2) * 516, (index // 2) * 256))
contact.save(folder.parent / "photo-view-comparison.jpg", quality=88)
