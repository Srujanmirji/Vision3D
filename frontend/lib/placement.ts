import type { ModelAsset, PhotoCamera, Placement } from "@/lib/api";

export type Quaternion = [number, number, number, number];

export const IDENTITY_PLACEMENT: Placement = {
  rotation: [0, 0, 0, 1],
  on_floor: false,
  measurement: null,
};

/** Rotation of `degrees` about a unit axis, as x, y, z, w. */
export function axisAngle(axis: [number, number, number], degrees: number): Quaternion {
  const half = (degrees * Math.PI) / 360;
  const s = Math.sin(half);
  return [axis[0] * s, axis[1] * s, axis[2] * s, Math.cos(half)];
}

/** `a` applied after `b`. */
export function multiply(a: Quaternion, b: Quaternion): Quaternion {
  const [ax, ay, az, aw] = a;
  const [bx, by, bz, bw] = b;
  const result: Quaternion = [
    aw * bx + ax * bw + ay * bz - az * by,
    aw * by - ax * bz + ay * bw + az * bx,
    aw * bz + ax * by - ay * bx + az * bw,
    aw * bw - ax * bx - ay * by - az * bz,
  ];
  const norm = Math.hypot(...result);
  return result.map((part) => part / norm) as Quaternion;
}

/** Turn the model so the side currently facing the camera (at `azimuthRad`) becomes its front (+Z). */
export function setFrontFromView(rotation: Quaternion, azimuthRad: number): Quaternion {
  return multiply(axisAngle([0, 1, 0], (-azimuthRad * 180) / Math.PI), rotation);
}

export interface PhotoOrbit {
  orbit: string;
  target: string;
  fov: string;
}

/** model-viewer camera settings that reproduce the photo camera (model-viewer cannot roll the camera). */
export function photoOrbit(camera: PhotoCamera): PhotoOrbit {
  const [px, py, pz] = camera.position;
  const [tx, ty, tz] = camera.target;
  const dx = px - tx;
  const dy = py - ty;
  const dz = pz - tz;
  const radius = Math.hypot(dx, dy, dz);
  const theta = Math.atan2(dx, dz);
  const phi = Math.acos(Math.min(1, Math.max(-1, dy / radius)));
  return {
    orbit: `${theta}rad ${phi}rad ${radius}m`,
    target: `${tx}m ${ty}m ${tz}m`,
    fov: `${camera.fov_deg}deg`,
  };
}

/** True when the saved upright turn rolls the photo camera, which model-viewer cannot reproduce exactly. */
export function photoCameraRolled(camera: PhotoCamera): boolean {
  const [px, py, pz] = camera.position;
  const [tx, ty, tz] = camera.target;
  const forward = [tx - px, ty - py, tz - pz];
  const length = Math.hypot(forward[0]!, forward[1]!, forward[2]!);
  // Up projected off the line of sight should stay vertical (no X/Z lean).
  const along = (camera.up[0] * forward[0]! + camera.up[1] * forward[1]! + camera.up[2] * forward[2]!) / length;
  const upY = camera.up[1] - (along * forward[1]!) / length;
  const upNorm = Math.hypot(
    camera.up[0] - (along * forward[0]!) / length,
    upY,
    camera.up[2] - (along * forward[2]!) / length,
  );
  return upNorm > 0 && upY / upNorm < 0.999;
}

/** The GLB URL with the placement in the query, so a saved change refetches the placed file. */
export function servedGlbUrl(model: ModelAsset): string {
  if (model.is_sample || !model.placement) return model.glb_url;
  const separator = model.glb_url.includes("?") ? "&" : "?";
  return `${model.glb_url}${separator}placement=${encodeURIComponent(JSON.stringify(model.placement))}`;
}

export function formatCentimetres(metres: number): string {
  return `${(metres * 100).toFixed(metres < 0.1 ? 1 : 0)} cm`;
}
