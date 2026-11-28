import { afterEach, describe, expect, it, vi } from "vitest";
import { expectedDuration, notifyDone } from "@/lib/notify";

afterEach(() => vi.restoreAllMocks());

describe("long job feedback", () => {
  it("states the usual duration for each kind of job", () => {
    expect(expectedDuration("views-local")).toBe("Usually 5–10 minutes");
    expect(expectedDuration("improve-local")).toBe("Usually 2–3 minutes");
    expect(expectedDuration("sf3d-local", "refining_shape")).toBe("Usually 2–3 minutes");
    expect(expectedDuration("sf3d-local", "provider_running")).toBe("Usually under a minute");
  });

  it("marks the tab title when the model finishes in a background tab, and restores it on return", () => {
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    document.title = "Vision3D";
    notifyDone(true);
    expect(document.title).toBe("✓ Your 3D model is ready · Vision3D");
    hidden.mockReturnValue(false);
    document.dispatchEvent(new Event("visibilitychange"));
    expect(document.title).toBe("Vision3D");
  });

  it("does nothing while the tab is visible", () => {
    vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    document.title = "Vision3D";
    notifyDone(false);
    expect(document.title).toBe("Vision3D");
  });
});
