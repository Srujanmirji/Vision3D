import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QrArDialog } from "@/components/ar-dialog/QrArDialog";
import type { ModelAsset } from "@/lib/api";

const api = vi.hoisted(() => ({
  createShareLink: vi.fn(),
  listShareLinks: vi.fn(),
  revokeShareLink: vi.fn(),
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  ...api,
}));

const model: ModelAsset = {
  id: "m1",
  name: "Green armchair",
  glb_url: "/api/v1/models/m1/glb",
  created_at: "2026-11-28T00:00:00Z",
  measured_dimensions_m: null,
};
const expires = new Date(Date.now() + 3_600_000).toISOString();

describe("share dialog", () => {
  beforeEach(() => {
    HTMLDialogElement.prototype.showModal = vi.fn(function (this: HTMLDialogElement) {
      this.setAttribute("open", "");
    });
    HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) {
      this.removeAttribute("open");
    });
    vi.stubEnv("NEXT_PUBLIC_PUBLIC_APP_URL", "https://vision.example.com");
    api.createShareLink.mockResolvedValue({
      token: "tok",
      share_id: "aaaaaaaaaaaaaaaa",
      mobile_url: "https://vision.example.com/ar/tok",
      expires_at: expires,
    });
    api.listShareLinks.mockResolvedValue([
      { share_id: "aaaaaaaaaaaaaaaa", expires_at: expires },
      { share_id: "bbbbbbbbbbbbbbbb", expires_at: expires },
    ]);
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    Object.values(api).forEach((fn) => fn.mockReset());
    Reflect.deleteProperty(navigator, "share");
  });

  it("offers the native share sheet, reports blocked copying and states unmeasured size", async () => {
    const share = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "share", { value: share, configurable: true });
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: vi.fn().mockRejectedValue(new Error("denied")) },
      configurable: true,
    });
    render(<QrArDialog open onClose={vi.fn()} model={model} />);
    fireEvent.click(await screen.findByRole("button", { name: /Share…/ }));
    await waitFor(() => expect(share).toHaveBeenCalledWith(expect.objectContaining({ url: "https://vision.example.com/ar/tok" })));
    fireEvent.click(screen.getByRole("button", { name: /Copy AR Link/ }));
    expect(await screen.findByText(/Copying was blocked/)).toBeInTheDocument();
    expect(screen.getByDisplayValue("https://vision.example.com/ar/tok")).toBeInTheDocument();
    expect(screen.getByText(/Size is not measured, so AR size is an estimate/)).toBeInTheDocument();
  });

  it("lists live links and revokes the current one", async () => {
    api.revokeShareLink.mockResolvedValue(undefined);
    render(<QrArDialog open onClose={vi.fn()} model={model} />);
    const revokes = await screen.findAllByRole("button", { name: /Revoke link/ });
    expect(revokes).toHaveLength(2);
    expect(screen.getByText(/This link ·/)).toBeInTheDocument();
    api.listShareLinks.mockResolvedValue([{ share_id: "bbbbbbbbbbbbbbbb", expires_at: expires }]);
    fireEvent.click(revokes[0]!);
    await waitFor(() => expect(api.revokeShareLink).toHaveBeenCalledWith("m1", "aaaaaaaaaaaaaaaa"));
    expect(await screen.findByText("This link was revoked")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Revoke link/ })).toHaveLength(1);
  });
});
