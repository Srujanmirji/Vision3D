import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ViewName } from "@/lib/api";

const api = vi.hoisted(() => ({
  checkHealth: vi.fn(), getCaptureInfo: vi.fn(), sendViewsCapture: vi.fn(), previewForeground: vi.fn(),
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  ...api,
}));
vi.mock("@/components/upload/guided/GuidedCamera", () => ({
  GuidedCamera: ({ view, onPhoto, reviewing, framing, previousPhoto }: {
    view: ViewName; onPhoto: (file: File) => void; reviewing: boolean;
    framing?: { width: number }; previousPhoto?: string;
  }) => reviewing ? null : (
    <button type="button" data-framing-width={framing?.width} data-previous={previousPhoto}
      onClick={() => onPhoto(new File([view], `${view}.jpg`, { type: "image/jpeg" }))}>
      Take photo
    </button>
  ),
}));

afterEach(() => {
  Object.values(api).forEach((fn) => fn.mockReset());
  window.history.replaceState(null, "", "/");
});

async function openGuide() {
  Object.assign(URL, { createObjectURL: vi.fn(() => "blob:raw"), revokeObjectURL: vi.fn() });
  window.history.replaceState(null, "", "/capture/test-token?views=1&guided=1");
  api.checkHealth.mockResolvedValue({ status: "ok", four_view_mode: true, surface_detail_views: true, foreground_preview: true });
  api.getCaptureInfo.mockResolvedValue({ expires_at: new Date(Date.now() + 600_000).toISOString(), received: false });
  const { default: Page } = await import("@/app/capture/[token]/page");
  await act(async () => { render(<Page params={Promise.resolve({ token: "test-token" })} />); });
}

describe("Guided Capture phone flow", () => {
  it("reviews the photos, carries the first frame and previous shot, and sends all four as the correct slots", async () => {
    await openGuide();
    api.previewForeground.mockResolvedValue({
      width: 100, height: 100, crop: [20, 10, 80, 90], cutout_png: "cG5n", mask_png: "cG5n",
    });
    api.sendViewsCapture.mockResolvedValue({ received: true });
    const start = screen.getByRole("button", { name: "Start guided capture" });
    expect(start).toBeDisabled();
    fireEvent.change(screen.getByLabelText("What are you capturing?"), { target: { value: "round" } });
    expect(screen.getByText(/Glass and shiny surfaces/)).toBeInTheDocument();
    fireEvent.click(start);
    for (const view of ["Front", "Right", "Back", "Left"]) {
      const shutter = screen.getByRole("button", { name: "Take photo" });
      if (view !== "Front") {
        expect(shutter).toHaveAttribute("data-framing-width", "60");
        expect(shutter).toHaveAttribute("data-previous", "data:image/png;base64,cG5n");
      }
      expect(screen.getByRole("heading", { name: new RegExp(`${view} photo`) })).toBeInTheDocument();
      fireEvent.click(shutter);
      expect(await screen.findByRole("img", { name: `${view} cut-out` })).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Use photo" }));
    }
    expect(screen.getByRole("button", { name: "Add Top" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add Bottom" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Send photos to computer" }));
    expect(await screen.findByRole("heading", { name: "Photos sent" })).toBeInTheDocument();
    expect(api.sendViewsCapture).toHaveBeenCalledOnce();
    const [token, views] = api.sendViewsCapture.mock.calls[0]!;
    expect(token).toBe("test-token");
    expect(Object.keys(views)).toEqual(["front", "right", "back", "left"]);
    expect(views.right.name).toBe("right.jpg");
  });

  it("offers the manual upload flow when requested and preserves accepted shots", async () => {
    await openGuide();
    api.previewForeground.mockRejectedValue(new Error("preview busy"));
    fireEvent.change(screen.getByLabelText("What are you capturing?"), { target: { value: "box" } });
    fireEvent.click(screen.getByRole("button", { name: "Start guided capture" }));
    fireEvent.click(screen.getByRole("button", { name: "Take photo" }));
    expect(await screen.findByText(/preview busy/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Use photo" }));
    fireEvent.click(screen.getByRole("button", { name: "Review or replace photos manually" }));
    expect(screen.getByRole("img", { name: "Front photo" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "Send 1 photo to computer" })).toBeDisabled());
  });
});
