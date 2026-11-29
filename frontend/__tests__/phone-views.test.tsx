import { afterEach, describe, expect, it, vi } from "vitest";
import { Vision3DApiError } from "@/lib/api";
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
  it("takes front, left, back and right photos and sends them to the computer", async () => {
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:view"), revokeObjectURL: vi.fn() });
    window.history.replaceState(null, "", "/capture/tok?views=1");
    api.checkHealth.mockResolvedValue({ status: "ok", four_view_mode: true });
    api.getCaptureInfo.mockResolvedValue({ expires_at: new Date(Date.now() + 600_000).toISOString(), received: false });
    api.sendViewsCapture.mockResolvedValue({ expires_at: new Date().toISOString(), received: true });
    const { default: Page } = await import("@/app/capture/[token]/page");
    await act(async () => {
      render(<Page params={Promise.resolve({ token: "tok" })} />);
    });
    expect(await screen.findByRole("heading", { name: "Take four photos of the object" })).toBeInTheDocument();
    const front = jpeg("front.jpg");
    const back = jpeg("back.jpg");
    fireEvent.change(screen.getByLabelText("Front photo (required)"), { target: { files: [front] } });
    expect(screen.getByRole("button", { name: /Send 1 photo to computer/ })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Back photo"), { target: { files: [back] } });
    fireEvent.click(screen.getByRole("button", { name: "Send 2 photos to computer" }));
    expect(await screen.findByRole("heading", { name: "Photos sent" })).toBeInTheDocument();
    expect(api.sendViewsCapture).toHaveBeenCalledWith("tok", { front, back });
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

  it("shows what the browser reported when sending fails", async () => {
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:view"), revokeObjectURL: vi.fn() });
    window.history.replaceState(null, "", "/capture/tok?views=1");
    api.checkHealth.mockResolvedValue({ status: "ok", four_view_mode: true });
    api.getCaptureInfo.mockResolvedValue({ expires_at: new Date(Date.now() + 600_000).toISOString(), received: false });
    api.sendViewsCapture.mockRejectedValue(
      new Vision3DApiError("NETWORK_ERROR", "Cannot reach", 0, "TypeError: Load failed"),
    );
    const { default: Page } = await import("@/app/capture/[token]/page");
    await act(async () => {
      render(<Page params={Promise.resolve({ token: "tok" })} />);
    });
    await screen.findByRole("heading", { name: "Take four photos of the object" });
    fireEvent.change(screen.getByLabelText("Front photo (required)"), { target: { files: [jpeg("f.jpg")] } });
    fireEvent.change(screen.getByLabelText("Back photo"), { target: { files: [jpeg("b.jpg")] } });
    fireEvent.click(screen.getByRole("button", { name: "Send 2 photos to computer" }));
    expect(await screen.findByText(/NETWORK_ERROR.*TypeError: Load failed.*2 photo\(s\)/)).toBeInTheDocument();
  });
});
