import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { SourceFidelityPanel } from "@/components/viewer/SourceFidelityPanel";
import type { ModelAsset } from "@/lib/api";
import {
  axisAngle,
  multiply,
  photoCameraRolled,
  photoOrbit,
  servedGlbUrl,
  setFrontFromView,
} from "@/lib/placement";

const api = vi.hoisted(() => ({ savePlacement: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  ...api,
}));

const SF3D_CAMERA = { position: [0, 0, -1.6], target: [0, 0, 0], up: [0, 1, 0], fov_deg: 40 } as const;

const model: ModelAsset = {
  id: "m1",
  name: "Model m1",
  glb_url: "/api/v1/models/m1/glb",
  created_at: "2026-11-28T00:00:00Z",
  photo_url: "/api/v1/models/m1/photo",
  photo_camera: { ...SF3D_CAMERA, position: [0, 0, -1.6], target: [0, 0, 0], up: [0, 1, 0] },
  fidelity: {
    silhouette_iou: 0.71, width_ratio: 1.02, height_ratio: 0.8, depth_to_width: 0.08,
    flags: ["silhouette_mismatch"], advice: ["Review the background mask."],
  },
  placement: { rotation: [0, 0, 0, 1], on_floor: false, measurement: null },
  measured_dimensions_m: null,
};

function panel(overrides: Partial<ModelAsset> = {}, readAzimuth = () => 0 as number | null) {
  const onModelChange = vi.fn();
  const onMatchPhotoChange = vi.fn();
  render(
    <SourceFidelityPanel
      model={{ ...model, ...overrides }}
      matchPhoto={false}
      overlayOpacity={0.5}
      onMatchPhotoChange={onMatchPhotoChange}
      onOverlayOpacityChange={vi.fn()}
      onModelChange={onModelChange}
      readAzimuth={readAzimuth}
    />
  );
  return { onModelChange, onMatchPhotoChange };
}

afterEach(() => api.savePlacement.mockReset());

describe("placement maths", () => {
  it("composes quarter turns and sets front from the viewing angle", () => {
    const half = multiply(axisAngle([0, 1, 0], 90), axisAngle([0, 1, 0], 90));
    expect(half.map((v) => Number(v.toFixed(6)))).toEqual([0, 1, 0, 0]);
    const front = setFrontFromView([0, 0, 0, 1], Math.PI / 2);
    expect(front[1]).toBeCloseTo(-Math.SQRT1_2);
    expect(front[3]).toBeCloseTo(Math.SQRT1_2);
  });

  it("puts model-viewer where SF3D's photo camera was", () => {
    expect(photoOrbit(SF3D_CAMERA as never)).toEqual({
      orbit: `${Math.PI}rad ${Math.PI / 2}rad 1.6m`,
      target: "0m 0m 0m",
      fov: "40deg",
    });
    expect(photoCameraRolled(SF3D_CAMERA as never)).toBe(false);
    expect(photoCameraRolled({ ...SF3D_CAMERA, up: [1, 0, 0] } as never)).toBe(true);
  });

  it("refetches the GLB when the saved placement changes", () => {
    const placed = servedGlbUrl({ ...model, placement: { ...model.placement!, on_floor: true } });
    expect(placed).not.toBe(servedGlbUrl(model));
    expect(servedGlbUrl({ ...model, is_sample: true })).toBe(model.glb_url);
  });
});

describe("compare with your photo", () => {
  it("shows the comparison with advice and offers Match Photo View", () => {
    const { onMatchPhotoChange } = panel();
    expect(screen.getByText("0.71")).toBeInTheDocument();
    expect(screen.getByText("Review the background mask.")).toBeInTheDocument();
    expect(screen.getByText(/Not measured/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Match Photo View/ }));
    expect(onMatchPhotoChange).toHaveBeenCalledWith(true);
  });

  it("explains when the photo camera is unknown", () => {
    panel({ photo_camera: null, fidelity: null });
    expect(screen.queryByRole("button", { name: /Match Photo View/ })).not.toBeInTheDocument();
    expect(screen.getByText(/needs the camera the model was made from/)).toBeInTheDocument();
  });

  it("saves the front, floor and measured size, then reports real dimensions", async () => {
    const saved = { ...model, measured_dimensions_m: [0.1, 0.28, 0.09] as [number, number, number] };
    api.savePlacement.mockResolvedValue(saved);
    const { onModelChange } = panel({}, () => Math.PI / 2);
    fireEvent.click(screen.getByRole("button", { name: "Set Front from view" }));
    fireEvent.click(screen.getByLabelText(/Rest on the floor/));
    fireEvent.change(screen.getByLabelText("Real size (cm)"), { target: { value: "28" } });
    fireEvent.click(screen.getByRole("button", { name: "Save placement" }));
    await waitFor(() => expect(onModelChange).toHaveBeenCalledWith(saved));
    const [id, body] = api.savePlacement.mock.calls[0]!;
    expect(id).toBe("m1");
    expect(body.on_floor).toBe(true);
    expect(body.measurement).toEqual({ axis: "height", meters: 0.28 });
    expect(body.rotation[1]).toBeCloseTo(-Math.SQRT1_2);
    expect(screen.getByRole("status")).toHaveTextContent(/GLB download and AR link/);
  });

  it("rejects impossible sizes and reports save failures", async () => {
    panel();
    fireEvent.change(screen.getByLabelText("Real size (cm)"), { target: { value: "0" } });
    expect(screen.getByRole("button", { name: "Save placement" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Real size (cm)"), { target: { value: "12" } });
    api.savePlacement.mockRejectedValue(new Error("offline"));
    fireEvent.click(screen.getByRole("button", { name: "Save placement" }));
    expect(await screen.findByRole("status")).toBeInTheDocument();
  });
});
