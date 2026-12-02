# Implementation checklist
Mark tasks complete only after verification.

## Phone video capture — 2 December 2026

- [x] Add four-frame extraction to phone capture links and the Guided Capture manual fallback. Reuse desktop extraction, review the selected frames, and submit only the chosen photos.
- [x] Verify frame mapping, replacement, and explicit submission in the phone integration test. Verify actual MP4 decoding and keyboard access in Chromium at phone and desktop widths.
- [x] Harden local video decoding for Safari. Wait for the first decoded frame, normalize generic MOV file types, and distinguish opening errors from seek errors. Verify AVC MP4 and HEVC MOV in desktop WebKit.
- [ ] Verify video decoding and gallery selection on physical iPhone and Android devices.

## Studio, Reconstruction & Post-Processing Expansion (Groups 1, 2 & 3) — 2 December 2026

### Group 1: Studio Exports, Sharing & Library Organization
- [x] Add backend & browser export for OBJ + MTL + texture `.zip` and repaired watertight binary `.stl` (scaled to `mm` when real dimensions are measured).
- [x] Add 360° turntable `.webm` video recording and transparent HD `.png` poster snapshot export.
- [x] Add embeddable `<iframe />` 3D viewer route (`/embed/[token]` + `/embed/sample`) with scoped framing headers and Copy Embed Code action.
- [x] Add model rename, tags, search/tag filtering, and side-by-side 3D model comparison in `My Models`.

### Group 2: Smarter Reconstruction & Capture Modes
- [x] Extend `Round` (`lathe.py`) and `Box` (`box.py`) modes with optional `back_image` photo wrapping and configurable `depth_ratio` (`Box` mode).
- [x] Add client-side walk-around Video-to-3D sharp keyframe extractor (Laplacian sharpness + angular sector selection) feeding Four-Photo Multiview and Scan modes.
- [x] Add specular highlight / glare suppression (`delight.py`) for single-photo, Round/Box, and multiview textures.
- [x] Add opt-in enclosed interior background hole clearing (`Clear enclosed holes`) in foreground mask review (`ForegroundDialog.tsx` + `images.py`).

### Group 3: PBR Materials, Mesh Decimation & 3D Callouts
- [x] Add PBR material presets (`default`, `matte`, `plastic`, `metal`, `ceramic`, `frosted_glass`) persisted into `{id}.placed.glb` for viewer, USDZ, and AR.
- [x] Add interactive UV-preserving mesh decimation / LOD export (`5k`, `15k`, `50k`, `Original` triangles) for fast web & mobile AR delivery.
- [x] Add 3D point-to-point surface ruler (`positionAndNormalFromPoint`) and persistent 3D annotation hotspot pins shared on `/ar/[token]` and `/embed/[token]`.
- [x] Pass Ruff and strict mypy across backend app and tests (42 files), ESLint, strict TypeScript, 21 Vitest suites (113 tests), and the Next.js production build. The full backend rerun passed 111 tests with 4 skipped. The Mac supervisor test passed both in isolation and as part of that rerun after an earlier startup timeout.

## Rebuild texture — 30 November 2026

- [x] Rebake photos on an owned multiview mesh without running shape inference. Verify the triangle coordinates and winding before publishing the private draft.
- [x] Compare the original and rebuilt texture in Unlit from shared camera presets. Let the owner save a separate model or discard the draft.
- [x] Verify owner access, restart recovery, saving, discarding and the real four-photo Nivea flow through GLB download. See [HANDOFF.md](HANDOFF.md).
- [ ] Compare with a straight-down photo of the Nivea cap and test glare handling across other materials.

## Detail-preserving mesh reduction — 30 November 2026

- [x] Add a crease-weighted candidate to the existing Hunyuan multiview reduction and pass through the legacy result when the candidate fails geometry checks.
- [x] Compare the same triangle budget on archived electronics, furniture and shoe meshes and verify a synthetic ring opening. Render all six archived reduced GLBs.
- [x] Pass Ruff, strict mypy, 105 backend tests (4 skipped), TypeScript, ESLint and 107 frontend tests.
- [ ] Verify the same flow with fresh guided photo sets and release after owner approval.

## Multiview texture quality — 30 November 2026

- [x] Rank and assign primary surface-patch views, blend agreeing colours, match side-photo exposure and constrain Top/Bottom to the ends.
- [x] Validate displaced print, unreliable overlaps and bottom spill in regression tests. Compare the old and new bake on five archived synthetic view sets with geometry held fixed. Mean colour error fell on all five at the measured sample views.
- [x] Verify all ten exported GLBs have matching geometry within each before/after pair and render in Chromium. Ruff, strict mypy, 100 backend tests (4 skipped), TypeScript, ESLint and 107 frontend tests passed.
- [ ] Verify the bake on real, labelled photos with a visible label seam, openings, or thin structures. Save before/after Unlit views and confirm that the chosen variant helps independently of camera refinement.
- [ ] Evaluate perspective and photo feature matching, then test mesh refinements against held-out views.
- [ ] Release after owner approval.

## Guided Capture first slice — 29 November 2026

- [x] Add a third capture option for bottles/cans and boxes/packages. Support a phone QR, the current device camera and the existing own-photos upload.
- [x] Add rear-preferred camera capture, optional level, first-shot framing, previous-photo overlay, manual shutter, and motion/sharpness checks for the three-second auto-capture countdown.
- [x] Review cut-outs after each shot, preserve accepted photos in the fallback, and route the captured slots through the established multiview job. Verify the turntable prints on one A4 or Letter page.
- [x] Run the backend and frontend suites, production build and local Chromium checks. Chromium used a recorded camera source and received a real foreground preview.
- [ ] Test camera and orientation on iPhone and Android and run the staff trial in [TESTING.md](TESTING.md).
- [ ] Deploy the feature after approval.

## Four-photo fidelity — 29 November 2026

- [x] Align adjacent views from shared surface colour. The synthetic cylinder test recovered 80°, 171° and 252° for turns of 80°, 170° and 250°, with lower Lab disagreement at all three overlaps. Expose per-view azimuth offsets.
- [x] Fill unseen surfaces using well-facing, unshadowed colours. Changed the number of dark samples on the synthetic bottom from 256/256 to 0/256 at the 12 L* threshold.
- [x] Add a nonblocking blur warning and preview selected cut-outs when the backend supports it. Eight real foreground requests returned 200 across 375 px and 1280 px Chromium checks.
- [x] Calibrate Studio Textured exposure at 0.95. On the measured sneaker, Textured averaged +3.6% brightness and +4.1% saturation relative to Unlit.
- [x] Run Ruff, strict mypy and pytest (94 passed, 4 skipped), TypeScript, ESLint, Vitest (100 passed), and an isolated Next.js production build.
- [x] Add optional Top and Bottom texture photos on desktop and phone. The fixed synthetic mesh increased observed texture coverage from 62.0% to 93.9%. The updated backend suite passed 95 tests with 4 skipped, and the frontend suite passed 100 tests.
- [ ] Run the real non-quarter-turn bottle photos through local Hunyuan3D-2mv and compare before/after Unlit six-view sheets. Awaiting the four original photos.
- [ ] Release after owner approval.

See [RECONSTRUCTION_QUALITY_REPORT.md](RECONSTRUCTION_QUALITY_REPORT.md) for the measurements and reproduction commands.

## Reconstruction quality overhaul — 28 November 2026

- [x] Root-cause the armchair: input colour matches the source, SF3D's albedo head makes it 2.3× brighter; viewer lighting is not the cause. SF3D returns the object in the photo camera's tilted frame with its back facing front.
- [x] Source-guided texture: project the photo (2048-px copy, worker framing crop) onto observed texels with occlusion and facing weight; per-material linear-RGB gains for the rest; gutter dilation. ΔE fell on all ten regression inputs (e.g. armchair 46.0 → 7.4).
- [x] Upright pose and face-front, with the photo camera moved to match; flat results flagged instead of posed.
- [x] Unlit inspection mode; Set Front now accounts for the auto-rotate turntable.
- [x] Size: mm/cm/m/in, any of width/height/depth measured, optional independent stretch, measured vs estimated labels, dimension labels in the viewer, reset. Shared through the placed GLB to viewer, download, USDZ (converted from it) and AR.
- [x] Sharing: native share sheet, visible copy failure with selectable link, list and revoke live links by id, measured size on the public page. Tested without owner cookies.
- [x] Benchmark SF3D, TripoSR and Hunyuan3D-2mini (shape) on identical cutouts; TRELLIS and SPAR3D assessed (NVIDIA-only / gated). See RECONSTRUCTION_BENCHMARK.md.
- [x] Hybrid shape step (opt-in, licence accepted): Hunyuan3D-2mini shape registered and outline-fitted to SF3D, textured from photo and SF3D, gated against SF3D's outline. 8 of 9 regression cases accepted; headphones rejected.
- [ ] Measure the hybrid on the client's 8 GB M1 Air before enabling it there.
- [x] Four-photo mode (Hunyuan3D-2mv): endpoint, worker, per-photo camera fit, multi-photo texture, upload UI. Synthetic armchair: shape error 0.97% vs 1.68% front-only, 70% of surface from photos.
- [ ] Test four-photo mode with real photos of a physical object.
- [ ] Owner decision: request SPAR3D access on Hugging Face if it should be benchmarked.
- [ ] Physical AR on iPhone and Android with a measured object.
- [ ] Deploy to the live backend after approval; regenerate existing models to get the new texture and pose.

See [RECONSTRUCTION_QUALITY_REPORT.md](RECONSTRUCTION_QUALITY_REPORT.md).

## Source fidelity — 28 November 2026

- [x] Diagnose five real photos and five labelled generated images from SF3D's own photo camera. Separate mask errors, camera mismatch, geometry and texture. Keep framed inputs, models and photo-view renders.
- [x] Keep the framed cutout and photo camera with each SF3D model. Record outline overlap, proportions and depth, and show advice instead of an accuracy score.
- [x] Add Match Photo View, aligned at 0.990 (1280 px), 0.963 after placement and 0.835 (375 px). Fix model-viewer's 30° field-of-view cap and stop auto-rotate while matching.
- [x] Persist Set Front, upright turns, floor and measured size in a placed GLB used by the viewer, download and AR share. Covered by backend and frontend tests.
- [x] Add Scan mode with Apple Object Capture. Against ground truth it was 3–4× closer than one photo (mean 0.39–0.62% vs 1.14–1.97%). Scans release the warm model first.
- [x] Add validated `.glb` import for exact existing models. Relabel Round and Box modes as generic shapes.
- [x] Backend: 70 passed, 4 skipped. Frontend: 78 tests passed. Lint, types and production build pass. Live browser check passed for photo, Match Photo View, placement, Scan and import.
- [ ] Scan a real object from phone photos, and record measured side, rear and size references.
- [ ] Run Scan mode on the client's M1 Air (8 GB).
- [ ] Find a free, commercial-use segmentation model that handles reflections and enclosed holes. U²-Net is still the automatic mask; background-colour hole removal was rejected because it removed real shoe pixels.

See [RECONSTRUCTION_QUALITY_REPORT.md](RECONSTRUCTION_QUALITY_REPORT.md).

## AR and release rehearsal — 28 November 2026

- [x] Review the latest remote audit and apply the worker cancellation, protocol recovery and TripoSR geometry-budget fixes. Verify the two-request queue with real local inference.
- [x] Check desktop GLB and USDZ download, the SDK's Quick Look package and the guest 3D fallback. Cover share expiry and owner-only revocation in the backend suite.
- [x] Exercise a live Quick Tunnel outage and restore the Vercel alias to a healthy backend origin. Separate worker status from API reachability and test supervisor and status-poll recovery.
- [x] Rerun the live rehearsal after restoration. Verify SF3D, browser downloads, decoded QR, cookie-free asset delivery and revocation after deletion. Verify the public camera UI with a browser fixture.
- [x] Measure cold startup, warm inference, texture work, sampled memory, CPU and system GPU activity on the M5.
- [ ] Provision and verify a named Cloudflare route with a stable hostname. The public rehearsal uses a Quick Tunnel.
- [ ] Record hands-on iPhone and Android outcomes, including scan, placement, tracking, rotation, scaling and return over separate networks.

See [RELEASE_REPORT.md](RELEASE_REPORT.md), [AR_DEVICE_TESTING.md](AR_DEVICE_TESTING.md) and [DEPLOYMENT_CHECKLIST.md](DEPLOYMENT_CHECKLIST.md).

## Workspace & 3D inspection UX improvements — 28 November 2026

- [x] Replace the full-width emerald generation banner with a compact inline status pill (`role="status"`, `"3D model generated and validated."`, and `Details` link) inside the viewport top bar.
- [x] Add side-by-side Before (`Source 2D`, with `Photo`/`Cutout` toggle when a reviewed mask exists and `Align 3D Front`) and After (`3D Model`) comparison without unmounting the 3D canvas or re-fetching the GLB.
- [x] Upgrade local SF3D background-removal preview and mask editing (`POST /v1/preprocessing/foreground` and `foreground_mask` on `POST /v1/jobs`) with `Fine`/`Medium`/`Broad` brush presets, `Show cutout`/`Show mask` view toggle, dark checkerboard transparency backdrop, reviewed cutout preview badge in `ImageInputPanel`, and preserved `44px` touch targets and keyboard `Tab`/arrow/`Space` flow.
- [x] Add `Top` and `Bottom` camera presets alongside `Perspective`, `Front`, `Rear`, and `Side`, unlocking full polar orbit bounds (`0deg`–`180deg`) in `<model-viewer>` and Three.js across `/create` and `/models/[id]`.
- [x] Add real untextured `Geometry` (matte studio clay) inspection mode alongside `Textured` and `Wireframe`, reusing the in-memory GLB blob URL with zero duplicate network requests.
- [x] Add optional studio `Grid` (perspective floor grid in Textured mode and 3D `GridHelper` in Geometry/Wireframe modes) and `Lighting` controls (`Studio`, `Soft`, and `Contrast` presets, `Exposure` slider, and `Shadows` toggle).
- [x] Provide clear labels and an expandable comparison explaining `AI`, `Round`, and `Box` reconstruction modes, and gate `Quality` controls strictly on backend `/health` capability advertisement (hidden when unsupported).
- [x] Refine 3D viewport object framing, suppress `<model-viewer>`'s redundant top progress line, and verify desktop (`1440px`, `1280px`) and mobile (`390px`, `375px`) layouts with 49 backend tests, 65 frontend Vitest tests, ESLint, strict TypeScript, production Next.js build, `pnpm test:browser`, and live local SF3D foreground-preview browser checks.

## SF3D reconstruction quality — 28 November 2026

- [x] Reconstruct chair, sneaker, water bottle, toy and headphones with the original pipeline. Save the meshes, timings, sampled memory and six views.
- [x] Return a transparent PNG and mask from local SF3D preprocessing. Add workspace mask review, brush tools and opacity adjustment. Cover red edges, shadows and thin silhouettes in regression tests.
- [x] Compare 1024 px and 2048 px at identical geometry. Evaluate roughness, normal mapping and test lighting. Retain the existing 1024 px matte default.
- [x] Add optional offline geometry and silhouette diagnostics. Keep heuristic flags separate from measured geometry and structural validation.
- [x] Regenerate all five categories and compare six views. Submit hand-edited bottle and headphone masks to the real API and independently validate the downloads. A cluttered toy still reconstructs as a thin surface. Hidden surface accuracy remains unverified without reference scans.
- [x] Verify keyboard mask editing, live SF3D and GLB download using a local production frontend. Pass 49 backend tests, 64 frontend tests, lint, type checks and production build.

See [RECONSTRUCTION_QUALITY_REPORT.md](RECONSTRUCTION_QUALITY_REPORT.md) for commands, output and limitations.

## Current status — 27 November 2026

**Initial geometry spike.** Live testing produced three real shape-only GLBs from Hunyuan3D-2, and all three passed geometry checks and a browser orbit through 360°. Its texture route failed and the toy request hit GPU quota. Community CPU TripoSR also returned valid vertex-colored GLBs and OBJ files for the sneaker and toy photos. CPU TripoSR is the geometry demo primary and Hunyuan shape-only is the quota-dependent fallback. No provider-native texture route qualified during that spike. The backend phase below verified texture baking from vertex colors. Mobile AR and USDZ are pending.

See [AI_RESEARCH.md](AI_RESEARCH.md) for the provider matrix and [HANDOFF.md](HANDOFF.md) for the remaining work. The earlier Stability AI spike is retained in [verification/phase0/RESULTS.md](verification/phase0/RESULTS.md).

## Backend phase — 27 November 2026

FastAPI upload, queue, provider worker, validation, storage, library, deletion, download, health and sharing endpoints are implemented. Two real CPU TripoSR uploads produced embedded textured GLBs that passed download, validation and browser orbit checks. A live Hunyuan fallback attempt returned `QUOTA_EXCEEDED`. Ruff, strict mypy, dependency checks and 12 automated tests passed. Two live primary cases passed. Provider ownership and mobile AR remain open. Frontend consent and proxy wiring were verified in the integration phase below.

Run from `backend/` with `uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log` and a configured provider. Use `python -m pytest -q` for automated tests, or `VISION3D_RUN_LIVE=1 python -m pytest -q tests/test_live.py` for live primary inference. Endpoints, setup, results and limitations are in [HANDOFF.md](HANDOFF.md) and [API.md](API.md).

## Frontend integration — 27 November 2026

- [x] Connect upload, server job polling, cancellation, retries, and model retrieval through the same-origin proxy. Reload resumes the saved job URL and no percentage is shown for indeterminate stages.
- [x] Synchronize generated models and persistent job history from FastAPI. Verify server-reported model metadata and same-origin downloads.
- [x] Test browser upload through live TripoSR and download. The sneaker job succeeded in 103.2 s. The downloaded 2,608,380-byte GLB had 63,725 triangles and passed Khronos validation with zero errors or warnings. Verified history after reload, live cancellation, and retry readiness after a real provider timeout.
- [x] Check 375px and 1280px layouts and keyboard focus through the upload controls. Lint, type checking, 22 Vitest tests, and the production build passed.

See [HANDOFF.md](HANDOFF.md) and [browser verification artifacts](verification/frontend-live). Native phone AR and USDZ acceptance remain open.

## Mobile camera and AR integration — 27 November 2026

- [x] Implement rear-preferred camera capture, denial recovery, native and gallery fallback, preview and consent-gated inference. Local HTTPS Chromium capture from a test-camera feed succeeded through live TripoSR.
- [x] Verify the desktop QR, expiring token, guest model identity, GLB MIME, range support, and fallback viewer over isolated HTTPS.
- [x] Configure WebXR, Scene Viewer and Quick Look via Model Viewer. Verify automatic textured USDZ packaging with `usdchecker --arkit --strict`. Frontend lint, type checking, 34 Vitest tests and the production build passed. Backend Ruff, strict mypy and 12 tests passed.
- [ ] Verify a public HTTPS deployment and finish the [physical iPhone/Android checklist](AR_DEVICE_TESTING.md). Public HTTPS deployment verified on 27 November 2026 at https://vision3d-sigma.vercel.app, with a laptop backend behind a Quick Tunnel; see [verification/deployed](verification/deployed). The physical iPhone/Android checklist is still open. No native placement, tracking or gesture results are claimed.

## Audit resolution — 27 November 2026

- [x] Address Safari-compatible cancellation, queue/execution timeouts, periodic retention, trusted edge rate limiting, viewer transfer reuse and dependency advisories. Added regression coverage for each significant code change.
- [x] Verify browser upload through download and QR with a reproducible production fixture, measure coverage, and run a fresh live community generation. See [AUDIT_RESOLUTION.md](AUDIT_RESOLUTION.md).
- [ ] Validate the owned provider route and run physical iPhone/Android acceptance over a public HTTPS deployment. These remain release blockers.

## Phase 0: Feasibility gate
- [ ] Verify free provider terms, quota, live endpoint and license.
- [x] Run actual image-to-3D test; save and inspect real GLB. Verified three Hunyuan shape-only GLBs and two vertex-colored TripoSR GLBs.
- [ ] Test GLB in model-viewer and mobile AR; confirm USDZ path.
- [x] Record results and select primary provider. CPU TripoSR verified for the demo with texture baking. Owned deployment remains pending.

## Phase 1: Foundation
- [x] Scaffold Next.js and FastAPI; configure lint, tests and env examples.
- [x] Implement dark copper design tokens and responsive workspace. Verified across desktop (1440×900), tablet (834×1194), and mobile (390×844) against `design-reference.png` with reusable UI design system (`frontend/components/ui/`).
- [x] Add upload, camera input, preview, validation and sample labeling. Includes JPEG/PNG/WebP + 10 MB + decoded dimension validation, `capture="environment"` camera input, external processing consent checkbox, and explicit sample GLB labeling.

## Phase 2: Backend
- [x] Implement session ownership, job persistence and worker.
- [x] Integrate verified provider adapter and real generation.
- [x] Validate/store GLB, implement polling and error/retry handling.
- [x] Add model metadata, library and deletion.

## Phase 3: Viewer
- [x] Integrate model-viewer with orbit, zoom, pan, reset, auto-rotate and fullscreen. Implemented unified `InteractiveModelCanvas` with Google `<model-viewer>` (`environment-image="neutral"`, `tone-mapping="commerce"`, `shadow-intensity="1.25"`, `shadow-softness="0.82"`), Front/Rear/Side/Perspective camera presets, primary-drag Pan mode, actual backend + runtime GLB metadata, and clean GPU resource disposal on model switch. Reproduced in production Chromium using the archived real sneaker GLB through the test-only API runner. See the audit browser evidence.
- [x] Implement download and responsive controls. Supports `?download=true` for backend GLBs, Export Dialog, and desktop/mobile layouts.
- [x] Add wireframe only if actually implemented. Implemented client-only `ThreeWireframeCanvas` (`three` + `GLTFLoader` + `OrbitControls`, copper wireframe over obsidian occluder + ground shadow + explicit GPU geometry/material/texture/renderer disposal) wired to the Textured/Wireframe toggle and verified in Chromium using the archived generated sneaker GLB, with no additional API download across modes.

## Phase 4: AR
- [x] Implement expiring share tokens, QR dialog and mobile route. Backend share endpoints, polished desktop `QrArDialog` (`View in Your Space` with 2-step scan guide, live remaining-time badge, and localhost HTTPS guard), and `/ar/[token]` (plus `/ar/sample`) verified in browser; physical phone verification pending below.
- [x] Configure HTTPS model URLs and MIME/CORS. Verified on isolated HTTPS and on the public Vercel deployment: `model/gltf-binary`, `no-store`, `Access-Control-Allow-Origin: *`, HEAD and a `206` range response for a cookie-free guest. Device acceptance is pending.
- [x] Implement Quick Look and Scene Viewer/WebXR launch with fallback. `<model-viewer ar ar-modes="webxr scene-viewer quick-look">` with neutral studio lighting, GLB loading overlay, touch-friendly presets/auto-rotate/reset, real `canActivateAR` detection, `View in Your Space` CTA, and honest unsupported-device 3D fallback card (iOS Safari Quick Look & Android Chrome ARCore guidance, zero fake in-AR controls) verified at `390×844`; physical phone verification pending below.
- [ ] Test actual iPhone and Android placement and scaling.

## Phase 5: Quality and delivery
- [x] Add loading, empty, error and accessibility states. Implemented across all 13 screens plus polished mobile camera capture (permission guidance, copper framing brackets, in-dialog captured preview review, and iOS/Android permission recovery) and safe-area mobile navigation. Final 4-breakpoint (`1440px`, `1280px`, `768px`, `390px`) visual & UX audit recorded in [VISUAL_REVIEW.md](VISUAL_REVIEW.md); verified with 38 Vitest tests, strict typecheck, ESLint, and production build with zero console or WebGL errors.
- [ ] Run unit, integration, E2E and device tests.
- [ ] Deploy within approved budget; verify real inference and AR. Free deployment is live: Vercel Hobby frontend plus a laptop backend behind a Cloudflare Quick Tunnel, at no cost. Real inference was verified twice through the public URL (127.6 s via script, 89.7 s via browser), and the desktop QR decodes to the public share URL. Still open: a durable always-on backend (Oracle Cloud Always Free or similar, needs your account) and AR on physical phones.
- [ ] Update README with actual commands, screenshots, limitations and test results.
- [ ] Prepare college demo: upload → generate → rotate → QR → AR.

## Independent audit — 28 November 2026

See [AUDIT_REPORT.md](AUDIT_REPORT.md). Fixed and tested in this audit: A-1 (stale model reply after a cancel during load) and A-2 (fallback now logged). Remaining:

- [ ] A-5 (P1): set up a named Cloudflare tunnel so the site survives restarts (owner: needs a domain)
- [ ] A-6 (P1): run AR_DEVICE_TESTING.md on one iPhone and one ARCore Android phone
- [x] A-3 (P2): TripoSR re-extracts on a coarser grid when over the 100k-triangle budget (headphones verified)
- [ ] S-1 (P2): per-visitor upload rate limit behind Vercel and the tunnel (approve design)
- [ ] S-2 (P2): hide `/docs` and `/openapi.json` on the public backend
- [ ] S-3 (P2): decide the community Space fallback: turn it off, or reword the consent
- [ ] A-2 UI (P2): show which model made the result, with a note when it was the backup
- [ ] A-11 (P3): raise `/create` buttons and the consent checkbox to 44 px hit areas
- [ ] A-12 (P3): decide whether before/after comparison and a geometry mode are wanted
- [ ] Test in a current Firefox and in Safari on a Mac and an iPhone; install a frontend coverage tool
