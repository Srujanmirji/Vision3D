import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ScanImportPanel } from "@/components/upload/ScanImportPanel";
import { FourViewPanel } from "@/components/upload/FourViewPanel";
import { PhotoCountSwitch } from "@/components/upload/PhotoCountSwitch";

const api = vi.hoisted(() => ({
  createScanJob: vi.fn(), importModel: vi.fn(), createViewsJob: vi.fn(), previewForeground: vi.fn(),
}));
const sharpness = vi.hoisted(() => vi.fn<(file: File) => Promise<number | null>>(async () => null));
vi.mock("@/lib/sharpness", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/sharpness")>()),
  photoSharpness: sharpness,
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  ...api,
}));

const photo = (i: number) => new File(["jpeg"], `view-${i}.jpg`, { type: "image/jpeg" });

afterEach(() => {
  Object.values(api).forEach((fn) => fn.mockReset());
  sharpness.mockReset();
});

describe("scan and import", () => {
  it("requires enough overlapping photos, then starts a scan job", async () => {
    api.createScanJob.mockResolvedValue({ job_id: "scan1", status: "queued" });
    const onJob = vi.fn();
    render(<ScanImportPanel scanAvailable photoRange={[20, 120]} onJob={onJob} />);
    const input = screen.getByLabelText("Scan from 20–120 photos");
    fireEvent.change(input, { target: { files: Array.from({ length: 5 }, (_, i) => photo(i)) } });
    expect(screen.getByText(/Choose between 20 and 120 photos; 5 selected/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Scan 5 photos/ })).toBeDisabled();

    const set = Array.from({ length: 24 }, (_, i) => photo(i));
    fireEvent.change(input, { target: { files: set } });
    fireEvent.click(screen.getByRole("button", { name: "Scan 24 photos" }));
    await waitFor(() => expect(onJob).toHaveBeenCalledWith("scan1"));
    expect(api.createScanJob).toHaveBeenCalledWith(set);
  });

  it("explains how to install scan mode when the server lacks it", () => {
    render(<ScanImportPanel scanAvailable={false} photoRange={[20, 120]} onJob={vi.fn()} />);
    expect(screen.getByText(/Scan mode is not installed/)).toBeInTheDocument();
    expect(screen.queryByLabelText(/Scan from/)).not.toBeInTheDocument();
  });

  it("imports only .glb files and reports server errors", async () => {
    api.importModel.mockRejectedValue(new Error("boom"));
    render(<ScanImportPanel scanAvailable={false} photoRange={[20, 120]} onJob={vi.fn()} />);
    const input = screen.getByLabelText("Import an exact model (.glb)");
    fireEvent.change(input, { target: { files: [new File(["x"], "chair.step")] } });
    expect(screen.getByText(/ending in .glb/)).toBeInTheDocument();
    expect(api.importModel).not.toHaveBeenCalled();
    fireEvent.change(input, { target: { files: [new File(["glTF"], "chair.glb")] } });
    await waitFor(() => expect(api.importModel).toHaveBeenCalled());
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});

describe("four-photo input", () => {
  it("builds from four photos once the front and one more side are chosen, and removes a photo", async () => {
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:view"), revokeObjectURL: vi.fn() });
    api.createViewsJob.mockResolvedValue({ job_id: "views1", status: "queued" });
    const onJob = vi.fn();
    render(<FourViewPanel onJob={onJob} />);
    expect(screen.queryByText(/Add more angles/)).not.toBeInTheDocument();
    const back = new File(["jpeg"], "back.jpg", { type: "image/jpeg" });
    const front = new File(["jpeg"], "front.jpg", { type: "image/jpeg" });
    fireEvent.change(screen.getByLabelText("Back photo"), { target: { files: [back] } });
    expect(screen.getByText(/Add the front photo and at least one more side/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Build from 1 photo" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Front photo (required)"), { target: { files: [front] } });
    expect(screen.getByRole("img", { name: "Front photo" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Build from 2 photos" }));
    await waitFor(() => expect(onJob).toHaveBeenCalledWith("views1"));
    expect(api.createViewsJob).toHaveBeenCalledWith({ back, front });
  });

  it("removes a chosen photo", () => {
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:view"), revokeObjectURL: vi.fn() });
    render(<FourViewPanel onJob={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Left photo"), { target: { files: [new File(["j"], "l.jpg", { type: "image/jpeg" })] } });
    fireEvent.click(screen.getByRole("button", { name: "Remove left photo" }));
    expect(screen.queryByRole("img", { name: "Left photo" })).not.toBeInTheDocument();
  });

  it("warns about blur on the affected tile without blocking generation", async () => {
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:view"), revokeObjectURL: vi.fn() });
    sharpness.mockImplementation(async (file) => file.name === "view-1.jpg" ? 3.09 : 277.97);
    render(<FourViewPanel onJob={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Preview cut-outs" })).not.toBeInTheDocument();
    const front = screen.getByLabelText("Front photo (required)");
    fireEvent.change(front, { target: { files: [photo(1)] } });
    fireEvent.change(screen.getByLabelText("Left photo"), { target: { files: [photo(2)] } });
    expect(await screen.findByText("Looks blurry - retake?")).toBeInTheDocument();
    expect(front).toHaveAccessibleDescription(/Looks blurry/);
    expect(screen.getByRole("button", { name: "Build from 2 photos" })).toBeEnabled();
    await act(async () => fireEvent.change(front, { target: { files: [photo(3)] } }));
    expect(screen.queryByText("Looks blurry - retake?")).not.toBeInTheDocument();
  });

  it("requests cut-outs in view order and displays each outcome", async () => {
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:view"), revokeObjectURL: vi.fn() });
    HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
      this.setAttribute("open", "");
    };
    let completeFront: (result: { cutout_png: string }) => void = () => {};
    api.previewForeground
      .mockImplementationOnce(() => new Promise((resolve) => { completeFront = resolve; }))
      .mockRejectedValueOnce(new Error("preview failed"));
    render(<FourViewPanel foregroundPreview detailViews onJob={vi.fn()} />);
    const button = screen.getByRole("button", { name: "Preview cut-outs" });
    expect(button).toBeDisabled();
    const [front, back, top] = [photo(1), photo(2), photo(3)];
    fireEvent.change(screen.getByLabelText("Back photo"), { target: { files: [back] } });
    fireEvent.change(screen.getByLabelText("Front photo (required)"), { target: { files: [front] } });
    fireEvent.click(screen.getByText(/Add more angles/));
    fireEvent.change(screen.getByLabelText("Top photo"), { target: { files: [top] } });
    api.previewForeground.mockResolvedValueOnce({ cutout_png: "cG5n" });
    fireEvent.click(button);
    expect(screen.getByText(/final cut-out may differ slightly/)).toBeInTheDocument();
    await waitFor(() => expect(api.previewForeground).toHaveBeenCalledTimes(1));
    expect(api.previewForeground).toHaveBeenNthCalledWith(1, front, expect.any(AbortSignal));
    completeFront({ cutout_png: "cG5n" });
    expect(await screen.findByRole("img", { name: "Front cut-out" })).toHaveAttribute("src", "data:image/png;base64,cG5n");
    expect(api.previewForeground).toHaveBeenNthCalledWith(2, back, expect.any(AbortSignal));
    expect(await screen.findByRole("img", { name: "Top cut-out" })).toBeInTheDocument();
    expect(api.previewForeground).toHaveBeenNthCalledWith(3, top, expect.any(AbortSignal));
    await waitFor(() => expect(screen.queryByText(/Preparing back cut-out/)).not.toBeInTheDocument());
    expect(screen.getByRole("status")).toHaveTextContent(/preview failed/i);
    expect(api.createViewsJob).not.toHaveBeenCalled();
  });

  it("switches between one and four photos", () => {
    const onChange = vi.fn();
    render(<PhotoCountSwitch value="one" onChange={onChange} />);
    expect(screen.getByRole("button", { name: "One photo" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "Four photos" }));
    expect(onChange).toHaveBeenCalledWith("four");
  });
});
