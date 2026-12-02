"use client";

import { useEffect, useState } from "react";
import { Pencil, Plus, Tag, X } from "lucide-react";
import {
  formatUserError,
  updateModelMeta,
  type ModelAsset,
} from "@/lib/api";
import { AlertBanner, Button, Dialog, TextInput } from "@/components/ui";

export interface ModelMetaDialogProps {
  open: boolean;
  model: ModelAsset | null;
  onClose: () => void;
  onSaved: (updated: ModelAsset) => void;
}

export function ModelMetaDialog({ open, model, onClose, onSaved }: ModelMetaDialogProps) {
  const [name, setName] = useState("");
  const [tags, setTags] = useState<string[]>([]);
  const [draftTag, setDraftTag] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!model) return;
    setName(model.name);
    setTags(model.tags ?? []);
    setDraftTag("");
    setError(null);
  }, [open, model]);

  if (!model) return null;

  const addTag = () => {
    const cleaned = draftTag.trim().toLowerCase().replace(/\s+/g, " ");
    if (!cleaned) return;
    if (cleaned.length > 24) {
      setError("Each tag must be 24 characters or fewer.");
      return;
    }
    if (tags.length >= 8 && !tags.includes(cleaned)) {
      setError("At most 8 tags can be added to a model.");
      return;
    }
    setError(null);
    if (!tags.includes(cleaned)) setTags((prev) => [...prev, cleaned]);
    setDraftTag("");
  };

  const removeTag = (target: string) => {
    setTags((prev) => prev.filter((item) => item !== target));
  };

  const handleSave = async () => {
    const trimmedName = name.trim();
    if (!trimmedName || trimmedName.length > 80) {
      setError("Enter a model name between 1 and 80 characters.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const pendingTag = draftTag.trim().toLowerCase().replace(/\s+/g, " ");
      const finalTags =
        pendingTag && !tags.includes(pendingTag) && tags.length < 8
          ? [...tags, pendingTag]
          : tags;
      const updated = await updateModelMeta(model.id, { name: trimmedName, tags: finalTags });
      onSaved(updated);
      onClose();
    } catch (err) {
      setError(formatUserError(err).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Rename & Tag Model"
      eyebrow={
        <>
          <Pencil className="h-3.5 w-3.5" />
          <span>Library Organization</span>
        </>
      }
      description="Update this model's display name and tags for quick filtering in My Models."
      footer={
        <>
          <Button variant="secondary" size="md" disabled={saving} onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="md" loading={saving} onClick={() => void handleSave()}>
            Save Changes
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {error ? <AlertBanner tone="error">{error}</AlertBanner> : null}

        <TextInput
          label="Model Name"
          value={name}
          maxLength={80}
          disabled={saving}
          onChange={(e) => setName(e.target.value)}
        />

        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor="model-tag-input" className="text-xs font-medium text-ink-primary">
              Tags ({tags.length} / 8)
            </label>
            <span className="text-[11px] text-ink-muted">Press Enter or Add</span>
          </div>

          <div className="flex items-center gap-2">
            <input
              id="model-tag-input"
              type="text"
              maxLength={24}
              value={draftTag}
              disabled={saving || tags.length >= 8}
              placeholder="e.g. packaging, footwear, prototype"
              onChange={(e) => setDraftTag(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  addTag();
                }
              }}
              className="min-h-[40px] flex-1 rounded-[10px] border border-border-subtle bg-obsidian px-3 text-xs text-ink-primary placeholder:text-ink-muted focus:border-copper focus:outline-none"
            />
            <Button
              variant="secondary"
              size="md"
              disabled={saving || !draftTag.trim() || tags.length >= 8}
              onClick={addTag}
            >
              <Plus className="h-3.5 w-3.5 text-copper" />
              Add
            </Button>
          </div>

          {tags.length > 0 ? (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {tags.map((tag) => (
                <span
                  key={tag}
                  className="inline-flex items-center gap-1 rounded-full border border-copper/45 bg-copper/12 px-2.5 py-1 text-xs font-medium text-copper"
                >
                  <Tag className="h-3 w-3" />
                  <span>{tag}</span>
                  <button
                    type="button"
                    aria-label={`Remove tag ${tag}`}
                    disabled={saving}
                    onClick={() => removeTag(tag)}
                    className="ml-0.5 rounded-full p-0.5 text-ink-secondary hover:text-ink-primary"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </span>
              ))}
            </div>
          ) : (
            <p className="text-[11px] text-ink-muted">No tags assigned yet.</p>
          )}
        </div>
      </div>
    </Dialog>
  );
}
