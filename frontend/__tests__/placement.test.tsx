import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { SourceFidelityPanel } from "@/components/viewer/SourceFidelityPanel";
import type { ModelAsset } from "@/lib/api";
import {
  axisAngle,
  formatLength,
  parseLength,
  sharedSizeText,
  multiply,
  photoCameraRolled,
  photoOrbit,
  servedGlbUrl,
  setFrontFromView,
} from "@/lib/placement";

const api = vi.hoisted(() => ({ savePlacement: vi.fn(), improveModel: vi.fn() }));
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
  placement: { rotation: [0, 0, 0, 1], on_floor: false, measurements: [], stretch: false, unit: "cm" },
  measured_dimensions_m: null,
};

function panel(
  overrides: Partial<ModelAsset> = {},
  readAzimuth = () => 0 as number | null,
  onImproveJob?: (jobId: string) => void,
) {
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
      showDimensions={false}
      onShowDimensionsChange={vi.fn()}
      onImproveJob={onImproveJob}
    />
  );
  return { onModelChange, onMatchPhotoChange };
}

afterEach(() => api.savePlacement.mockReset());

describe("size text", () => {
  it("formats lengths in each unit and labels shared sizes honestly", () => {
    expect(formatLength(0.85, "mm")).toBe("850 mm");
    expect(formatLength(0.85, "m")).toBe("0.85 m");
    expect(formatLength(0.0254 * 7.5, "in")).toBe("7.5 in");
    expect(parseLength("12,5", "cm")).toBeCloseTo(0.125);
    expect(parseLength("", "cm")).toBeNull();
    expect(parseLength("-3", "cm")).toBeNaN();
    expect(sharedSizeText(null, [], "cm")).toMatch(/not measured/);
    expect(sharedSizeText([0.85, 0.8, 0.83], ["width"], "cm")).toBe(
      "Size: width 85 cm · height ≈ 80 cm (estimated) · depth ≈ 83 cm (estimated)",
    );
  });
});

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
    const saved = {
      ...model,
      measured_dimensions_m: [0.1, 0.28, 0.09] as [number, number, number],
      measured_axes: ["height" as const],
    };
    api.savePlacement.mockResolvedValue(saved);
    const { onModelChange } = panel({}, () => Math.PI / 2);
    fireEvent.click(screen.getByRole("button", { name: "Set Front from view" }));
    fireEvent.click(screen.getByLabelText(/Rest on the floor/));
    fireEvent.change(screen.getByLabelText("Height (cm)"), { target: { value: "28" } });
    fireEvent.click(screen.getByRole("button", { name: "Save placement" }));
    await waitFor(() => expect(onModelChange).toHaveBeenCalledWith(saved));
    const [id, body] = api.savePlacement.mock.calls[0]!;
    expect(id).toBe("m1");
    expect(body.on_floor).toBe(true);
    expect(body.measurements).toEqual([{ axis: "height", meters: 0.28 }]);
    expect(body).toMatchObject({ stretch: false, unit: "cm" });
    expect(body.rotation[1]).toBeCloseTo(-Math.SQRT1_2);
    expect(screen.getByRole("status")).toHaveTextContent(/GLB download and AR link/);
  });

  it("offers Improve shape for quick models only, and starts the job", async () => {
    api.improveModel.mockResolvedValue({ job_id: "improve1", status: "queued" });
    const onImproveJob = vi.fn();
    panel({}, undefined, onImproveJob);
    fireEvent.click(screen.getByRole("button", { name: "Improve shape" }));
    await waitFor(() => expect(onImproveJob).toHaveBeenCalledWith("improve1"));
    expect(api.improveModel).toHaveBeenCalledWith("m1");
  });

  it("hides Improve shape when the model already has the better shape", () => {
    panel({ hybrid: { registration_error: 0.01, texture: { observed_fraction: 0.3, delta_e_before: 1, delta_e_after: 1 } } }, undefined, vi.fn());
    expect(screen.queryByRole("button", { name: "Improve shape" })).not.toBeInTheDocument();
  });

  it("says when the shape came from the hybrid step", () => {
    panel({
      hybrid: { registration_error: 0.015, texture: { observed_fraction: 0.36, delta_e_before: 8.6, delta_e_after: 8.4 } },
      texture_match: { observed_fraction: 0.36, delta_e_before: 8.6, delta_e_after: 8.4 },
    });
    expect(screen.getByText(/Shape by Hunyuan3D-2mini/)).toBeInTheDocument();
    expect(screen.getByText(/on the 36% of the surface it shows/)).toBeInTheDocument();
  });

  it("labels measured and estimated sides, and shows unmeasured models honestly", () => {
    panel({
      measured_dimensions_m: [0.85, 0.78, 0.8],
      measured_axes: ["width"],
      placement: { ...model.placement!, measurements: [{ axis: "width", meters: 0.85 }], unit: "in" },
    });
    expect(screen.getByLabelText("Width (in)")).toHaveValue("33.4646");
    expect(screen.getAllByText("measured")).toHaveLength(1);
    expect(screen.getAllByText("estimated")).toHaveLength(2);
    expect(screen.getByText("33.5 in")).toBeInTheDocument();
  });

  it("converts typed sizes between units and needs independent sides for several measurements", async () => {
    api.savePlacement.mockResolvedValue(model);
    panel();
    expect(screen.getByText(/Not measured\. The model's units are not real sizes/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Width (cm)"), { target: { value: "85" } });
    fireEvent.change(screen.getByLabelText("Units"), { target: { value: "mm" } });
    expect(screen.getByLabelText("Width (mm)")).toHaveValue("850");
    fireEvent.change(screen.getByLabelText("Depth (mm)"), { target: { value: "800" } });
    expect(screen.getByRole("button", { name: "Save placement" })).toBeDisabled();
    expect(screen.getByText(/turn on independent sides/)).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText(/Match each measured side independently/));
    fireEvent.click(screen.getByRole("button", { name: "Save placement" }));
    await waitFor(() => expect(api.savePlacement).toHaveBeenCalled());
    expect(api.savePlacement.mock.calls[0]![1]).toMatchObject({
      measurements: [
        { axis: "width", meters: 0.85 },
        { axis: "depth", meters: 0.8 },
      ],
      stretch: true,
      unit: "mm",
    });
  });

  it("rejects impossible sizes and reports save failures", async () => {
    panel();
    fireEvent.change(screen.getByLabelText("Height (cm)"), { target: { value: "0" } });
    expect(screen.getByRole("button", { name: "Save placement" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Height (cm)"), { target: { value: "12" } });
    api.savePlacement.mockRejectedValue(new Error("offline"));
    fireEvent.click(screen.getByRole("button", { name: "Save placement" }));
    expect(await screen.findByRole("status")).toBeInTheDocument();
  });
});
