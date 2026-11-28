// Six-view contact sheet (front, back, left, right, top, bottom) of a GLB, rendered UNLIT so texture colour is
// shown exactly as stored, with no lighting or tone mapping. Usage: node views.mjs <model.glb> <out.jpg> [lit]
import { createServer } from "node:http";
import { readFile, writeFile } from "node:fs/promises";
import { chromium } from "../../frontend/node_modules/playwright-core/index.mjs";

const [glb, out, mode = "unlit"] = process.argv.slice(2);
const three = new URL("../../frontend/node_modules/three/", import.meta.url);
const page = `<!doctype html><script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script>
<script type="module">
import * as T from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
const cell = 400;
const renderer = new T.WebGLRenderer({antialias:true, preserveDrawingBuffer:true});
renderer.setSize(cell, cell); renderer.setPixelRatio(1); renderer.setClearColor(0xd9d9d9, 1);
renderer.outputColorSpace = T.SRGBColorSpace; renderer.toneMapping = T.NoToneMapping;
window.render = async (lit) => {
  const {scene} = await new GLTFLoader().loadAsync("/model.glb");
  if (lit) {
    scene.environment = new T.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
    scene.add(new T.HemisphereLight(0xffffff, 0x777777, 1.6));
    const key = new T.DirectionalLight(0xffffff, 1.4); key.position.set(1, 2, 1.5); scene.add(key);
    // Shape-only meshes (no texture or vertex colour): plain grey clay so the form is readable.
    scene.traverse((o) => {
      if (!o.isMesh || o.material.map || o.geometry.attributes.color) return;
      if (!o.geometry.attributes.normal) o.geometry.computeVertexNormals();
      o.material = new T.MeshStandardMaterial({color: 0xb8b4ae, roughness: 0.8, side: T.DoubleSide});
    });
  }
  else scene.traverse((o) => { if (o.isMesh) o.material = new T.MeshBasicMaterial({map: o.material.map, color: o.material.color, vertexColors: Boolean(o.geometry.attributes.color)}); });
  const box = new T.Box3().setFromObject(scene);
  const c = box.getCenter(new T.Vector3()), r = box.getSize(new T.Vector3()).length() / 2;
  const cam = new T.OrthographicCamera(-r, r, r, -r, r / 100, r * 10);
  const views = [["front",[0,0,1]],["back",[0,0,-1]],["left",[-1,0,0]],["right",[1,0,0]],["top",[0,1,0.0001]],["bottom",[0,-1,0.0001]]];
  const sheet = document.createElement("canvas"); sheet.width = cell * 3; sheet.height = cell * 2 + 0;
  const g = sheet.getContext("2d"); g.font = "16px sans-serif";
  views.forEach(([name, d], i) => {
    cam.position.set(c.x + d[0] * r * 3, c.y + d[1] * r * 3, c.z + d[2] * r * 3); cam.lookAt(c);
    renderer.render(scene, cam);
    g.drawImage(renderer.domElement, (i % 3) * cell, Math.floor(i / 3) * cell);
    g.fillStyle = "#000"; g.fillText(name, (i % 3) * cell + 8, Math.floor(i / 3) * cell + 20);
  });
  return sheet.toDataURL("image/jpeg", 0.9);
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
  const data = await tab.evaluate((lit) => window.render(lit), mode === "lit");
  await writeFile(out, Buffer.from(data.split(",")[1], "base64"));
} finally { await browser.close(); server.close(); }
