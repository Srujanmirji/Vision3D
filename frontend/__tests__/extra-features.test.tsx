import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ExportDialog } from "@/components/export-dialog/ExportDialog";
import { QrArDialog } from "@/components/ar-dialog/QrArDialog";
import { ModelMetaDialog } from "@/components/viewer/ModelMetaDialog";
import { ModelCompareDialog } from "@/components/viewer/ModelCompareDialog";
import { SourceFidelityPanel } from "@/components/viewer/SourceFidelityPanel";
import type { ModelAsset } from "@/lib/api";
import { findEnclosedBackgroundHolePixels } from "@/lib/holeCleanup";
import { selectSharpSectorFrames } from "@/lib/videoFrames";

const apiMocks = vi.hoisted(() => ({
  createShareLink: vi.fn(),
  listShareLinks: vi.fn(),
  revokeShareLink: vi.fn(),
  exportModelFormat: vi.fn(),
  updateModelMeta: vi.fn(),
  savePlacement: vi.fn(),
  downloadModel: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  ...apiMocks,
}));

const sampleModelA: ModelAsset = {
  id: "model-a",
  name: "Copper Bottle",
  glb_url: "/api/v1/models/model-a/glb",
  created_at: "2026-12-02T10:00:00Z",
  provider: "sf3d-local",
  triangles: 42000,
  byte_size: 1_500_000,
  appearance: "native_texture",
  tags: ["bottle", "studio"],
  measured_dimensions_m: [0.08, 0.24, 0.08],
  measured_axes: ["height"],
  placement: {
    rotation: [0, 0, 0, 1],
    on_floor: true,
    measurements: [{ axis: "height", meters: 0.24 }],
    stretch: false,
    unit: "cm",
    material: "metal",
  },
};

const sampleModelB: ModelAsset = {
  id: "model-b",
  name: "Copper Bottle (4-view)",
  glb_url: "/api/v1/models/model-b/glb",
  created_at: "2026-12-02T11:00:00Z",
  provider: "views-local",
  triangles: 40000,
  byte_size: 2_100_000,
  appearance: "native_texture",
};

describe("Groups 1, 2 & 3 extra features", () => {
  beforeEach(() => {
    HTMLDialogElement.prototype.showModal = vi.fn(function (this: HTMLDialogElement) {
      this.setAttribute("open", "");
    });
    HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) {
      this.removeAttribute("open");
    });
    vi.stubEnv("NEXT_PUBLIC_PUBLIC_APP_URL", "https://vision.example.com");
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
    Object.values(apiMocks).forEach((fn) => fn.mockReset());
  });

  it("selects the sharpest frame in each angular sector for video-to-3D", () => {
    const picked = selectSharpSectorFrames(
      [
        { sector: 0, sharpness: 14, item: "f0-blur" },
        { sector: 0, sharpness: 82, item: "f0-sharp" },
        { sector: 1, sharpness: 45, item: "f1-sharp" },
        { sector: 1, sharpness: 19, item: "f1-blur" },
        { sector: 2, sharpness: 64, item: "f2-sharp" },
        { sector: 3, sharpness: 51, item: "f3-sharp" },
      ],
      4,
    );
    expect(picked.map((p) => p.item)).toEqual(["f0-sharp", "f1-sharp", "f2-sharp", "f3-sharp"]);
  });

  it("detects enclosed interior background holes without touching outer silhouette edges", () => {
    const w = 60;
    const h = 60;
    const photoData = new Uint8ClampedArray(w * h * 4);
    const maskData = new Uint8ClampedArray(w * h * 4);

    // Cream studio background (240, 240, 240) everywhere initially
    for (let i = 0; i < w * h; i++) {
      photoData[4 * i] = 240;
      photoData[4 * i + 1] = 240;
      photoData[4 * i + 2] = 240;
      photoData[4 * i + 3] = 255;
    }

    // Foreground mug + handle covering [10..50, 10..50] in dark blue
    for (let y = 10; y < 50; y++) {
      for (let x = 10; x < 50; x++) {
        const i = y * w + x;
        photoData[4 * i] = 30;
        photoData[4 * i + 1] = 80;
        photoData[4 * i + 2] = 170;
        maskData[4 * i] = maskData[4 * i + 1] = maskData[4 * i + 2] = 255;
        maskData[4 * i + 3] = 255;
      }
    }

    // Enclosed hole inside [22..38, 22..38] matching background colour
    for (let y = 22; y < 38; y++) {
      for (let x = 22; x < 38; x++) {
        const i = y * w + x;
        photoData[4 * i] = 240;
        photoData[4 * i + 1] = 240;
        photoData[4 * i + 2] = 240;
      }
    }

    const photo = { width: w, height: h, data: photoData } as ImageData;
    const mask = { width: w, height: h, data: maskData } as ImageData;
    const holes = findEnclosedBackgroundHolePixels(photo, mask);

    // Center of enclosed hole is marked for clearing
    expect(holes[30 * w + 30]).toBe(1);
    // Solid mug rim outside the hole stays untouched
    expect(holes[14 * w + 14]).toBe(0);
  });

  it("exports OBJ, watertight STL with LOD selection, and renders media capture buttons", async () => {
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:dl"), revokeObjectURL: vi.fn() });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    apiMocks.exportModelFormat
      .mockResolvedValueOnce({ blob: new Blob(["zip"]), triangles: 15000 })
      .mockResolvedValueOnce({ blob: new Blob(["stl"]), watertight: true, triangles: 15000 });

    const stageEl = document.createElement("div");
    render(<ExportDialog open onClose={() => {}} model={sampleModelA} stageElement={stageEl} />);

    // Select 15k Mobile AR LOD preset
    fireEvent.click(screen.getByRole("button", { name: "Mobile AR (15k)" }));

    // Export OBJ
    fireEvent.click(screen.getByRole("button", { name: /Download OBJ/ }));
    await waitFor(() => expect(screen.getByText("OBJ Saved")).toBeInTheDocument());
    expect(apiMocks.exportModelFormat).toHaveBeenCalledWith(sampleModelA, "obj", 15000, expect.any(AbortSignal));

    // Export STL
    fireEvent.click(screen.getByRole("button", { name: /Download STL/ }));
    await waitFor(() => expect(screen.getByText("STL Saved")).toBeInTheDocument());
    expect(screen.getByText("Watertight")).toBeInTheDocument();
    expect(apiMocks.exportModelFormat).toHaveBeenCalledWith(sampleModelA, "stl", 15000, expect.any(AbortSignal));
    expect(clickSpy).toHaveBeenCalledTimes(2);

    // Studio media buttons present when stageElement is supplied
    expect(screen.getByRole("button", { name: /Poster Snapshot/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /360° Turntable/ })).toBeInTheDocument();
  });

  it("provides embed iframe code alongside QR AR link in QrArDialog", async () => {
    const expires = new Date(Date.now() + 3_600_000).toISOString();
    apiMocks.createShareLink.mockResolvedValue({
      token: "tok123",
      share_id: "aaaaaaaaaaaaaaaa",
      mobile_url: "https://vision.example.com/ar/tok123",
      expires_at: expires,
    });
    apiMocks.listShareLinks.mockResolvedValue([]);
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });

    render(<QrArDialog open onClose={() => {}} model={sampleModelA} />);
    const embedInput = await screen.findByLabelText("HTML iframe embed code");
    expect(embedInput).toHaveValue(
      '<iframe src="https://vision.example.com/embed/tok123" title="Copper Bottle" width="640" height="420" style="border:0;border-radius:12px;" loading="lazy" allow="xr-spatial-tracking; fullscreen"></iframe>',
    );
    fireEvent.click(screen.getByRole("button", { name: /Copy Embed Code/ }));
    await waitFor(() => expect(screen.getByText("Copied Embed")).toBeInTheDocument());
    expect(writeText).toHaveBeenCalled();
  });

  it("renames and tags a model via ModelMetaDialog and renders side-by-side comparison", async () => {
    const updated = { ...sampleModelA, name: "Thermos Flask", tags: ["bottle", "studio", "steel"] };
    apiMocks.updateModelMeta.mockResolvedValue(updated);
    const onSaved = vi.fn();

    render(<ModelMetaDialog open model={sampleModelA} onClose={() => {}} onSaved={onSaved} />);
    fireEvent.change(screen.getByLabelText("Model Name"), { target: { value: "Thermos Flask" } });
    fireEvent.change(screen.getByLabelText(/Tags/), { target: { value: "steel" } });
    fireEvent.click(screen.getByRole("button", { name: /^Add$/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));

    await waitFor(() =>
      expect(apiMocks.updateModelMeta).toHaveBeenCalledWith("model-a", {
        name: "Thermos Flask",
        tags: ["bottle", "studio", "steel"],
      }),
    );
    expect(onSaved).toHaveBeenCalledWith(updated);

    render(<ModelCompareDialog open pair={[sampleModelA, sampleModelB]} onClose={() => {}} />);
    expect(screen.getByText("Side-by-Side 3D Comparison")).toBeInTheDocument();
    expect(screen.getByText("42,000")).toBeInTheDocument();
    expect(screen.getByText("40,000")).toBeInTheDocument();
  });

  it("saves a PBR surface finish preset through SourceFidelityPanel", async () => {
    apiMocks.savePlacement.mockResolvedValue(sampleModelA);
    const onModelChange = vi.fn();
    render(
      <SourceFidelityPanel
        model={sampleModelA}
        matchPhoto={false}
        overlayOpacity={0.5}
        onMatchPhotoChange={vi.fn()}
        onOverlayOpacityChange={vi.fn()}
        onModelChange={onModelChange}
        readAzimuth={() => 0}
        showDimensions={false}
        onShowDimensionsChange={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Frosted Glass" }));
    fireEvent.click(screen.getByRole("button", { name: "Save placement" }));
    await waitFor(() => expect(apiMocks.savePlacement).toHaveBeenCalled());
    expect(apiMocks.savePlacement.mock.calls[0]?.[1]).toMatchObject({
      material: "frosted_glass",
      on_floor: true,
    });
  });
});
