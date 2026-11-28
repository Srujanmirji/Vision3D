// Render a reference GLB from many overlapping viewpoints, as a synthetic Scan-mode photo set with known
// ground truth. Usage: node orbit.mjs <model.glb> <output folder> [views per ring]
import { createServer } from "node:http";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { chromium } from "../../frontend/node_modules/playwright-core/index.mjs";

const [glb, out, perRing = "16"] = process.argv.slice(2);
const three = new URL("../../frontend/node_modules/three/", import.meta.url);
const page = `<!doctype html><script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script>
<script type="module">
import * as T from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
const size = 1200;
const renderer = new T.WebGLRenderer({antialias:true, preserveDrawingBuffer:true});
renderer.setSize(size, size); renderer.setPixelRatio(1); renderer.setClearColor(0x8a8d91, 1);
window.render = async (perRing) => {
  const {scene} = await new GLTFLoader().loadAsync("/model.glb");
  const box = new T.Box3().setFromObject(scene);
  const center = box.getCenter(new T.Vector3());
  const radius = box.getSize(new T.Vector3()).length() / 2;
  scene.add(new T.HemisphereLight(0xffffff, 0x777777, 2.2));
  const key = new T.DirectionalLight(0xffffff, 1.2); key.position.set(1, 2, 1.5); scene.add(key);
  const camera = new T.PerspectiveCamera(45, 1, radius / 20, radius * 20);
  const frames = [];
  for (const elevation of [12, 38, 62]) {
    for (let i = 0; i < perRing; i++) {
      const azimuth = (i + (elevation === 38 ? 0.5 : 0)) / perRing * Math.PI * 2;
      const e = elevation * Math.PI / 180, distance = radius * 2.6;
      camera.position.set(center.x + distance * Math.cos(e) * Math.sin(azimuth), center.y + distance * Math.sin(e),
        center.z + distance * Math.cos(e) * Math.cos(azimuth));
      camera.lookAt(center);
      renderer.render(scene, camera);
      frames.push(renderer.domElement.toDataURL("image/jpeg", 0.92));
    }
  }
  return frames;
};
</script>`;
const mesh = await readFile(glb);
const server = createServer(async (request, response) => {
  const url = new URL(request.url, "http://localhost");
  try {
    if (url.pathname === "/") response.writeHead(200, {"Content-Type": "text/html"}).end(page);
    else if (url.pathname === "/model.glb") response.writeHead(200, {"Content-Type": "model/gltf-binary"}).end(mesh);
    else if (/^\/three\/(build|examples\/jsm)\/[\w/.-]+\.js$/.test(url.pathname))
      response.writeHead(200, {"Content-Type": "text/javascript"}).end(await readFile(new URL(url.pathname.slice(7), three)));
    else response.writeHead(404).end();
  } catch { response.writeHead(404).end(); }
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const browser = await chromium.launch({
  executablePath: process.env.CHROME_PATH || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
});
try {
  const tab = await browser.newPage();
  await tab.goto(`http://127.0.0.1:${server.address().port}`);
  await tab.waitForFunction(() => typeof window.render === "function");
  const frames = await tab.evaluate((n) => window.render(n), Number(perRing));
  await mkdir(out, {recursive: true});
  await Promise.all(frames.map((data, i) => writeFile(path.join(out, `view-${String(i).padStart(3, "0")}.jpg`),
    Buffer.from(data.split(",")[1], "base64"))));
  console.log(`${frames.length} views written to ${out}`);
} finally {
  await browser.close();
  server.close();
}
