# Reconstruction benchmark

## Engine comparison, 28 November 2026 (Phase 2)

Apple M5, 16 GB, macOS. Identical inputs: the ten framed cutouts SF3D received in `verification/quality/runs/*-source.png` (five real photographs, five owner-supplied AI-generated images). Real inference only. Scripts: `verification/benchmark/run_triposr.py`, `run_hunyuan.py`, `score.py`; per-case sheets `verification/benchmark/<case>-engines.jpg` (SF3D and TripoSR unlit, Hunyuan as clay because it has no texture on this Mac).

**Candidates checked before integration**

| Engine | Licence | Runs on Apple silicon? | Downloaded | Status |
|---|---|---|---|---|
| Stable Fast 3D (current) | Stability AI Community (free under US$1M revenue) | Yes (CPU) | already installed | benchmarked |
| TripoSR | MIT | Yes (MPS); `torchmcubes` does not build here, scikit-image marching cubes used instead | 1.7 GB | benchmarked |
| Hunyuan3D-2mini | Tencent Hunyuan Community: **not licensed in the EU, UK or South Korea** | Shape: yes (MPS, fp16). Texture stage: no (CUDA rasteriser) | 4.3 GB (shape DiT + VAE) | benchmarked, shape only |
| TRELLIS | MIT | No: needs an NVIDIA GPU with ≥16 GB (spconv, flash-attn, nvdiffrast, kaolin) | – | not runnable locally |
| SPAR3D | Stability AI Community | Experimental MPS | – | gated on Hugging Face; this account has no access. Owner must request it. |
| Hunyuan3D-2.1 | Tencent Hunyuan Community | Shape 10 GB VRAM, texture 21 GB CUDA | – | not runnable on 16 GB |

No paid API was used.

**Measurements** (SF3D / TripoSR / Hunyuan)

| Case | Outline IoU* | Flatness | Seconds per image | Triangles |
|---|---|---|---|---|
| armchair | 0.89 / 0.85 / 0.81 | 0.72 / 0.73 / 0.80 | 19.0 / 4.6 / 60.3 | 39,700 / 196,666 / 40,000 |
| chair | 0.75 / 0.77 / 0.56 | 0.54 / 0.55 / 0.52 | 24.9 / 3.9 / 53.5 | 19,253 / 97,162 / 40,000 |
| shoe | 0.93 / 0.90 / 0.77 | 0.39 / 0.38 / 0.34 | 21.4 / 4.0 / 56.5 | 23,704 / 64,204 / 40,000 |
| sneaker | 0.92 / 0.93 / 0.68 | 0.42 / 0.45 / 0.42 | 20.4 / 3.9 / 57.3 | 26,352 / 86,840 / 40,000 |
| suitcase | 0.91 / 0.82 / 0.91 | 0.54 / 0.59 / 0.50 | 21.5 / 4.0 / 56.0 | 29,208 / 140,416 / 40,000 |
| radio | 0.95 / 0.90 / 0.83 | 0.60 / 0.63 / 0.63 | 23.3 / 4.0 / 56.9 | 38,084 / 179,664 / 40,000 |
| robot | 0.85 / 0.84 / 0.82 | 0.51 / 0.50 / 0.49 | 20.9 / 4.0 / 55.8 | 23,224 / 118,222 / 40,000 |
| headphones | 0.91 / 0.91 / 0.65 | 0.27 / 0.32 / 0.50 | 22.4 / 4.0 / 57.2 | 23,808 / 94,076 / 40,000 |
| bottle | 0.88 / 0.92 / 0.77 | 0.37 / 0.43 / 0.53 | 20.4 / 3.9 / 53.2 | 13,928 / 68,388 / 40,000 |
| toy | 0.83 / 0.71 / 0.41 | 0.10 / 0.35 / 0.34 | 22.1 / 4.0 / 57.2 | 3,484 / 40,668 / 40,000 |

Model load: SF3D not timed separately in this run (its seconds above are inference only), TripoSR 4.5 s, Hunyuan 34.9 s. Peak process memory: TripoSR 3617 MB, Hunyuan 3488 MB, plus Metal (unified) memory that RSS does not include; during the Hunyuan run the Mac used 14.6 of 15.4 GB swap with the live backend also loaded.

\*Outline IoU here is the best of the 24 axis-aligned orientations with scale and centre fitted, orthographic — the same for every engine, but only approximate. It favours engines that keep the photo's camera frame (SF3D, TripoSR). Hunyuan squares the object to the axes, so a three-quarter photo can never line up and its IoU is understated. SF3D's true photo-camera IoU is 0.94–0.99. IoU says nothing about hidden sides.

**Visual review of all ten sheets**

- **Geometry, proportions, hidden sides: Hunyuan3D-2mini is clearly best.** Clean upright shapes already facing front: four tapered chair legs (SF3D and TripoSR both grow five blurry legs), a suitcase with ribs, handle and wheels, headphones with real ear-cup volume (SF3D makes a thin sheet), sneaker laces and sole. Even the cluttered toy gets volume.
- **Colour and texture: SF3D.** It is the only engine here with a UV texture on a Mac, and with photo projection its observed colour is the photo's. TripoSR's vertex colours are desaturated and softer; Hunyuan has none.
- **TripoSR:** fastest (about 4 s) but the weakest shapes: crumpled armchair surfaces, extra legs, 40k–197k triangles that need decimation for mobile.
- **Mobile:** SF3D 3.5k–40k triangles with one texture; Hunyuan 40k after its face reducer; TripoSR needs reduction.

**Decision.** SF3D stays the production engine, because a shippable model needs both shape and colour and only SF3D provides a texture on this hardware. Hunyuan3D-2mini has the best measured geometry, so the recommended next step is a hybrid: Hunyuan shape, UV-unwrapped, textured by projecting the photo with an estimated camera and filling hidden sides from SF3D's colour. That needs (1) the owner's acceptance of Tencent's licence, which excludes EU, UK and South Korea users, (2) camera estimation and mesh registration work, and (3) a memory test on the client's 8 GB M1 Air. Update: the owner accepted the licence and the hybrid is now implemented as an opt-in step; results in RECONSTRUCTION_QUALITY_REPORT.md.

## Earlier pipeline benchmark

28 November 2026. Every number here comes from real model runs on this Mac (Apple M5, 16 GB, CPU inference). No result is mocked.

**Method:** `verification/audit-2026-11-28/scripts/bench.py` sends each photo through the real backend pipeline:
- `POST /v1/jobs`, which validates and strips the photo
- the real worker process
- `finish_mesh` validation
- the stored GLB

Each GLB was then rendered from six orthographic directions in headless Chrome (`render.mjs`). The contact sheets are `verification/audit-2026-11-28/sheet-sf3d.png` and `sheet-triposr.png`, and the raw rows are in `bench-ai.jsonl` and `bench-shape.jsonl`.

**Photos:** the five test photos in the repository:
- shoe, chair and headphones: `verification/reconstruction/inputs`
- toys: a cluttered shelf, deliberately a bad input
- bottle: `verification/reconstruction-quality/bottle.jpg`

**Not tested (no photo in the repository):** bags and real boxes. Downloading new photos needs the owner's approval.

## Does it generate genuine 3D?

**Yes.** Both models produce real, closed, textured meshes with geometry on every side. The six views confirm it: the rear, side, top and bottom views show surfaces that are not in the photo. Those hidden sides are **inferred, not measured**, which the UI already says.

## Results

| Photo | Model | Result | Time | Triangles | GLB size |
|---|---|---|---|---|---|
| Shoe | SF3D | PASS | 52.8 s (first job, includes model load) | 23,704 | 0.81 MB |
| Chair | SF3D | PASS | 23.9 s | 19,253 | 0.70 MB |
| Headphones | SF3D | PASS | 20.8 s | 23,808 | 0.85 MB |
| Bottle | SF3D | PASS, with defects | 19.3 s | 13,928 | 0.62 MB |
| Toys (cluttered) | SF3D | Job PASS, shape FAIL | 20.9 s | 3,484 | 0.20 MB |
| Shoe | TripoSR | PASS | 24.3 s (first job, includes load) | 63,718 | 4.52 MB |
| Chair | TripoSR | PASS, with defects | 22.8 s | 87,099 | 5.17 MB |
| Headphones | TripoSR | **FAIL** `INVALID_MODEL` before A-3 fix; **PASS** after (grid 224) | 23.8 s → 26.4 s | 117,761 raw → 90,111 | 5.39 MB |
| Bottle | TripoSR | PASS | 18.3 s | 69,767 | 4.63 MB |
| Toys (cluttered) | TripoSR | Job PASS, shape FAIL | 14.2 s | 38,526 | 3.79 MB |
| Bottle | Round mode | PASS | 3.1 s | 40,960 | 1.36 MB |
| Headphones | Box mode | PASS (procedural box, as designed) | 2.5 s | 12 | 0.59 MB |

Times are wall-clock from upload to finished job. "Job PASS, shape FAIL" means the pipeline worked, but the model is not a usable 3D object.

## What the six views show

| Photo | SF3D (main) | TripoSR (fallback) |
|---|---|---|
| Shoe | Front very close to the photo, logo sharp. Sides thinner than a real shoe; rear and sole smooth and invented. | More volume, darker colour, softer texture. |
| Chair | Best result. Legs, seat and back all plausible from every side. | Good front; back has a ragged hole along its top edge. |
| Headphones | Front good. Very thin in side view. The yellow background fills part of the gap under the headband (**background contamination**). Rear is a flat beige. | Rejected: over the 100k-triangle budget (A-3). |
| Bottle | **Holes through the body** where the plastic is clear. The dark floor under the bottle became a base (**contamination**). | Solid body, no holes; same floor base. |
| Toys | Picked one robot and made a thin, flat sheet. | One robot with real depth, plus floating fragments. |

**Colour accuracy:** both keep the photo's colours on the visible side. SF3D is closer, because TripoSR darkens the result. Hidden sides get guessed colours.

**Texture stretching:** none visible on SF3D's front faces. Both show smeared texture on top and bottom faces, where there is no photo data.

**Summary:** SF3D is the better main model for shoes, chairs and other opaque products. It is worse than TripoSR on transparent objects, and neither handles clutter. For bottles, Round mode is the right tool.

## Texture resolution (SF3D, shoe)

| Texture | Time | GLB size | Worker peak memory |
|---|---|---|---|
| 512 | 29.1 s (includes warm-up) | 754 KB | 3.3 GB |
| 1024 (shipped) | 18.2 s | 810 KB | 4.1 GB |
| 2048 | 21.4 s | 961 KB | 4.2 GB |

The 2048 texture costs about 3 s and 150 KB more. The model's own detail limits sharpness, so 1024 is a reasonable default. I did not do a pixel-level sharpness comparison, so no quality score is given.

## Round and Box modes are not AI

Round and Box build a procedural shape (a lathe surface or a box) and wrap the photo on it. The difference shows in several places:
- **API:** the job's `provider` is `round` or `box`.
- **Shape selector:** it says "Wraps your photo onto a smooth round shape" and "Puts your photo on the front of a box… Depth is estimated", while AI mode says "Hidden sides are guessed".
- **Output:** the 12-triangle box is obviously not a reconstruction.

**Verdict: PASS**, clearly distinguished. One gap: on `/create` the result does not repeat which mode or model made it (see AUDIT_REPORT A-4).

## Silent fallback

Before this audit, a job whose SF3D attempt failed fell back to TripoSR and left **no log line**. This happened during SF3D integration (zero-area faces), and it looked like poor model quality. The backend now logs `provider_failed` with the code (fixed, see AUDIT_REPORT A-2). In this benchmark every SF3D job succeeded on SF3D: each row's provider is `sf3d-local`, so there was no hidden fallback.
