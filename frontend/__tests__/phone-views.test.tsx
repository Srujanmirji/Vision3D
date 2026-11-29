import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";

const api = vi.hoisted(() => ({
  checkHealth: vi.fn(),
  getCaptureInfo: vi.fn(),
  sendViewsCapture: vi.fn(),
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  ...api,
}));

const jpeg = (name: string) => new File(["jpeg"], name, { type: "image/jpeg" });

afterEach(() => {
  Object.values(api).forEach((fn) => fn.mockReset());
  window.history.replaceState(null, "", "/");
});

describe("phone four-photo capture", () => {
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
