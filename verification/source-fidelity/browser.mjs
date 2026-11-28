// Browser check of Match Photo View, placement, Scan mode and import against a local production build.
// Needs the isolated API on 8391 (LOCAL_SF3D_HOME and LOCAL_SCAN_BINARY set) and Next.js on 3391.
// Usage: node browser.mjs <photo> <folder of overlapping scan photos> <exact model .glb>
import assert from "node:assert/strict";
import { mkdir, readdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "../../frontend/node_modules/playwright-core/index.mjs";

const origin = process.env.VISION3D_BROWSER_ORIGIN || "http://127.0.0.1:3391";
const [photo, scanFolder, exactModel] = process.argv.slice(2);
const evidence = path.join(fileURLToPath(new URL(".", import.meta.url)), "browser");
await mkdir(evidence, { recursive: true });
const results = {};
const browser = await chromium.launch({
  executablePath: process.env.CHROME_PATH || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
});

// Overlap between the rendered model and the photo overlay, both read from the page as drawn.
const overlayOverlap = (page) => page.evaluate(async () => {
  const viewer = document.querySelector("model-viewer");
  const overlay = viewer.parentElement.querySelector("img[aria-hidden='true']");
  const box = viewer.getBoundingClientRect();
  const frame = overlay.getBoundingClientRect();
  const load = (src) => new Promise((resolve) => { const image = new Image(); image.onload = () => resolve(image); image.src = src; });
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(box.width);
  canvas.height = Math.round(box.height);
  const context = canvas.getContext("2d", { willReadFrequently: true });
  context.drawImage(await load(viewer.toDataURL("image/png")), 0, 0, canvas.width, canvas.height);
  const model = context.getImageData(0, 0, canvas.width, canvas.height).data;
  context.clearRect(0, 0, canvas.width, canvas.height);
  context.drawImage(await load(overlay.src), frame.left - box.left, frame.top - box.top, frame.width, frame.height);
  const source = context.getImageData(0, 0, canvas.width, canvas.height).data;
  let both = 0;
  let either = 0;
  for (let i = 3; i < model.length; i += 4) {
    const a = model[i] >= 200;
    const b = source[i] >= 128;
    both += a && b;
    either += a || b;
  }
  return both / either;
});

async function waitForJob(page, response) {
  assert.equal(response.status(), 202, await response.text());
  const { job_id: jobId } = await response.json();
  const started = Date.now();
  for (;;) {
    const job = await (await page.request.get(`${origin}/api/v1/jobs/${jobId}`)).json();
    if (job.status === "succeeded" || job.status === "failed") return { ...job, seconds: (Date.now() - started) / 1000 };
    assert.ok(Date.now() - started < 300000, "job timed out");
    await page.waitForTimeout(1000);
  }
}

try {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await page.goto(`${origin}/create`);
  await page.locator('input[type="file"]').first().setInputFiles(photo);
  const accepted = page.waitForResponse((reply) => reply.url().endsWith("/api/v1/jobs") && reply.request().method() === "POST");
  await page.getByRole("button", { name: "Generate 3D", exact: true }).click();
  const job = await waitForJob(page, await accepted);
  assert.equal(job.status, "succeeded");
  const model = await (await page.request.get(`${origin}/api/v1/models/${job.model_id}`)).json();
  results.photo_job = { seconds: job.seconds, provider: job.provider, fidelity: model.fidelity };
  await page.waitForFunction(() => document.querySelector("model-viewer")?.loaded, null, { timeout: 120000 });

  // Match Photo View: keyboard only, then measure how well the drawn model sits on the photo.
  const match = page.getByRole("button", { name: "Match Photo View" });
  await match.focus();
  assert.ok(Number.parseFloat(await match.evaluate((el) => getComputedStyle(el).outlineWidth)) >= 1 ||
    (await match.evaluate((el) => getComputedStyle(el).boxShadow)) !== "none", "focus ring missing");
  await page.keyboard.press("Enter");
  assert.equal(await match.getAttribute("aria-pressed"), "true");
  await page.locator("model-viewer ~ img[aria-hidden='true']").waitFor();
  await page.waitForTimeout(2500);
  results.overlay_overlap_1280 = await overlayOverlap(page);
  await page.screenshot({ path: path.join(evidence, "match-photo-1280.jpg"), quality: 85 });

  // Placement: real height, floor, saved and refetched for viewer, download and AR.
  await page.getByLabel("Real size (cm)").fill("28");
  await page.getByLabel(/Rest on the floor/).check();
  const glbRefetch = page.waitForResponse((reply) => reply.url().includes(`/models/${model.id}/glb?placement=`));
  await page.getByRole("button", { name: "Save placement" }).click();
  await page.getByText(/now use this placement/).waitFor();
  assert.equal((await glbRefetch).status(), 200);
  const placed = await (await page.request.get(`${origin}/api/v1/models/${model.id}`)).json();
  assert.ok(Math.abs(placed.measured_dimensions_m[1] - 0.28) < 1e-6);
  results.placement = { measured_dimensions_m: placed.measured_dimensions_m, photo_camera: placed.photo_camera };
  await page.getByText(/From your measurement/).waitFor();
  await page.waitForFunction(() => document.querySelector("model-viewer")?.loaded);
  await page.waitForTimeout(2500);
  results.overlay_overlap_after_placement = await overlayOverlap(page);
  await page.locator("#source-fidelity-heading").scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(evidence, "placement-1280.jpg"), quality: 85, fullPage: true });

  await page.setViewportSize({ width: 375, height: 812 });
  await page.waitForTimeout(2500);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 375);
  results.overlay_overlap_375 = await overlayOverlap(page);
  await page.locator("model-viewer").scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(evidence, "match-photo-375.jpg"), quality: 85 });
  const small = await page.locator("#source-fidelity-heading").locator("xpath=ancestor::section[1]")
    .locator("button:visible, input:visible, select:visible").evaluateAll((items) =>
      items.map((item) => [item.textContent?.trim() || item.getAttribute("aria-label") || item.id,
        item.getBoundingClientRect().height]).filter(([, height]) => height < 44));
  results.panel_controls_under_44px_at_375 = small;
  await page.setViewportSize({ width: 1280, height: 900 });

  // Scan mode with the overlapping photo set.
  const scanPhotos = (await readdir(scanFolder)).filter((name) => /\.(jpe?g|png)$/i.test(name)).sort()
    .map((name) => path.join(scanFolder, name));
  await page.getByLabel(/Scan from/).setInputFiles(scanPhotos);
  const scanAccepted = page.waitForResponse((reply) => reply.url().endsWith("/api/v1/scans"));
  await page.getByRole("button", { name: `Scan ${scanPhotos.length} photos` }).click();
  const scan = await waitForJob(page, await scanAccepted);
  assert.equal(scan.status, "succeeded", JSON.stringify(scan.error));
  const scanned = await (await page.request.get(`${origin}/api/v1/models/${scan.model_id}`)).json();
  results.scan_job = { photos: scanPhotos.length, seconds: scan.seconds, triangles: scanned.triangles,
    appearance: scanned.appearance, bounds_extent: scanned.bounds_extent, byte_size: scanned.byte_size };
  await page.waitForURL(/job=/);
  await page.waitForFunction(() => document.querySelector("model-viewer")?.loaded, null, { timeout: 120000 });
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(evidence, "scan-1280.jpg"), quality: 85 });

  // Import an exact model.
  const importAccepted = page.waitForResponse((reply) => reply.url().endsWith("/api/v1/models/import"));
  await page.getByLabel("Import an exact model (.glb)").setInputFiles(exactModel);
  const imported = await waitForJob(page, await importAccepted);
  assert.equal(imported.status, "succeeded", JSON.stringify(imported.error));
  const exact = await (await page.request.get(`${origin}/api/v1/models/${imported.model_id}`)).json();
  results.import_job = { provider: imported.provider, bounds_extent: exact.bounds_extent, triangles: exact.triangles };
  await page.waitForFunction(() => document.querySelector("model-viewer")?.loaded, null, { timeout: 60000 });
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(evidence, "import-1280.jpg"), quality: 85 });
} finally {
  await browser.close();
  await writeFile(path.join(evidence, "results.json"), JSON.stringify(results, null, 2) + "\n");
  console.log(JSON.stringify(results, null, 2));
}
