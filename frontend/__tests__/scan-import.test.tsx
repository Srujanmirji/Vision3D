import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ScanImportPanel } from "@/components/upload/ScanImportPanel";
import { FourViewPanel } from "@/components/upload/FourViewPanel";
import { PhotoCountSwitch } from "@/components/upload/PhotoCountSwitch";

const api = vi.hoisted(() => ({ createScanJob: vi.fn(), importModel: vi.fn(), createViewsJob: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  ...api,
}));

const photo = (i: number) => new File(["jpeg"], `view-${i}.jpg`, { type: "image/jpeg" });

afterEach(() => Object.values(api).forEach((fn) => fn.mockReset()));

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

  it("switches between one and four photos", () => {
    const onChange = vi.fn();
    render(<PhotoCountSwitch value="one" onChange={onChange} />);
    expect(screen.getByRole("button", { name: "One photo" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "Four photos" }));
    expect(onChange).toHaveBeenCalledWith("four");
  });
});
