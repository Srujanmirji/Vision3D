# Reconstruction quality report

## Texture-only rebuild on the Nivea bottle (30 November 2026)

The browser uploaded four real side photos to an isolated local API and reached the comparison in 90.8 seconds. The original GLB was 2,551,744 bytes and the rebuilt GLB was 2,552,872 bytes. An independent comparison of the downloaded files matched the coordinates and winding of all 40,000 triangles. The four-photo rebuild still shows the cap seam because the side photos contain highlights.

A separate, cap-only glare experiment used darker secondary observations where both cameras could see the surface. In the Unlit top render, adjacent-pixel brightness jumps above 16/255 fell from 397 to 84 within the sampled cap interior. The compared front label pixels matched. This measures seam contrast on one bottle. A true overhead photo and tests on other surfaces are pending. The app uses the existing general-purpose bake.

## Detail-preserving mesh reduction (30 November 2026)

The multiview shape worker now tries a crease-weighted reduction at the existing 40,000-triangle target. Sharp edges get higher collapse costs. The candidate must fit the dense mesh better at sharp features and pass checks for triangle budget, bounds, connected components, Euler number, watertightness and sampled whole-surface error. The worker retains the upstream Hunyuan reduction when the candidate fails a check. It skips reduction when the input is within budget. [PyMeshLab weighted simplification](https://pymeshlab.readthedocs.io/en/latest/filter_list.html#meshing-decimation-quadric-edge-collapse)

### Same-budget comparison

The worker was evaluated on three archived dense Hunyuan reconstructions generated from real photographs. Each case used Hunyuan's existing cleanup and the same dense input for both paths. Mean silhouette IoU came from 12 fixed views with the dense shape as the reference. Crease RMS measures distance from sharp-region points on that dense shape to the reduced surface, in model units.

| Input | Dense triangles | Reduced triangles, both | Crease RMS before → after | Mean silhouette IoU before → after |
|---|---:|---:|---:|---:|
| Electronics | 341,993 | 39,999 | 0.0001588 → 0.0000675 | 0.99605 → 0.99611 |
| Furniture | 258,328 | 40,000 | 0.1223880 → 0.0000365 | 0.86821 → 0.99693 |
| Shoe | 244,736 | 40,000 | 0.0097906 → 0.0000377 | 0.97689 → 0.99771 |

The worker selected the detail candidate for all three. All six exported meshes rendered through the six-view helper. The existing reducer distorted the seat and legs of the archived chair. The selected result retained them. On electronics, the independent whole-surface RMS moved from 0.0001034 to 0.0001111 while crease error decreased. The complete reducer selection took about 2.6–3.8 seconds per archived mesh on this Mac. A synthetic ring retained its opening and watertightness from 3,072 to 600 triangles.

The large chair and shoe gains compare the existing worker path, which passes through PLY, with the new array-based candidate. A separate controlled comparison of unweighted and weighted array-based reductions on duplicate-cleaned versions of those same archives reduced crease RMS by **50–58%** across the three inputs, with small and mixed silhouette changes. This separates the crease weighting effect from the larger differences in the end-to-end reduction path.

These measurements assess how much of an already reconstructed dense mesh survives reduction. Accuracy against a measured real object and the effect on fresh capture-to-GLB jobs remain open.

## Patch-based multiview texture bake (30 November 2026)

The bake now chooses a primary camera for each surface patch, using visibility, facing angle and fitted pixel density. Adjacent mesh faces can use the same camera when their source scores nearly tie. At a texel, a second observation contributes only when its corrected colour agrees with the primary one. Top and Bottom are limited to the corresponding near-horizontal faces. Side-photo colour is matched in linear RGB using bounded channel gains from reliable overlapping points, anchored to Front. Flat, inconsistent and disconnected overlap leaves the corresponding view uncorrected. The existing outline fitting, Hunyuan shape, texture size and public model contract are retained.

### Fixed-mesh comparison

Five archived synthetic multiview sets from `verification/quality/fourview/<case>/views` were baked with the baseline from `3bdf6e9` and the revised bake. Each pair used the same shape and the same four images. The sneaker and suitcase used their retained Hunyuan shapes. The chair, robot and radio used their retained hybrid meshes. Geometry, face ordering and coverage matched for each before/after pair. All ten GLBs passed the production finish step and rendered through `verification/quality/views.mjs` in Unlit mode.

The colour metric is mean CIE76 difference from the supplied view on visible regions facing the camera with a cosine greater than 0.75. It measures agreement with the supplied rendered photos. The physical photo comparison and held-out shape checks are pending.

| Fixture | Surface samples | Mean ΔE76 before → after | Bake seconds before → after | Coverage |
|---|---:|---:|---:|---:|
| Sneaker | 8,684 | 2.373 → 0.389 | 16.11 → 16.18 | 59.0% |
| Chair | 11,899 | 0.477 → 0.225 | 12.82 → 13.17 | 92.2% |
| Toy robot | 10,702 | 0.774 → 0.294 | 10.77 → 11.17 | 90.7% |
| Radio | 12,268 | 0.473 → 0.345 | 15.67 → 17.58 | 80.4% |
| Suitcase | 13,912 | 0.578 → 0.234 | 15.14 → 15.28 | 87.1% |

On the controlled bottle fixture, an intentionally wrong-coloured Bottom photo had outline IoU **1.00**. The prior bake produced **32.93** mean ΔE76 across 128 side bevel samples. The revised bake measured **0.00** on those samples and preserved the expected Bottom colour at all 64 sampled underside triangles. Separate tests verify that a displaced high-contrast observation contributes no colour to a clear primary letter, small compatible colour differences still blend, and a known exposure and white-balance shift is recovered within the configured bounds.

```sh
cd backend
../.venv/bin/python -m pytest -q tests/test_texture_blend.py tests/test_multiview.py
```

The real-photo comparison needs the original photos from the bottle or equivalent named views from another object. The next camera and geometry phases need matching reference views so they can be evaluated separately from the bake. Material, image resolution and camera-fitting changes were outside this pass.

## Four-photo alignment, fill and viewer lighting (29 November 2026)

### Alignment and unseen surfaces

An analytic striped cylinder held the geometry and image poses fixed. Each accepted azimuth was fitted using mutually visible points whose surfaces faced both cameras, after a per-pair luminance adjustment. Mean overlap error is CIE76 in Lab. The front was the anchor.

| Slot | True turn | Recovered turn | Stored offset from slot | Mean overlap error before → after |
|---|---:|---:|---:|---:|
| Left | 80° | 80° | −10° | 36.53 → 2.97 |
| Back | 170° | 171° | −9° | 24.10 → 1.01 |
| Right | 250° | 252° | −18° | 40.30 → 2.02 |

Another analytic cylinder used tan sides and a dark band near the base as a shadow. Of 256 UV samples across bottom triangles, all 256 were at least 12 L* units below the dominant tan in baseline commit `5755432`. The maximum lightness loss was 54.19 L*. With the 3D median fill, none crossed 12 L* and the measured maximum loss was 0.00 L*. Observed atlas coverage was 55.2% in both runs. The fill estimates colour from well-facing samples and excludes unusually dark samples from its source pool. It leaves photographed pixels as weighted projections.

The colour search is bounded to ±35° around each slot's nominal angle. It retains the outline fit if overlap or colour detail is insufficient, the optimum is ambiguous, or improvement fails the colour and outline checks. Alignment estimates camera orientation for texturing on an existing mesh. Shape quality still depends on Hunyuan and the inputs. Gloss, repeating labels, hands, large perspective changes, and incomplete coverage can still cause errors.

### Photo checks

Chrome 158 measured Laplacian variance of **277.97** for `verification/reconstruction/inputs/shoes.jpg` and **3.09** for its deliberately blurred copy (2.6 px Canvas blur). Both were sampled at 512 × 341. The warning threshold is 20. This is a one-photo calibration and can miss motion blur when another part of the frame is sharp.

In local Chrome at 375 px and 1280 px, the preview dialog submitted four repository photos each time to the real local SF3D foreground endpoint. All eight requests returned HTTP 200 and their transparent PNGs decoded. The preview button had visible keyboard focus, opened with Enter and recovered focus after Escape. Those were separate photo-processing checks.

### Viewer lighting

One archived generated sneaker GLB was rendered at the same camera pose in both modes. The neutral Model Viewer environment and Commerce tone mapping were used for Textured. The Unlit render used Three.js base colours without lighting or tone mapping. Ground shadows were disabled for measurement. The metrics average sRGB Rec. 709 brightness and HSV saturation across the 96,976 common opaque model pixels, on a 600 × 600 canvas.

| Mode | Brightness | Saturation | Brightness vs Unlit | Saturation vs Unlit |
|---|---:|---:|---:|---:|
| Unlit | 0.2970 | 0.7335 | — | — |
| Textured at 1.06 | 0.3327 | 0.7442 | +12.0% | +1.5% |
| Textured at 0.95 | 0.3078 | 0.7635 | +3.6% | +4.1% |

Studio now uses 0.95 as the Textured exposure base. The exposure slider still multiplies the preset and saved auto-rotate still applies. The measurement covers one asset and pose. [Measurement JSON](verification/quality/viewer-lighting.json)

```sh
node verification/quality/viewer-lighting.mjs verification/release-demo/sneaker.glb /tmp/vision3d-lighting 1.06 0.95
cd backend
../.venv/bin/python -m pytest -q tests/test_multiview.py
```

### Pending physical bottle comparison

The owner was asked for original front, left, back and right photos of the same round bottle at approximate turns of 0°, 80°, 170° and 250°. The live Hunyuan3D-2mv comparison is pending receipt of the photos. The two texture passes should use the same generated shape and prepared cut-outs, then render both GLBs with `node verification/quality/views.mjs <model.glb> <contact-sheet.jpg>` in default Unlit mode. The synthetic cylinder measurements above cover texture alignment and fill under controlled conditions.

### Optional top and bottom angles

Desktop and phone capture offer optional top and bottom photos under **Add more angles**, with the same front-plus-one-side requirement. The extra images are segmented and used for texture projection onto the existing Hunyuan mesh. The health response advertises support and model metadata records which photos supplied visible texels.

On a synthetic rectangular mesh with known side and end colours, coverage increased from **62.0% to 93.9%** of the UV atlas texels lying on the mesh. The mean CIE76 difference at sampled top triangle centres fell from **95.39 to 0.00**. At the bottom it fell from **81.39 to 0.00**. Vertices and triangles matched exactly. Both GLBs were also rendered with the six-view Unlit helper. The remaining uncovered texels include projection margins at the silhouette. This test measures simple surface-colour recovery under controlled conditions.

The local production browser check covered the keyboard disclosure, visible focus and photo selection at 375 px and 1280 px. API tests covered six-file requests on both routes and an invalid front-plus-top combination. Real-photo acceptance still needs the four side photos and, if available, straight-on top and bottom shots of the same bottle.

## Root-cause investigation: green armchair (28 November 2026)

Primary regression case: `verification/source-fidelity/inputs/generated/03-green-armchair.png`. This is an AI-generated product image supplied by the owner, not a photograph. No physical chair exists to measure. Evidence is in `verification/quality/armchair/`. The renders come from `verification/quality/views.mjs`, which shows six views with lighting and tone mapping off, so texture defects are separated from lighting defects.

Mean fabric colour (sRGB 0–255, hue 0.12–0.30, saturation > 0.35) at each stage:

| Stage | Mean RGB | HSV value |
|---|---|---|
| Source image | 81, 81, 35 | 0.32 |
| Framed cutout sent to SF3D | 81, 81, 35 | 0.32 |
| Texture baked by SF3D (stored in GLB) | 190, 183, 82 | 0.75 |
| Rendered in the photo-match view | 182, 179, 74 | 0.71 |

| Defect | Origin | Evidence |
|---|---|---|
| Dark olive fabric becomes bright yellow-green | **AI inference.** SF3D's `features` head is a sigmoid trained to predict de-lit albedo. It reads a dark fabric under soft light as a light material. | The input matches the source exactly, and the texture is 2.3× brighter in HSV value. No sRGB/linear conversion exists on the path: the albedo activation is `sigmoid`, not `lin2srgb`, and our code copies the texture bytes. The rendered value (0.71) is close to the texture (0.75), so viewer lighting and tone mapping are not the cause. Changing the lights cannot fix it. |
| Blurry fabric weave and wood grain | **AI inference and texture generation.** The texture is decoded from a 1024² neural triplane field, not sampled from the photo. | Unlit render vs source: `current-six-views.jpg`. |
| Hidden-side and underside smear | **Texture generation.** Areas the photo never shows are invented, with streaks along UV seams. | Bottom view in `current-six-views.jpg`. |
| Model tilted and facing the wrong way | **Preprocessing / output frame.** SF3D returns the object in the photo camera's frame. An elevated 3/4 photo yields a model pitched about 20° and yawed about 45°, with its back facing +Z. Nothing in our pipeline stands it upright or turns it to face front. | The `front` (+Z) view shows the chair's back, and every view is tilted. |
| Proportions | **Not visible from the photo side.** The outline overlap from the photo camera is 0.988, and width and height ratios are 1.00 and 1.005. Errors can only be in depth and hidden sides, which overlap cannot measure. | The six views show plausible arms, seat cushion and four legs. Depth ÷ width is 0.94. |
| Size | **Product.** Centimetres only, a single measured axis, no mm/m/in, no per-axis adjustment, no dimension display. | `SourceFidelityPanel.tsx` |
| Sharing | **Product.** An expiring token, QR code and copy link exist, and a revoke endpoint exists. There is no revoke control in the UI and no native share sheet, and clipboard failures are silently ignored. | `QrArDialog.tsx`, `main.py` share routes |

**Proof the colour fix works (prototype, `verification/quality/project_prototype.py`).** The prototype projects the framed source pixels onto the mesh from the known photo camera. A z-buffer handles occlusion, the cosine of the viewing angle weights each texel, and texels the photo does not see are left alone. It also fits a 3×4 colour transform in linear RGB from the generated texels to the observed texels where the surface faces the camera, and applies that transform to the whole atlas so hidden sides and UV gutters get the same correction. On the armchair, 32% of texels are observed. Mean absolute error on observed texels drops from 78.4 to 12.4 (sRGB 0–255) using the colour correction alone. The runtime is 1.9 s on CPU. See `root-cause-colour.jpg` and `projected-six-views.jpg`.

## Four-photo mode (front, left, back, right), 28 November 2026

Opt-in with the Hunyuan install. `POST /v1/views` takes the front photo plus any of left, back and right ("left" = a quarter turn to the photographer's left). Hunyuan3D-2mv builds one shape from them; each photo's camera is fitted to its outline (orthographic, refining angle, scale and offset); every texel is coloured from the photos that see it (occlusion and facing weight) and unseen texels (mostly top and bottom) from the nearest observed colour. A shape that does not match the front photo's outline (IoU < 0.6) fails the job with advice instead of shipping.

**Synthetic test (not physical photos):** four level renders of the complete armchair model with exact ground truth (`verification/quality/fourviews.mjs`, `fourview_regression.py`). Shape error after similarity alignment: **0.97%** of the model's diagonal with four photos vs **1.68%** from the front photo alone. Outline match 0.964–0.972 for all four views. 70% of the surface is coloured from the photos (single photo: about 30%). Time: about 5 min shape including model load, 14 s texturing. Defect: the unseen seat top and underside are filled from neighbouring colours and look smeared. Suitcase: 0.91% vs 1.27%, 87% observed. **Sneaker: worse with four photos, 1.37% vs 1.17%** (59% observed, outlines 0.95–0.97); cause not yet established. Shape time 5.5–10 min under memory pressure. Real four-angle photos of a physical object have not been tested yet.

## Hybrid shape (Hunyuan3D-2mini + photo/SF3D texture), 28 November 2026

Opt-in (`LOCAL_HUNYUAN_HOME`; owner accepted the Tencent licence, which excludes the EU, UK and South Korea). After SF3D: Hunyuan shape → similarity registration onto the posed SF3D model → bounded photo-outline fit (±10°, ±20% per axis, penalised) → UV unwrap → colours from SF3D's corrected texture, photo projected where seen. Kept only if registration error ≤ 3.5% and the fitted outline IoU is within 0.06 of SF3D's; otherwise SF3D is kept. Real runs: `verification/quality/hybrid_regression.py`, sheets `verification/quality/<case>-hybrid.jpg`.

| Case | SF3D IoU | Hybrid IoU (before → after fit) | Result |
|---|---|---|---|
| armchair | 0.988 | 0.870 → 0.931 | hybrid |
| chair | 0.966 | 0.812 → 0.910 | hybrid |
| shoe | 0.980 | 0.920 → 0.962 | hybrid |
| sneaker | 0.992 | 0.907 → 0.953 | hybrid |
| radio | 0.991 | 0.908 → 0.937 | hybrid |
| suitcase | 0.986 | 0.945 → 0.960 | hybrid |
| robot | 0.985 | 0.935 → 0.956 | hybrid |
| bottle | 0.946 | 0.775 → 0.890 | hybrid (floor-blob cone from the mask remains) |
| headphones | 0.944 | 0.599 → 0.683 | **rejected**, SF3D kept (Hunyuan filled the gap under the headband) |
| toy | – | – | skipped (flat SF3D result) |

Trade-off, stated plainly: the hybrid has much better hidden sides and structure (four clean chair legs, closed sneaker sole, radio feet, armchair proportions) but its visible outline is 2–6 points of IoU looser than SF3D's. Time on the M5: Hunyuan 78–95 s including model load, plus 16–42 s to align and texture, so a hybrid job takes about 2.5 min. Not measured on the 8 GB M1 Air.

## Source-guided texture and upright pose: regression results (28 November 2026)

Real SF3D inference through the production path: `finish_mesh` → `match_photo` (`backend/app/jobs.py`). The script is `verification/quality/regression.py`; the six-view sheets are `verification/quality/<case>-compare.jpg` (framed source | SF3D as generated | refined), rendered unlit by `verification/quality/views.mjs`. Five inputs are real photographs; five are AI-generated product images (no physical object exists, so nothing about them is a physical measurement).

**Pipeline added**
1. `backend/app/texture.py` projects the framed photo onto every texel the photo camera sees (z-buffer occlusion, eroded cutout, facing-angle weight from cos 0.1 to 0.5). Uploads keep a 2048-px copy (`source.png`); the worker reports its framing crop so the projection samples that copy, not the 1024-px input.
2. Colour correction for everything else: the generated colours are clustered into four materials in Lab, and each gets its own linear-RGB gain (median observed ÷ generated on well-facing observed texels; clamped ×⅛–×8; soft blend between clusters). A first version used one free 3×4 affine fit and turned the chair's unseen back nearly black; it was replaced.
3. Gutters are dilated so no stale colour bleeds at UV seams. Hidden texels stay generated; the UI says so: “Colours come from your photo on the N% of the surface it shows. Hidden sides are generated, colour-matched to the photo, and are not observed.”
4. `backend/app/pose.py` stands the model on the largest downward hull face within 60° of the camera's down, aligns the footprint's minimum-area rectangle with the axes and turns the photographed side to +Z. The photo camera moves with it, so Match Photo View and the comparison still use the true camera.
5. Results flatter than 0.15 (smallest ÷ largest principal extent) are not re-posed and are flagged `flat_reconstruction` with advice to retake the photo or use Scan mode.

| Case | Kind | Observed | ΔE76 before → after correction | Outline IoU (photo camera) | Flags | SF3D + refine (s) |
|---|---|---|---|---|---|---|
| chair | real photo | 27% | 40.9 → 6.5 | 0.966 | – | 24.9 + 0.6 |
| shoe | real photo | 22% | 28.9 → 9.0 | 0.980 | – | 21.4 + 0.7 |
| bottle | real photo | 19% | 28.8 → 4.3 | 0.946 | – | 20.4 + 0.7 |
| toy (cluttered) | real photo | 30% | 28.3 → 11.2 | 0.939 | flat_reconstruction | 22.1 + 0.6 |
| headphones | real photo | 10% | 21.8 → 12.5 | 0.944 | – | 22.4 + 0.7 |
| armchair | generated | 32% | 46.0 → 7.4 | 0.988 | – | 19.0 + 1.1 |
| radio | generated | 43% | 14.4 → 7.6 | 0.991 | – | 23.3 + 1.2 |
| sneaker | generated | 28% | 19.1 → 7.1 | 0.992 | – | 20.4 + 1.2 |
| suitcase | generated | 32% | 31.5 → 5.3 | 0.986 | – | 21.5 + 1.2 |
| robot | generated | 30% | 10.3 → 6.9 | 0.985 | – | 20.9 + 1.2 |

ΔE is measured on observed, well-facing texels between the photo and the colour the model would have without projection; on those texels the stored colour is the photo itself. It is a proxy for how close hidden sides are, not a measurement of them. Outline IoU is unchanged by posing (same camera, moved with the model) and on its own proves nothing about depth or hidden sides.

**Visual review (all ten sheets inspected)**
- Armchair: dark olive fabric and wooden legs restored, upright, seat facing the default front. Fabric weave on the photographed side now comes from the photo.
- Radio, robot, suitcase, sneaker, shoe: upright, photographed side forward, colours match the source.
- Chair: correct dark brown suede; its unseen back is darker than the lit front, a plausible but unverified guess.
- Headphones: only 10% of the surface is visible; the hidden inner side remains a generated beige.
- Bottle: **defect.** A clear bottle cannot be represented by an opaque texture; the projection paints the dark background seen through it. Transparent objects remain unsupported.
- Sneaker: **defect.** SF3D left a hole in the sole; posing cannot repair missing geometry.
- Toy: **rejected.** Cluttered photo, SF3D produced a sheet (flatness 0.098). It is now flagged instead of being presented as a model.

**Geometry (Phase 4).** All ten SF3D meshes are a single connected component (no floating fragments), nine are watertight, none is smoothed, and they are 3.5k–40k triangles, within the mobile budget. No cleanup step was added: there was nothing to remove, and component filtering would risk thin parts such as chair legs. The remaining geometry faults (sole hole, guessed hidden shapes) come from inference.

**Rendering (Phase 5).** Viewer audit: three.js uses sRGB output and sRGB base-colour maps; model-viewer uses `tone-mapping="commerce"` (neutral, colour-preserving) with the neutral environment. The rendered fabric matched the stored texture (HSV value 0.71 vs 0.75), so lighting was never the cause. An **Unlit** view mode now shows the stored texture with no lights or tone mapping. Fixed in passing: with auto-rotate on, “Set Front from view” ignored the turntable angle and could save the wrong front.

# Source-fidelity report

28 November 2026, IST, on an Apple M5 Mac with 16 GB of memory. The earlier SF3D baseline and mask-review study follows in the second half of this file.

## What changed

- **Photo camera and comparison.** SF3D always conditions on one camera: 1.6 units along −Z, 40° field of view, Y up. Projecting the output from that camera reproduced the framed input silhouette at IoU 0.986 for the shoe and 0.978 for the chair. Each SF3D model now keeps the exact framed cutout it was made from and the photo camera. It also records outline overlap, width and height against the photo, and depth ÷ width. When those suggest a problem, the owner gets plain advice about which extra view or measurement would help. Nothing is reported as an accuracy percentage.
- **Match Photo View.** Shows the model from the photo's own camera, with the photo overlaid at adjustable opacity. This camera is stored separately from the placement and moves with it.
- **Placement and measured size.** Set Front from the current view, tip or roll by 90°, rest on the floor, and enter one real dimension. The backend bakes this into a separate placed GLB. The viewer, GLB download, USDZ conversion and AR share link all receive that file. Sizes are labelled as measured only after the owner enters a measurement.
- **Scan mode.** 20–120 overlapping photos are reconstructed on the Mac by Apple Object Capture, which is free on Apple silicon and downloads nothing. It runs as an ordinary local job.
- **Import an exact model.** A `.glb` is validated like generated output, within 100,000 triangles and 10 MB.
- **Honest labels.** Round and Box modes now say they build a generic shape with the photo wrapped on it, not the object's own form.

## Diagnosis on real photos and generated images

There are five real photographs: chair, shoe, water bottle, toy and headphones. The five owner-supplied starter images (radio, sneaker, armchair, suitcase as the bag case, and robot) look AI-generated, so they are labelled as generated, not photographs. No physical object, reference scan or independent side or rear photo was available for any of them.

| Input | Kind | Outline overlap from photo camera | Width / height vs photo | Depth ÷ width | Texture ΔE (mean / p90) | L* shift | What the six views and photo view show |
|---|---|---:|---:|---:|---:|---:|---|
| Chair | real | 0.965 | 1.00 / 1.00 | 0.96 | 40.8 / 51.0 | +31.5 | Legs and seat kept; rear approximate |
| Shoe | real | 0.980 | 1.01 / 1.01 | 0.49 | 30.1 / 40.9 | +15.6 | Logo and sole kept |
| Bottle | real | 0.962 | 1.01 / 1.01 | 1.17 | 28.3 / 38.1 | +28.2 | **Mask error**: reflection baked into a false dark base, plus black blotches |
| Toy (cluttered) | real | 0.939 | 1.00 / 0.94 | 0.57 | 30.4 / 44.3 | +27.8 | **Missing parts**: arm and wheels lost to clutter; shallow (PCA thickness 0.135) |
| Headphones | real | 0.940 | 1.01 / 1.01 | 0.35 | 21.8 / 38.3 | +16.5 | **Mask error**: ragged hole where the yellow background filled the headband opening |
| Radio | generated | 0.990 | 1.00 / 1.01 | 0.84 | 18.0 / 36.2 | +9.4 | Clean |
| Sneaker | generated | 0.992 | 1.00 / 1.00 | 0.62 | 19.9 / 35.0 | +11.2 | Clean |
| Armchair | generated | 0.988 | 1.00 / 1.01 | 0.94 | 46.1 / 54.1 | +37.9 | **Colour change**: olive green renders lime |
| Suitcase (bag) | generated | 0.982 | 1.00 / 1.01 | 1.01 | 30.6 / 37.8 | +13.7 | Clean |
| Robot | generated | 0.986 | 1.02 / 1.00 | 0.92 | 10.8 / 18.3 | +5.3 | Clean |

[Side-by-side photo views](verification/source-fidelity/photo-view-comparison.jpg) · [Numbers](verification/source-fidelity/runs/diagnosis.json) · [Models and framed inputs](verification/source-fidelity/runs)

How to read it:

- **Camera-angle mismatch: none found.** Every model matches its own photo at 0.94–0.99 from the photo camera.
- **The front check cannot find mask errors.** The model faithfully copies whatever the mask included. The bottle and headphones score well while visibly wrong, so the mask review remains the fix. Against hand-traced reference masks, the automatic mask scored 0.713 (bottle) and 0.793 (headphones). Reviewed masks improved overlap from 0.525 to 0.912 and from 0.783 to 0.933, as described in the earlier study below.
- **Geometry distortion** shows up on the toy as missing parts and shallow depth. Hidden sides cannot be checked from one photo; see the scan comparison below.
- **Texture and lighting.** ΔE compares an unlit render of the texture with the photo where both show the object. Every texture is brighter than its photo (L* +5 to +38), consistent with SF3D removing shading; the lit viewer adds shading back, so this overstates what users see. The armchair's hue shift is a real colour change.

## One photo versus Scan mode, against known ground truth

Scan mode needs overlapping photos of a real object, and none were available. To get exact side and rear references, three textured meshes (shoe, headphones and chair) were rendered from 48 viewpoints: rings at 12°, 38° and 62° elevation, 16 per ring. Each was then rebuilt two ways:

- **One photo:** SF3D from one of those renders.
- **Scan:** Object Capture from all 48 renders.

Each result was aligned to the true mesh by similarity ICP. Distances are surface distances from every side, as a percentage of the reference bounding-box diagonal.

| Object | One photo: mean distance | One photo: p90 | Scan: mean distance | Scan: p90 | Scan time |
|---|---:|---:|---:|---:|---:|
| Shoe | 1.14% | 2.26% | **0.40%** | **0.65%** | 14.8 s |
| Headphones | 1.63% | 3.22% | **0.39%** | **0.61%** | 16.9 s |
| Chair | 1.97% | 5.11% | **0.62%** | **1.18%** | 13.4 s |

[Raw results](verification/source-fidelity/results.txt)

Failures and limits:

- **Plain surfaces.** Object Capture failed in 2 s on the plain, single-colour sample chair: smooth upholstery gives it nothing to match.
- **Memory.** It also failed (`processError`) whenever a warm SF3D process held memory on this 16 GB Mac. Swap was at 14 of 15 GB. Scan jobs now release the warm model first, and a test covers that.
- **Scale.** Scan output scale is arbitrary, so a measured dimension is still needed.
- **Not yet tested:** real phone photos and the client's M1 Air (8 GB).

## Browser verification

Local production build on port 3391 against an isolated API on 8391, with SF3D and Scan enabled.

- **Real shoe photo:** generated by SF3D in 44–52 s cold. Outline overlap 0.98, no flags.
- **Match Photo View**, operated by keyboard: the drawn model and the photo overlay overlap at **0.990** at 1280 px, **0.963** after saving a placement, and **0.835** at 375 px.
  - Two bugs were found and fixed on the way: model-viewer silently capped the field of view at 30°, and auto-rotate turned the model away from the photo angle.
  - Portrait viewers apply the field of view differently, so Match Photo View renders in a square stage.
- **Placement:** saving 28 cm height plus floor refetched the placed GLB. Reported dimensions were 30.8 × 28.0 × 15.1 cm.
- **Scan:** 48 photos uploaded and finished in 15 s, giving 14,348 triangles, a native texture and a 3.2 MB GLB.
- **Import:** the sample chair imported at its true 0.83 × 1.07 × 0.72 m.
- **Layout:** no horizontal scroll at 375 px. Panel controls are at least 44 px tall, except the floor checkbox's own 18 px box, whose 44 px label row is the click target.

[Screenshots and results](verification/source-fidelity/browser)

## Reproduce

```sh
sh scripts/setup-local-scan.sh                       # builds ~/vision3d-scan/vision3d-scan
.venv/bin/python verification/source-fidelity/diagnose.py verification/source-fidelity/runs
node verification/source-fidelity/photo_view.mjs verification/source-fidelity/runs
.venv/bin/python verification/source-fidelity/appearance.py verification/source-fidelity/runs
node verification/source-fidelity/orbit.mjs verification/reconstruction-quality/baseline/shoe.glb /tmp/orbit-shoe 16
~/vision3d-scan/vision3d-scan /tmp/orbit-shoe /tmp/scan-shoe reduced
~/vision3d-sf3d/venv/bin/python verification/source-fidelity/geometry.py \
  verification/reconstruction-quality/baseline/shoe.glb /tmp/single-shoe.glb /tmp/scan-shoe/*.obj
node verification/source-fidelity/browser.mjs verification/reconstruction/inputs/shoes.jpg /tmp/orbit-shoe \
  frontend/public/samples/sample-chair.glb
```

# Earlier study: SF3D reconstruction quality

28 November 2026, IST. Local SF3D on an Apple M5 Mac with 16 GiB RAM, macOS 27.2.1, using the CPU and the existing `ff21fc4` SF3D install. We used five real photos and the cached model weights. The evidence includes [six views of each baseline and reviewed result](verification/reconstruction-quality/six-view-comparison.jpg), [manual mask comparisons](verification/reconstruction-quality/edited-mask-comparison.jpg), and [texture and lighting comparisons](verification/reconstruction-quality/texture-comparison.jpg). The source photos and the SF3D input camera provide the visual reference. No reference scans or real rear-view photographs were available.

## 1. Unmodified baseline

The baseline was generated from Vision3D commit `206095cfc11ea09d762a9659a8622471d7b599f6` with automatic U²-Net segmentation, the original framing, and the default 1024 px matte bake. Cold worker startup took 26.82 seconds. Timing below starts once a worker request arrives and includes in-worker segmentation, inference and export. Peak RSS is the highest 100 ms process sample during each request in MiB. OS memory pressure, allocator reuse, caching and sampling cadence can affect this figure.

| Photo | Worker s | Peak RSS MiB | Vertices | Triangles | Bytes | Generated GLB |
|---|---:|---:|---:|---:|---:|---|
| Chair | 37.89 | 2276.0 | 11,869 | 19,253 | 697,184 | [GLB](verification/reconstruction-quality/baseline/chair.glb) |
| Sneaker on red | 26.92 | 2634.5 | 13,554 | 23,704 | 810,456 | [GLB](verification/reconstruction-quality/baseline/shoe.glb) |
| Water bottle | 23.26 | 4392.9 | 10,207 | 13,928 | 615,552 | [GLB](verification/reconstruction-quality/baseline/bottle.glb) |
| Toy in clutter | 23.33 | 3569.6 | 2,421 | 3,484 | 200,736 | [GLB](verification/reconstruction-quality/baseline/toy.glb) |
| Headphones | 23.62 | 2974.4 | 14,455 | 23,808 | 849,832 | [GLB](verification/reconstruction-quality/baseline/electronics.glb) |

The renderer uses six axis-aligned orthographic views and saves individual transparent PNGs in each run directory. SF3D's conditioning camera maps to the output's negative Z axis. The right and left views are named relative to that camera. The sneaker retains the side logo and recognizable sole silhouette, while the underside has little tread detail. The chair shows seat depth and visible legs, with approximate rear and underside detail. The clear bottle absorbed a reflection into its base. The toy has a plausible front texture over shallow geometry. The headphones' headband opening retains yellow background, and the unseen surfaces have weak material fidelity.

The four existing inputs and their hashes are listed under [source photos](verification/reconstruction/inputs/sources.json). The additional bottle is a resized, EXIF-stripped copy of the CC0 photograph by Jiafei Slay Queen. [Wikimedia Commons source](https://commons.wikimedia.org/wiki/File:Bottle_of_Water.jpg)

## 2. Foreground preview and mask review

The local preview endpoint returns a transparent full-frame PNG, aligned grayscale mask and suggested crop bounds. The workspace dialog lets users erase, restore, reset and adjust minimum opacity. The same source image accompanies the reviewed mask at submission. The server validates the mask, uses an inclusive object crop with transparent padding, removes color from fully transparent pixels and replaces contaminated RGB only on soft pixels within two pixels of high-confidence foreground. Isolated visible detail and opaque pixels keep their original color. The reviewed path stays on SF3D so a fallback cannot discard the edit. This capability is available in the creation workspace, including photos captured into that workspace.

U²-Net preview took 7.69–8.63 seconds per photo in fresh local subprocesses. The automatic masks still retained the bottle reflection and yellow inside the headband. The unedited reviewed path changed geometry and degraded headphone thickness and the toy's side view, so this evaluation retained the existing automatic path.

Two hand-traced edits were submitted to the real API. With the same human-edited reference mask for all versions of each object, approximate front silhouette overlap (IoU) moved from **0.525 to 0.912 for the bottle** and **0.783 to 0.933 for the headphones**. This comparison measures agreement with the edited mask. The bottle lost the prominent false base and the headphones recovered more of the headband opening. The headphones still look too thin from the side. For the cluttered toy, neither automatic pipeline produced a convincing volume. A valid GLB and high front overlap can coexist with these failures. [Edited GLBs and API results](verification/reconstruction-quality/edited)

Regression tests cover a red fringe, weak cast shadow, a detached thin strap, a shoe-sole edge, a foreground running into the source border, empty and mismatched masks, the endpoint capability gate, and delivery of the exact reviewed crop to a local-only worker. The synthetic regression inputs exercise specific pixel behavior. The geometry comparisons use real photos.

## 3. Texture size, roughness, normals and lighting

Both bakes in each row used the same reviewed input and the same matte settings. Vertex positions and triangle indices have matching hashes within each pair.

| Photo | Texture | Worker s | Peak RSS MiB | GLB bytes | Triangles |
|---|---:|---:|---:|---:|---:|
| Chair | 1024² | 28.33 | 3584.0 | 739,176 | 20,480 |
| Chair | 2048² | 28.71 | 3382.5 | 890,196 | 20,480 |
| Sneaker | 1024² | 18.98 | 3834.5 | 837,124 | 24,257 |
| Sneaker | 2048² | 26.33 | 3721.8 | 998,376 | 24,257 |

The 2048 px GLBs were about 19–20% larger. On the overlapping opaque front-view pixels, mean RGB changes were 1.92/255 for the chair and 2.20/255 for the shoe. These numbers measure change. The renders showed slight differences at texture edges, with no convincing repeatable detail gain at the tested viewing scale. The sequential run's RSS differences are observational. The 1024 px default remains in use.

The shoe's model-predicted material had roughness 0.121, metallic 0.0033 and a normal map. Roughness-only and normal-only versions preserve the same position and index data. Average RGB change was 7.06/255 for roughness alone and 1.91/255 for the normal map alone. A reduced key light under the same camera softened the highlights. Gloss and inferred surface detail can make the photo-derived texture look wet. The normal-mapped outputs drew Khronos' generated-tangent warning. Production remains matte at roughness 1.0 and metallic 0 with vertex normals and the base-color texture. [SF3D upstream implementation](https://github.com/Stability-AI/stable-fast-3d) · [Texture and light renders](verification/reconstruction-quality/reviewed)

## 4. Verification and quality estimates

Existing publication checks continued to validate GLB structure and embedded textures. The independent offline quality report records measured triangle and vertex counts, extent on each axis and degenerate triangles under its documented area tolerance. Its heuristic fields report PCA thickness, surface area within 15° of the dominant normal axis and optional normalized front-mask overlap. The flags identify near-planarity, limited thickness, dominant parallel surfaces, small triangles and poor silhouette overlap for visual review.

All five baseline files and both manually edited downloads independently parsed as textured meshes with nonzero 3D bounds and zero degenerate triangles. Six-angle review distinguishes the solid chair and sneaker from the shallow toy. The toy is flagged as thin in both versions, and the unedited reviewed headphones are flagged for thinness and dominant parallel surfaces. The bottle and headphones' inferred rear and underside textures remain approximate. Reports contain geometry measurements and estimates in separate fields. There is no reconstruction accuracy score.

The independent Khronos run covered 18 GLBs with zero errors. The two warnings came from the experimental normal-mapped variants. [Geometry and texture report](verification/reconstruction-quality/analysis.json) · [Khronos results](verification/reconstruction-quality/khronos.json) · [Khronos GLB validator](https://github.com/KhronosGroup/glTF-Validator)

The locally served production build was tested in Chromium at 375 px and 1280 px. The browser check exercised keyboard focus, brush editing, the opacity slider, mask submission and real SF3D generation. The cold sneaker job took 71.81 seconds and the downloaded GLB contained 26,028 triangles. Ruff, strict mypy, 49 backend tests, ESLint, TypeScript, 64 frontend tests and the Next.js production build passed. Three opt-in hosted inference tests were skipped. [Browser results and screenshots](verification/reconstruction-quality/browser)

## Reproduce

Use the local Python environments from [DEPLOYMENT.md](DEPLOYMENT.md), cached SF3D and U²-Net weights, and frontend dependencies. From the repo root:

```sh
git show 206095cfc11ea09d762a9659a8622471d7b599f6:backend/local_sf3d/infer.py > /tmp/vision3d-original-sf3d.py
.venv/bin/python verification/reconstruction-quality/benchmark.py /tmp/vision3d-baseline \
  --infer /tmp/vision3d-original-sf3d.py --baseline
.venv/bin/python verification/reconstruction-quality/benchmark.py /tmp/vision3d-reviewed
node verification/reconstruction-quality/material_variants.mjs /tmp/vision3d-reviewed/shoe-model-material.glb
node verification/reconstruction-quality/render.mjs /tmp/vision3d-baseline/*.glb /tmp/vision3d-reviewed/*.glb
VISION3D_TEST_LIGHT=soft node verification/reconstruction-quality/render.mjs /tmp/vision3d-reviewed/shoe*.glb
```

For an independent geometry report on an existing result:

```sh
cd backend
../.venv/bin/python -m app.quality ../verification/reconstruction-quality/edited/bottle.glb \
  --input-mask ../verification/reconstruction-quality/edited/bottle-mask.png \
  --front-render ../verification/reconstruction-quality/edited/bottle-front.png
```

For browser and mask tests, start an isolated API with `LOCAL_SF3D_HOME` configured, `LOCAL_FRONTEND_ORIGIN=http://127.0.0.1:3391` and port 8391. Build Next.js with `VISION3D_BACKEND_ORIGIN=http://127.0.0.1:8391`, start it at port 3391, then run the following from the repo root. Set `CHROME_PATH` if Chrome is outside the default macOS path.

```sh
.venv/bin/python verification/reconstruction-quality/edited_masks.py --out /tmp/vision3d-edited
node verification/reconstruction-quality/browser.mjs
```

Validate the GLBs with a standalone copy of Khronos' validator:

```sh
validator_dir=$(mktemp -d)
npm install --prefix "$validator_dir" gltf-validator@2.0.0-dev.3.10
GLTF_VALIDATOR_MODULE="$validator_dir/node_modules/gltf-validator" \
  node verification/reconstruction-quality/validate.mjs verification/reconstruction-quality/*/*.glb
```
