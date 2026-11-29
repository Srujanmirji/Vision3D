import { describe, expect, it } from "vitest";
import { advanceCapture, cameraRoll, GUIDED_SIDES, sceneChanged, shotInstruction } from "@/lib/guidedCapture";

function frame(fingerprint: Float32Array, sharpness = 50) {
  return { fingerprint, sharpness };
}

const pattern = Float32Array.from({ length: 100 }, (_, index) => index * 2);
const brighter = pattern.map((value) => value + 25);
const moved = pattern.map((value, index) => index < 12 ? value + 80 : value);

describe("guided capture", () => {
  it("treats uniform exposure changes as stable and local movement as a scene change", () => {
    expect(sceneChanged(pattern, brighter)).toBe(false);
    expect(sceneChanged(pattern, moved)).toBe(true);
  });

  it("requires one second of stability, counts down three seconds, and resets on movement or blur", () => {
    let memory: Parameters<typeof advanceCapture>[0] = null;
    function update(ms: number, pixels = pattern, sharpness = 50) {
      const result = advanceCapture(memory, frame(pixels, sharpness), ms);
      memory = result.memory;
      return result.cue;
    }
    expect(update(0)).toBe("steady");
    update(400);
    expect(update(800)).toBe("steady");
    expect(update(1000, brighter)).toBe(3);
    expect(update(1200, moved)).toBe("steady");
    expect(update(1500, moved, 2)).toBe("sharp");
    expect(update(1600, moved)).toBe("steady");
    for (let t = 1800; t <= 2400; t += 200) update(t, moved);
    expect(update(2600, moved)).toBe(3);
    for (let t = 2800; t <= 3400; t += 200) update(t, moved);
    expect(update(3600, moved)).toBe(2);
    for (let t = 3800; t <= 4400; t += 200) update(t, moved);
    expect(update(4600, moved)).toBe(1);
    for (let t = 4800; t <= 5400; t += 200) update(t, moved);
    expect(update(5600, moved)).toBe("capture");
  });

  it("drops a countdown interrupted by a sampling gap", () => {
    const first = advanceCapture(null, frame(pattern), 0);
    expect(advanceCapture(first.memory, frame(pattern), 4200).cue).toBe("steady");
  });

  it("follows the fixed-camera counter-clockwise order and handles a phone held flat", () => {
    expect(GUIDED_SIDES).toEqual(["front", "right", "back", "left"]);
    expect(shotInstruction("right", "box")).toMatch(/counter-clockwise.*Right.*square/);
    expect(cameraRoll(90, 0, 0)).toBe(0);
    expect(cameraRoll(0, 45, 90)).toBe(0);
    expect(cameraRoll(0, 0, 0)).toBeNull();
  });
});
