import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";

const api = vi.hoisted(() => ({
  checkHealth: vi.fn(),
  getCaptureInfo: vi.fn(),
  sendViewsCapture: vi.fn(),
}));
const extract = vi.hoisted(() => vi.fn());
vi.mock("@/lib/videoFrames", () => ({ extractWalkaroundKeyframes: extract }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  ...api,
}));

const jpeg = (name: string) => new File(["jpeg"], name, { type: "image/jpeg" });

afterEach(() => {
  Object.values(api).forEach((fn) => fn.mockReset());
  extract.mockReset();
  window.history.replaceState(null, "", "/");
});

describe("phone four-photo capture", () => {
  it("extracts a phone video, reviews and replaces frames, and sends only the selected photos", async () => {
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:view"), revokeObjectURL: vi.fn() });
    window.history.replaceState(null, "", "/capture/tok?views=1&guided=1");
    api.checkHealth.mockResolvedValue({ status: "ok", four_view_mode: true, surface_detail_views: true });
    api.getCaptureInfo.mockResolvedValue({ expires_at: new Date(Date.now() + 600_000).toISOString(), received: false });
    api.sendViewsCapture.mockResolvedValue({ received: true });
    const front = jpeg("front.jpg");
    const right = jpeg("right.jpg");
    const back = jpeg("back.jpg");
    const left = jpeg("left.jpg");
    const replacement = jpeg("new-left.jpg");
    const video = new File(["video"], "walk-around.mov", { type: "video/quicktime" });
    extract.mockResolvedValue({ files: [front, right, back, left], sharpnessScores: [100, 101, 102, 103] });
    const { default: Page } = await import("@/app/capture/[token]/page");
    await act(async () => { render(<Page params={Promise.resolve({ token: "tok" })} />); });
    fireEvent.click(await screen.findByRole("button", { name: "Use my own photos or video" }));
    expect(screen.getByRole("button", { name: "Extract 4 views from video" })).toBeVisible();
    fireEvent.change(screen.getByLabelText("Choose a walk-around video"), { target: { files: [video] } });
    expect(await screen.findByText(/Four frames added/)).toBeVisible();
    expect(extract).toHaveBeenCalledWith(video, 4, { signal: expect.any(AbortSignal) });
    expect(api.sendViewsCapture).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Left photo"), { target: { files: [replacement] } });
    fireEvent.click(screen.getByRole("button", { name: "Send 4 photos to computer" }));
    expect(await screen.findByRole("heading", { name: "Photos sent" })).toBeVisible();
    expect(api.sendViewsCapture).toHaveBeenCalledWith("tok", { front, right, back, left: replacement });
  });

  it("sends optional surface photos along with the required side views", async () => {
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:view"), revokeObjectURL: vi.fn() });
    window.history.replaceState(null, "", "/capture/tok?views=1");
    api.checkHealth.mockResolvedValue({ status: "ok", four_view_mode: true, surface_detail_views: true });
    api.getCaptureInfo.mockResolvedValue({ expires_at: new Date(Date.now() + 600_000).toISOString(), received: false });
    api.sendViewsCapture.mockResolvedValue({ expires_at: new Date().toISOString(), received: true });
    const { default: Page } = await import("@/app/capture/[token]/page");
    await act(async () => {
      render(<Page params={Promise.resolve({ token: "tok" })} />);
    });
    expect(await screen.findByRole("heading", { name: "Photograph the object from several sides" })).toBeInTheDocument();
    const front = jpeg("front.jpg");
    const back = jpeg("back.jpg");
    const bottom = jpeg("bottom.jpg");
    fireEvent.change(screen.getByLabelText("Front photo (required)"), { target: { files: [front] } });
    expect(screen.getByRole("button", { name: /Send 1 photo to computer/ })).toBeDisabled();
    fireEvent.click(screen.getByText(/Add more angles/));
    fireEvent.change(screen.getByLabelText("Bottom photo"), { target: { files: [bottom] } });
    expect(screen.getByRole("button", { name: "Send 2 photos to computer" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Back photo"), { target: { files: [back] } });
    fireEvent.click(screen.getByRole("button", { name: "Send 3 photos to computer" }));
    expect(await screen.findByRole("heading", { name: "Photos sent" })).toBeInTheDocument();
    expect(api.sendViewsCapture).toHaveBeenCalledWith("tok", { front, back, bottom });
  });

  it("keeps the front preview when adding another angle and asks for replacement when it cannot load", async () => {
    let urlNumber = 0;
    const revokeObjectURL = vi.fn();
    Object.assign(URL, { createObjectURL: vi.fn(() => `blob:view-${++urlNumber}`), revokeObjectURL });
    window.history.replaceState(null, "", "/capture/tok?views=1");
    api.checkHealth.mockResolvedValue({ status: "ok", four_view_mode: true });
    api.getCaptureInfo.mockResolvedValue({ expires_at: new Date(Date.now() + 600_000).toISOString(), received: false });
    const { default: Page } = await import("@/app/capture/[token]/page");
    await act(async () => { render(<Page params={Promise.resolve({ token: "tok" })} />); });
    await screen.findByRole("heading", { name: "Photograph the object from several sides" });
    const frontInput = screen.getByLabelText("Front photo (required)");
    fireEvent.change(frontInput, { target: { files: [jpeg("front.jpg")] } });
    const front = screen.getByRole("img", { name: "Front photo" });
    const url = front.getAttribute("src");

    fireEvent.change(screen.getByLabelText("Back photo"), { target: { files: [jpeg("back.jpg")] } });
    expect(screen.getByRole("img", { name: "Front photo" })).toHaveAttribute("src", url!);
    expect(revokeObjectURL).not.toHaveBeenCalledWith(url);
    expect(screen.getByRole("button", { name: "Send 2 photos to computer" })).toBeEnabled();

    fireEvent.error(front);
    expect(screen.getByRole("alert")).toHaveTextContent("Couldn’t open the front photo");
    expect(screen.getByRole("img", { name: "Back photo" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Send 1 photo to computer" })).toBeDisabled();
    await act(async () => {
      fireEvent.change(frontInput, { target: { files: [jpeg("new-front.jpg")] } });
    });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send 2 photos to computer" })).toBeEnabled();
  });

  it("falls back to one photo when the server has no four-photo mode", async () => {
    window.history.replaceState(null, "", "/capture/tok?views=1");
    api.checkHealth.mockResolvedValue({ status: "ok", four_view_mode: false });
    api.getCaptureInfo.mockResolvedValue({ expires_at: new Date(Date.now() + 600_000).toISOString(), received: false });
    const { default: Page } = await import("@/app/capture/[token]/page");
    await act(async () => {
      render(<Page params={Promise.resolve({ token: "tok" })} />);
    });
    await waitFor(() => expect(screen.getByRole("heading", { name: "Take a photo for your 3D model" })).toBeInTheDocument());
  });
});
