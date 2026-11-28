// Render every <name>.glb in a run folder unlit, from SF3D's photo camera (-Z, 1.6 units, 40°), at 512 px.
// Unlit shows the texture itself, so it can be compared with the photo's colours without studio lighting.
import { createServer } from "node:http";
import { readFile, readdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { chromium } from "../../frontend/node_modules/playwright-core/index.mjs";

const folder = path.resolve(process.argv[2]);
const three = new URL("../../frontend/node_modules/three/", import.meta.url);
const page = `<!doctype html><script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script>
<script type="module">
import * as T from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
const renderer = new T.WebGLRenderer({alpha:true, antialias:true, preserveDrawingBuffer:true});
renderer.setSize(512, 512); renderer.setPixelRatio(1); renderer.setClearColor(0, 0);
renderer.outputColorSpace = T.SRGBColorSpace;
window.render = async (name) => {
  const {scene} = await new GLTFLoader().loadAsync("/" + name);
  scene.traverse((node) => {
    if (node.isMesh) node.material = new T.MeshBasicMaterial({map: node.material.map, color: node.material.color});
  });
  const camera = new T.PerspectiveCamera(40, 1, 0.01, 10);
  camera.position.set(0, 0, -1.6); camera.up.set(0, 1, 0); camera.lookAt(0, 0, 0);
  renderer.render(scene, camera);
  return renderer.domElement.toDataURL();
};
</script>`;
const server = createServer(async (request, response) => {
  const url = new URL(request.url, "http://localhost");
  try {
    if (url.pathname === "/") response.writeHead(200, {"Content-Type": "text/html"}).end(page);
    else if (/^\/[\w-]+\.glb$/.test(url.pathname)) response.writeHead(200).end(await readFile(path.join(folder, url.pathname.slice(1))));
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
  for (const name of (await readdir(folder)).filter((file) => /^[\w-]+\.glb$/.test(file) && !file.includes("-raw"))) {
    const data = await tab.evaluate((file) => window.render(file), name);
    await writeFile(path.join(folder, name.replace(".glb", "-photoview.png")), Buffer.from(data.split(",")[1], "base64"));
  }
} finally {
  await browser.close();
  server.close();
}
