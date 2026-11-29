# Testing
Unit: image decoding and limits, adapter errors, status transitions, token expiry, GLB validation. Integration: real provider smoke test with a chair and a shoe; test quota, timeout, malformed output and fallback. Mock provider only in automated tests. E2E: upload → job → real GLB → rotate → download → QR → mobile page. Verify downloads open in an independent 3D viewer. Test mobile capture permission denied, unsupported AR, expired link, slow network, retry and deletion. Test keyboard and responsive layouts. Device acceptance: iPhone Safari Quick Look and compatible Android Chrome Scene Viewer/WebXR. Record actual devices, results and unresolved failures. Do not claim tests run unless executed.

## Guided Capture device checklist and staff trial

Use a reachable HTTPS test environment with local multiview and foreground preview enabled. Record the iOS/Safari and Android/Chrome versions and log each result separately. Desktop browser emulation does not establish phone sensor or physical camera behaviour.

- Open **Guided Capture → Open on phone**, scan the QR and choose **Bottle or can**. Test camera denial and the own-photos fallback. Check that the rear camera is preferred after granting access.
- Verify the optional level with an upright, tilted, and horizontal phone. Test denied or unavailable orientation permission and use the manual framing guide.
- Print the sheet on A4 or Letter. Place a fixed pointer at Front. Use an asymmetric object to verify that successive counter-clockwise turns reach Right, Back, and Left and that the texture lands on the corresponding sides in the finished GLB.
- Keep the camera still and turn the object during auto-capture. Confirm that motion resets the three-second countdown, a blurred shot waits, and a steady sharp view starts counting after one second. Repeat with overhead light flicker, and switch apps during the countdown to check that the camera stops.
- Review every cut-out. Retake one shot with an obvious hand or glare. Verify the framing outline and previous-photo overlay on the next side, the manual shutter, optional top/bottom, and one complete handoff into a real generation job.

For the trial, have 3–5 non-expert staff members capture the same bottle and box using both the guided and current four-photo flows. Split the starting flow as evenly as possible. Keep the view count and lighting consistent across the two flows. Time capture and review separately from generation. The trial goal is for most people to finish each object within three minutes with at most one retake.

Log person ID, device, object, flow and order, elapsed capture time, number and reason for retakes, generation time and result, and the largest estimated per-side azimuth offset. Review Unlit screenshots for label seams, glare, stray background and base appearance. Report how many estimates were available. If more than about a third of guided sets show offsets over about 15° and the visible failures match, evaluate slow-spin video. The estimates are a trial signal and do not independently establish the physical turn.

At five participants, the two objects and two flows total 20 serial jobs. At the previously observed 5–10 minutes per build, plan for roughly 1 hour 40 minutes to 3 hours 20 minutes. Batch them on the Mac and keep the capture clock independent.
