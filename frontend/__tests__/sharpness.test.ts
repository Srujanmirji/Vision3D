import { describe, expect, it } from "vitest";
import { BLUR_THRESHOLD, laplacianVariance } from "@/lib/sharpness";

describe("photo sharpness", () => {
  it("measures variance over the interior four-neighbour Laplacian", () => {
    const gray = new Float32Array([0, 0, 0, 0, 0, 0, 10, 0, 0, 0, 0, 0]);
    expect(laplacianVariance(gray, 4, 3)).toBe(625);
    expect(laplacianVariance(new Float32Array(16).fill(100), 4, 4)).toBe(0);
    expect(laplacianVariance(new Float32Array(4), 2, 2)).toBeNull();
  });

  it("places the warning threshold between calibrated sharp and blurred photos", () => {
    // verification/reconstruction/inputs/shoes.jpg, bilinear resize to 512 × 341.
    // Its blurred copy uses Chrome Canvas blur(2.6px) at the same resolution.
    expect(3.09).toBeLessThan(BLUR_THRESHOLD);
    expect(277.97).toBeGreaterThan(BLUR_THRESHOLD);
  });
});
