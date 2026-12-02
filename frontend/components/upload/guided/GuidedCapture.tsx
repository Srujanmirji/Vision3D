"use client";

import { useEffect, useRef, useState } from "react";
import { AlertBanner, Button, Select } from "@/components/ui";
import { formatUserError, type ForegroundPreview, type FourViews, type ViewName } from "@/lib/api";
import { GUIDED_SIDES, shotInstruction, VIEW_LABELS, type GuidedObject } from "@/lib/guidedCapture";
import { GuidedCamera, type Framing } from "./GuidedCamera";
import { ShotReview } from "./ShotReview";

interface Props {
  views: FourViews;
  onChange: (views: FourViews) => void;
  onUseOwn: () => void;
  onSubmit: (views: FourViews) => Promise<void>;
  foregroundPreview?: boolean;
  detailViews?: boolean;
  submitLabel?: string;
  submitDisabled?: boolean;
}

const OBJECTS = [
  { value: "", label: "Choose an object type", disabled: true },
  { value: "round", label: "Bottle or can" },
  { value: "box", label: "Box or package" },
];

export function GuidedCapture({
  views, onChange, onUseOwn, onSubmit, foregroundPreview = false, detailViews = false,
  submitLabel = "Build from photos", submitDisabled = false,
}: Props) {
  const [guide, setGuide] = useState<GuidedObject | "">("");
  const [view, setView] = useState<ViewName | null>(null);
  const [finished, setFinished] = useState(false);
  const [pending, setPending] = useState<File | null>(null);
  const [frame, setFrame] = useState<Framing>();
  const [previous, setPrevious] = useState<string>();
  const previousUrl = useRef<string | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => () => {
    if (previousUrl.current) URL.revokeObjectURL(previousUrl.current);
  }, []);

  function accept(preview: ForegroundPreview | null) {
    if (!view || !pending) return;
    onChange({ ...views, [view]: pending });
    if (previousUrl.current) URL.revokeObjectURL(previousUrl.current);
    previousUrl.current = preview ? null : URL.createObjectURL(pending);
    setPrevious(preview ? `data:image/png;base64,${preview.cutout_png}` : previousUrl.current ?? undefined);
    if (view === "front" && preview) {
      const [left, top, right, bottom] = preview.crop;
      setFrame({ left: left / preview.width * 100, top: top / preview.height * 100,
        width: (right - left) / preview.width * 100, height: (bottom - top) / preview.height * 100 });
    }
    setPending(null);
    const index = GUIDED_SIDES.findIndex((side) => side === view);
    const next = index >= 0 ? GUIDED_SIDES[index + 1] : undefined;
    setView(next ?? null);
    if (!next) setFinished(true);
  }

  async function submit() {
    setError(null);
    setSending(true);
    try {
      await onSubmit(views);
    } catch (failure) {
      setError(formatUserError(failure).message);
    } finally {
      setSending(false);
    }
  }

  const count = Object.keys(views).length;
  const side = view && view !== "top" && view !== "bottom";

  return (
    <div className="space-y-4">
      {!view && !finished ? (
        <>
          <Select label="What are you capturing?" options={OBJECTS} value={guide}
            onChange={(event) => setGuide(event.target.value === "round" ? "round" : "box")} />
          {guide === "round" && (
            <AlertBanner tone="info">Glass and shiny surfaces can capture reflections or the background. Use soft, even light.</AlertBanner>
          )}
          {guide === "box" && (
            <p className="text-sm text-ink-secondary">Use soft light and face each panel squarely. Leave room for the corners and edges.</p>
          )}
          <p className="text-sm text-ink-secondary">
            Centre the object on the sheet and secure it lightly with removable putty. Keep the phone on a stand
            and place a fixed tape pointer on the table next to Front.
          </p>
          <div className="flex flex-wrap items-center gap-3">
            <a href="/guided-capture-turntable.html" target="_blank" rel="noreferrer"
              className="inline-flex min-h-11 items-center text-sm font-medium text-copper underline underline-offset-4">
              Printable turntable sheet
            </a>
          </div>
          <p className="text-xs text-ink-secondary">
            No printer? Put four tape marks on cardboard, a quarter turn apart. Label them Front, Right, Back, Left
            clockwise as you look down, starting at the fixed pointer.
          </p>
          <Button size="lg" variant="primary" disabled={!guide} onClick={() => setView("front")}>Start guided capture</Button>
        </>
      ) : null}

      {view && guide ? (
        <>
          <div>
            <h2 className="text-lg font-semibold text-ink-primary">
              {VIEW_LABELS[view]} photo {side ? <span className="text-sm font-normal text-ink-secondary">
                ({GUIDED_SIDES.findIndex((name) => name === view) + 1} of 4)
              </span> : null}
            </h2>
            <p className="mt-1 text-sm text-ink-secondary">{shotInstruction(view, guide)}</p>
          </div>
          <GuidedCamera view={view} reviewing={!!pending}
            previousPhoto={side && view !== "front" ? previous : undefined}
            framing={side && view !== "front" ? frame : undefined} onPhoto={setPending} />
          {pending && <ShotReview file={pending} label={VIEW_LABELS[view]} canPreview={foregroundPreview}
            onRetake={() => setPending(null)} onAccept={accept} />}
          {!side && !pending && <Button size="lg" variant="ghost" onClick={() => setView(null)}>Skip this angle</Button>}
        </>
      ) : null}

      {finished && !view ? (
        <>
          <div>
            <h2 className="text-lg font-semibold text-ink-primary">{count} photos ready</h2>
            <p className="mt-1 text-sm text-ink-secondary">
              {detailViews ? "Add top or bottom for details such as a bottle cap or underside markings." : "Send these photos to build your model."}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button size="lg" variant="primary" disabled={submitDisabled} loading={sending} onClick={() => void submit()}>{submitLabel}</Button>
            {detailViews && !views.top && <Button size="lg" disabled={sending} onClick={() => setView("top")}>Add Top</Button>}
            {detailViews && !views.bottom && <Button size="lg" disabled={sending} onClick={() => setView("bottom")}>Add Bottom</Button>}
          </div>
          {error && <AlertBanner tone="error">{error}</AlertBanner>}
        </>
      ) : null}
      <Button size="lg" variant="ghost" disabled={sending} onClick={onUseOwn}>
        {count ? "Review or replace photos manually" : "Use my own photos or video"}
      </Button>
    </div>
  );
}
