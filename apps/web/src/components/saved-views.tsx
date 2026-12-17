"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ResultNote } from "@/components/result-note";
import { deleteView, getViews, renameView, saveView, type SavedView } from "@/lib/api";
import { fromQuery, isShowing, toQuery, type ExploreFilters } from "@/lib/explore-filters";
import { clock, plural, type NoteContent } from "@/lib/notes";

const KEY = ["saved-views"];

function NameForm({
  label,
  initial,
  submit,
  busy,
  onCancel,
  extra,
}: {
  label: string;
  initial: string;
  submit: (name: string) => void;
  busy: boolean;
  onCancel: () => void;
  extra?: React.ReactNode;
}) {
  const [name, setName] = useState(initial);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (name.trim()) submit(name.trim());
      }}
      className="flex flex-wrap items-end gap-2"
    >
      <label className="flex flex-col gap-1 text-sm">
        <span className="text-ink-2">{label}</span>
        <input
          autoFocus
          value={name}
          maxLength={60}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") onCancel();
          }}
          className="min-h-9 w-56 rounded-md border border-line bg-bg px-2"
        />
      </label>
      <button
        type="submit"
        disabled={busy || !name.trim()}
        className="min-h-9 rounded-md bg-accent px-3 text-sm font-semibold text-accent-ink disabled:opacity-50"
      >
        Save
      </button>
      {extra}
      <button type="button" onClick={onCancel} className="min-h-9 px-2 text-sm text-ink-2 underline">
        Cancel
      </button>
    </form>
  );
}

/** Saved views under the filters: open one, save the current filters, rename or delete. */
export function SavedViews({
  filters,
  onOpen,
  total,
}: {
  filters: ExploreFilters;
  onOpen: (filters: ExploreFilters) => void;
  total: number | undefined;
}) {
  const queryClient = useQueryClient();
  const views = useQuery({ queryKey: KEY, queryFn: getViews });
  const list = views.data ?? [];
  // "new" while naming a new view, a view's id while editing it.
  const [editing, setEditing] = useState<"new" | number | null>(null);
  const [note, setNote] = useState<NoteContent | null>(null);
  const [deleted, setDeleted] = useState<SavedView | null>(null);

  const done = (next: NoteContent) => {
    setNote(next);
    setEditing(null);
    queryClient.invalidateQueries({ queryKey: KEY });
  };
  const counts = (before: number, after: number) =>
    `Before: ${plural(before, "view", "views")} → After: ${after}`;

  const save = useMutation({
    mutationFn: (name: string) => saveView(name, toQuery(filters)),
    onSuccess: (view) => {
      setDeleted(null);
      done({
        title: `Saved "${view.name}" at ${clock(new Date())}`,
        counts: counts(list.length, list.length + 1),
        details: total === undefined ? [] : [`${plural(total, "issue matches", "issues match")} it now`],
      });
    },
  });
  const rename = useMutation({
    mutationFn: ({ id, name }: { id: number; name: string }) => renameView(id, name),
    onSuccess: (view, { id }) => {
      const before = list.find((v) => v.id === id)?.name ?? "";
      setDeleted(null);
      done({
        title: `Renamed at ${clock(new Date())}`,
        details: before === view.name ? ["The name did not change."] : [`"${before}" is now "${view.name}"`],
      });
    },
  });
  const remove = useMutation({
    mutationFn: (view: SavedView) => deleteView(view.id),
    onSuccess: (_, view) => {
      setDeleted(view);
      done({ title: `Deleted "${view.name}" at ${clock(new Date())}`, counts: counts(list.length, list.length - 1) });
    },
  });
  const restore = useMutation({
    mutationFn: (view: SavedView) => saveView(view.name, view.query),
    onSuccess: (view) => {
      setDeleted(null);
      done({ title: `Brought back "${view.name}"`, counts: counts(list.length, list.length + 1) });
    },
  });
  const error = [save, rename, remove, restore].find((m) => m.error)?.error;
  const showing = list.find((v) => isShowing(filters, v.query));

  return (
    <section aria-label="Saved views" className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm text-ink-2">Saved views:</span>
        {list.length === 0 && !views.isPending ? (
          <span className="text-sm text-ink-2">none yet</span>
        ) : null}
        {list.map((view) => (
          <span key={view.id} className="inline-flex items-center">
            <button
              type="button"
              aria-pressed={showing?.id === view.id}
              onClick={() => onOpen(fromQuery(view.query))}
              className={`min-h-9 rounded-l-full border px-3 text-sm font-semibold ${
                showing?.id === view.id ? "border-accent bg-accent text-accent-ink" : "border-line bg-surface"
              }`}
            >
              {view.name}
            </button>
            <button
              type="button"
              aria-label={`Rename or delete ${view.name}`}
              aria-expanded={editing === view.id}
              onClick={() => setEditing(editing === view.id ? null : view.id)}
              className="min-h-9 rounded-r-full border border-l-0 border-line bg-surface px-2 text-sm text-ink-2 hover:text-ink"
            >
              Edit
            </button>
          </span>
        ))}
        {editing !== "new" && !showing ? (
          <button
            type="button"
            onClick={() => setEditing("new")}
            className="min-h-9 rounded-full border border-dashed border-line px-3 text-sm font-semibold text-accent"
          >
            Save this view
          </button>
        ) : null}
      </div>

      {editing === "new" ? (
        <NameForm
          label="Name this view"
          initial=""
          busy={save.isPending}
          submit={(name) => save.mutate(name)}
          onCancel={() => setEditing(null)}
        />
      ) : null}
      {typeof editing === "number"
        ? list
            .filter((view) => view.id === editing)
            .map((view) => (
              <NameForm
                key={view.id}
                label={`Rename "${view.name}"`}
                initial={view.name}
                busy={rename.isPending}
                submit={(name) => rename.mutate({ id: view.id, name })}
                onCancel={() => setEditing(null)}
                extra={
                  <button
                    type="button"
                    onClick={() => remove.mutate(view)}
                    disabled={remove.isPending}
                    className="min-h-9 rounded-md border border-warn/60 px-3 text-sm font-semibold text-warn disabled:opacity-50"
                  >
                    Delete
                  </button>
                }
              />
            ))
        : null}

      {error ? <p className="text-sm text-warn">{error.message}</p> : null}
      <ResultNote note={note}>
        {deleted ? (
          <button
            type="button"
            onClick={() => restore.mutate(deleted)}
            disabled={restore.isPending}
            className="font-semibold text-accent underline"
          >
            Undo
          </button>
        ) : null}
      </ResultNote>
    </section>
  );
}
