// Four level views (front, left, back, right) of a GLB as separate RGBA PNGs, lit like a product photo: a SYNTHETIC
// multi-view input set with exact ground truth. "left" is a quarter turn to the viewer's left (Hunyuan3D-2mv).
// Usage: node fourviews.mjs <model.glb> <out dir>
import { createServer } from "node:http";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { chromium } from "../../frontend/node_modules/playwright-core/index.mjs";

const [glb, out] = process.argv.slice(2);
const three = new URL("../../frontend/node_modules/three/", import.meta.url);
const page = `<!doctype html><script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script>
<script type="module">
import * as T from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
const cell = 768;
const renderer = new T.WebGLRenderer({antialias:true, preserveDrawingBuffer:true});
renderer.setSize(cell, cell); renderer.setPixelRatio(1); renderer.setClearColor(0x000000, 0);
renderer.outputColorSpace = T.SRGBColorSpace; renderer.toneMapping = T.NoToneMapping;
window.render = async () => {
  const {scene} = await new GLTFLoader().loadAsync("/model.glb");
  scene.environment = new T.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
  scene.add(new T.HemisphereLight(0xffffff, 0x777777, 1.6));
  const key = new T.DirectionalLight(0xffffff, 1.6); key.position.set(1, 2, 1.5); scene.add(key);
  renderer.toneMapping = T.NeutralToneMapping;
  const box = new T.Box3().setFromObject(scene);
  const c = box.getCenter(new T.Vector3()), r = box.getSize(new T.Vector3()).length() / 2;
  const cam = new T.OrthographicCamera(-r, r, r, -r, r / 100, r * 10);
  const views = [["front",[0,0,1]],["left",[1,0,0]],["back",[0,0,-1]],["right",[-1,0,0]]];
  return views.map(([name, d]) => {
    cam.position.set(c.x + d[0] * r * 3, c.y, c.z + d[2] * r * 3); cam.lookAt(c);
    renderer.render(scene, cam);
    return [name, renderer.domElement.toDataURL("image/png")];
  });
};
</script>`;
const server = createServer(async (req, res) => {
  try {
    if (req.url === "/") return res.writeHead(200, {"content-type": "text/html"}).end(page);
    if (req.url === "/model.glb") { const body = await readFile(glb); return res.writeHead(200).end(body); }
    const body = await readFile(new URL(req.url.slice(7), three));
    res.writeHead(200, {"content-type": "text/javascript"}).end(body);
  } catch { res.writeHead(404).end(); }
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
  const shots = await tab.evaluate(() => window.render());
  await mkdir(out, {recursive: true});
  for (const [name, data] of shots) await writeFile(`${out}/${name}.png`, Buffer.from(data.split(",")[1], "base64"));
} finally { await browser.close(); server.close(); }
