/** Typical duration for a job, from its provider and stage, for the progress view. */
export function expectedDuration(provider?: string | null, stage?: string | null): string {
  if (provider === "views-local") return "Usually 5–10 minutes";
  if (provider === "improve-local" || stage === "refining_shape") return "Usually 2–3 minutes";
  if (provider === "scan-local") return "Usually a few minutes";
  return "Usually under a minute";
}

/** Ask once, from a click, whether to notify when a long job finishes. */
export function askToNotify(): void {
  if (typeof Notification === "undefined" || Notification.permission !== "default") return;
  void Notification.requestPermission().catch(() => undefined);
}

/** Tell someone on another tab that their model finished: a notification if allowed, and the tab title. */
export function notifyDone(ok: boolean): void {
  if (typeof document === "undefined" || !document.hidden) return;
  const message = ok ? "Your 3D model is ready" : "3D generation failed";
  if (typeof Notification !== "undefined" && Notification.permission === "granted") {
    try {
      new Notification(`Vision3D: ${message}`);
    } catch {
      // Some browsers only allow notifications from a service worker; the title still changes.
    }
  }
  const original = document.title;
  document.title = `${ok ? "✓" : "✕"} ${message} · Vision3D`;
  const restore = () => {
    if (document.hidden) return;
    document.title = original;
    document.removeEventListener("visibilitychange", restore);
  };
  document.addEventListener("visibilitychange", restore);
}
