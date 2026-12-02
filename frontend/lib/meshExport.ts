import type { Material, Object3D, Texture } from "three";

function disposeObject(root: Object3D): void {
  root.traverse((node) => {
    const mesh = node as Object3D & { geometry?: { dispose(): void }; material?: Material | Material[] };
    mesh.geometry?.dispose();
    const materials = Array.isArray(mesh.material) ? mesh.material : mesh.material ? [mesh.material] : [];
    for (const mat of materials) {
      for (const value of Object.values(mat)) {
        if ((value as Texture | null)?.isTexture) (value as Texture).dispose();
      }
      mat.dispose();
    }
  });
}

/** Browser-side STL conversion for bundled sample assets that have no owned backend record. */
export async function glbToStl(glb: Blob): Promise<Blob> {
  const [{ GLTFLoader }, { STLExporter }] = await Promise.all([
    import("three/examples/jsm/loaders/GLTFLoader.js"),
    import("three/examples/jsm/exporters/STLExporter.js"),
  ]);
  const gltf = await new GLTFLoader().parseAsync(await glb.arrayBuffer(), "");
  try {
    gltf.scene.updateWorldMatrix(false, true);
    const result = new STLExporter().parse(gltf.scene, { binary: true });
    const bytes =
      result instanceof DataView
        ? new Uint8Array(result.buffer, result.byteOffset, result.byteLength)
        : new TextEncoder().encode(String(result));
    return new Blob([bytes], { type: "model/stl" });
  } finally {
    disposeObject(gltf.scene);
  }
}

/** Browser-side Wavefront OBJ conversion for bundled sample assets. */
export async function glbToObj(glb: Blob): Promise<Blob> {
  const [{ GLTFLoader }, { OBJExporter }] = await Promise.all([
    import("three/examples/jsm/loaders/GLTFLoader.js"),
    import("three/examples/jsm/exporters/OBJExporter.js"),
  ]);
  const gltf = await new GLTFLoader().parseAsync(await glb.arrayBuffer(), "");
  try {
    gltf.scene.updateWorldMatrix(false, true);
    const objText = new OBJExporter().parse(gltf.scene);
    return new Blob([objText], { type: "text/plain;charset=utf-8" });
  } finally {
    disposeObject(gltf.scene);
  }
}
