import assert from "node:assert/strict";
import { createServer } from "node:http";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { chromium } from "../../frontend/node_modules/playwright-core/index.mjs";

const [glb, output, ...candidates] = process.argv.slice(2);
assert.ok(glb && output && candidates.length, "Usage: node viewer-lighting.mjs <model.glb> <output directory> <exposure> ...");
const exposures = candidates.map(Number);
assert.ok(exposures.every((exposure) => Number.isFinite(exposure) && exposure > 0));
const dependencies = new URL("../../frontend/node_modules/", import.meta.url);
const three = new URL("three/", dependencies);
const page = `<!doctype html>
<style>body{margin:0} model-viewer{width:600px;height:600px}</style>
<script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script>
<script type="module" src="/model-viewer.js"></script>
<model-viewer src="/model.glb" alt="Lighting calibration model"
  environment-image="neutral" tone-mapping="commerce" shadow-intensity="0"
  camera-orbit="35deg 72deg 94%" field-of-view="34deg" max-field-of-view="60deg"
  interpolation-decay="0" interaction-prompt="none"></model-viewer>
<script type="module">
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
const viewer = document.querySelector("model-viewer");
const settle = async () => {
  await viewer.updateComplete;
  viewer.jumpCameraToGoal();
  for (let i=0; i<8; i++) await new Promise(requestAnimationFrame);
};
window.measureLighting = async (exposures) => {
  await customElements.whenDefined("model-viewer");
  if (!viewer.loaded) await new Promise((resolve) => viewer.addEventListener("load", resolve, {once:true}));
  await settle();
  const textured = [];
  for (const exposure of exposures) {
    viewer.exposure = exposure;
    await settle();
    textured.push(viewer.toDataURL("image/png"));
  }
  const {scene} = await new GLTFLoader().loadAsync("/model.glb");
  scene.traverse((mesh) => {
    if (!mesh.isMesh) return;
    const material = Array.isArray(mesh.material) ? mesh.material[0] : mesh.material;
    mesh.material = new THREE.MeshBasicMaterial({
      map: material.map,
      color: material.color,
      side: material.side,
      vertexColors: Boolean(mesh.geometry.getAttribute("color")),
    });
  });
  const {theta, phi, radius} = viewer.getCameraOrbit();
  const {x,y,z} = viewer.getCameraTarget();
  const center = new THREE.Vector3(x,y,z);
  const camera = new THREE.PerspectiveCamera(viewer.getFieldOfView(), 1, radius / 100, radius * 100);
  camera.position.setFromSphericalCoords(radius, phi, theta).add(center);
  camera.lookAt(center);
  const renderer = new THREE.WebGLRenderer({alpha:true, antialias:true, preserveDrawingBuffer:true});
  renderer.setSize(viewer.clientWidth, viewer.clientHeight);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NoToneMapping;
  renderer.render(scene, camera);
  const frames = [renderer.domElement.toDataURL("image/png"), ...textured];
  const images = await Promise.all(frames.map(async (src) => {
    const image = new Image();
    image.src = src;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = viewer.clientWidth;
    canvas.height = viewer.clientHeight;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    return ctx.getImageData(0, 0, canvas.width, canvas.height).data;
  }));
  const scores = images.map(() => ({brightness:0,saturation:0}));
  let common=0, union=0;
  for (let i=0; i<images[0].length; i+=4) {
    if (images.some((rgba) => rgba[i+3]>=250)) union++;
    if (images.some((rgba) => rgba[i+3]<250)) continue;
    common++;
    images.forEach((rgba,j) => {
      const [r,g,b]=rgba.subarray(i,i+3);
      const max=Math.max(r,g,b);
      scores[j].brightness+=(0.2126*r+0.7152*g+0.0722*b)/255;
      scores[j].saturation+=max ? (max-Math.min(r,g,b))/max : 0;
    });
  }
  return {common, union, scores: scores.map(({brightness,saturation}) =>
    ({brightness:brightness/common,saturation:saturation/common})), frames};
};
</script>`;
const routes = {
  "/": ["text/html", page],
  "/model.glb": ["model/gltf-binary", await readFile(glb)],
  "/model-viewer.js": ["text/javascript", await readFile(new URL("@google/model-viewer/dist/model-viewer.min.js", dependencies))],
};
const server = createServer(async (request, response) => {
  try {
    const url = request.url;
    const module = url?.startsWith("/three/") ? new URL(url.slice(7), three) : null;
    const [type, contents] = routes[url] ?? (module?.href.startsWith(three.href)
      ? ["text/javascript", await readFile(module)] : []);
    if (!contents) return response.writeHead(404).end();
    response.writeHead(200, {"content-type":type}).end(contents);
  } catch { response.writeHead(404).end(); }
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
let browser;
try {
  browser = await chromium.launch({
    executablePath: process.env.CHROME_PATH || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  });
  const tab = await browser.newPage({viewport:{width:620,height:620},deviceScaleFactor:1});
  tab.on("pageerror", (failure) => console.error(failure.message));
  await tab.goto(`http://127.0.0.1:${server.address().port}`);
  await tab.waitForFunction(() => typeof window.measureLighting === "function");
  const { common, union, scores, frames } = await tab.evaluate((values) => window.measureLighting(values), exposures);
  assert.ok(common > 1000 && common / union > 0.95, "Camera framing must match");
  const labels = ["unlit", ...candidates.map((exposure) => `textured-${exposure}`)];
  await mkdir(output, {recursive:true});
  await Promise.all(frames.map((frame,i) => writeFile(join(output, labels[i]+".png"), Buffer.from(frame.split(",")[1],"base64"))));
  const data = {
    chrome: browser.version(), glb, common, union,
    modes: Object.fromEntries(labels.map((label,i) => [label, {
      ...scores[i],
      relativeBrightness: scores[i].brightness / scores[0].brightness - 1,
      relativeSaturation: scores[i].saturation / scores[0].saturation - 1,
    }])),
  };
  await writeFile(join(output, "lighting.json"), JSON.stringify(data,null,2)+"\n");
  console.log(JSON.stringify(data,null,2));
} finally { await browser?.close(); server.close(); }
