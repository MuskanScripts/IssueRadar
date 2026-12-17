"use client";

import { useEffect, useRef, useState } from "react";
import {
  FRESH,
  KINDS,
  LEVELS,
  NO_FILTERS,
  TIMES,
  activeCount,
  toggle,
  type ExploreFilters,
  type Sort,
} from "@/lib/explore-filters";

// Typing and dragging wait this long before the list asks the server again.
const SETTLE_MS = 250;

function Chip({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onClick}
      className={`min-h-9 rounded-full border px-3 text-sm font-semibold ${
        on ? "border-accent bg-accent text-accent-ink" : "border-line bg-bg text-ink hover:border-accent"
      }`}
    >
      {children}
    </button>
  );
}

function ChipGroup({
  label,
  choices,
  value,
  onChange,
}: {
  label: string;
  choices: [string, string][];
  value: string[];
  onChange: (value: string[]) => void;
}) {
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1.5 text-sm text-ink-2">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {choices.map(([key, text]) => (
          <Chip key={key} on={value.includes(key)} onClick={() => onChange(toggle(value, key))}>
            {text}
          </Chip>
        ))}
      </div>
    </fieldset>
  );
}

function Select({
  label,
  value,
  onChange,
  choices,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  choices: [string, string][];
}) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      <span className="text-ink-2">{label}</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="min-h-9 rounded-md border border-line bg-bg px-2 py-1.5"
      >
        {choices.map(([key, text]) => (
          <option key={key} value={key}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}

function Check({ checked, onChange, children }: { checked: boolean; onChange: (on: boolean) => void; children: React.ReactNode }) {
  return (
    <label className="flex min-h-9 items-center gap-2 text-sm">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="h-4 w-4 accent-accent" />
      {children}
    </label>
  );
}

/** A text or slider value that is shown at once but sent on only when it settles. */
function useSettled<T>(value: T, send: (value: T) => void): [T, (value: T) => void] {
  const [draft, setDraft] = useState(value);
  const [seen, setSeen] = useState(value);
  // The URL changed from outside (Clear filters, the back button): show that.
  if (value !== seen) {
    setSeen(value);
    setDraft(value);
  }
  const sendRef = useRef(send);
  useEffect(() => {
    sendRef.current = send;
  });
  useEffect(() => {
    if (draft === value) return;
    const timer = window.setTimeout(() => sendRef.current(draft), SETTLE_MS);
    return () => window.clearTimeout(timer);
  }, [draft, value]);
  return [draft, setDraft];
}

export function ExploreFilterBar({
  filters,
  onChange,
  languages,
  skills,
  total,
  loading,
  onShuffle,
}: {
  filters: ExploreFilters;
  onChange: (next: ExploreFilters) => void;
  languages: string[];
  skills: string[];
  total: number | undefined;
  loading: boolean;
  onShuffle: () => void;
}) {
  const set = (patch: Partial<ExploreFilters>) => onChange({ ...filters, ...patch });
  const [q, setQ] = useSettled(filters.q, (value) => set({ q: value }));
  const [health, setHealth] = useSettled(filters.minHealth, (value) => set({ minHealth: value }));
  const search = useRef<HTMLInputElement>(null);
  const more = useRef<HTMLDetailsElement>(null);
  const narrowing = activeCount(filters) + (filters.q ? 1 : 0);

  // "/" jumps to the search box, unless the reader is typing somewhere already.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable='true']")) return;
      event.preventDefault();
      search.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // More filters starts open on wide screens and closed on phones.
  useEffect(() => {
    if (more.current) more.current.open = window.matchMedia("(min-width: 768px)").matches;
  }, []);

  return (
    <section aria-label="Filters" className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-4">
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex min-w-60 flex-1 flex-col gap-1 text-sm">
          <span className="sr-only">Search issues</span>
          <input
            ref={search}
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape" && q) {
                e.preventDefault();
                setQ("");
              }
            }}
            maxLength={200}
            placeholder="Search titles, repos and labels (press /)"
            className="min-h-10 w-full rounded-md border border-line bg-bg px-3 text-ink placeholder:text-ink-2"
          />
        </label>
        <p role="status" aria-live="polite" className="text-sm font-semibold">
          {total === undefined ? "Counting" : `${total} issue${total === 1 ? "" : "s"} match`}
          {loading && total !== undefined ? <span className="font-normal text-ink-2"> (updating)</span> : null}
        </p>
      </div>

      <div className="flex flex-wrap items-end justify-between gap-3">
        <ChipGroup label="Level" choices={LEVELS} value={filters.level} onChange={(level) => set({ level })} />
        <div className="flex flex-wrap items-end gap-2">
          <Select
            label="Order"
            value={filters.sort}
            onChange={(value) => set({ sort: value as Sort, order: "" })}
            choices={[
              ["fit", "Best fit"],
              ["newest", "Recently active"],
              ["shuffle", "Shuffled"],
              ["title", "Title"],
              ["repo", "Repository"],
              ["level", "Level"],
              ["time", "Time"],
              ["health", "Repo health"],
            ]}
          />
          <button
            type="button"
            onClick={onShuffle}
            className="min-h-9 rounded-md border border-line px-3 text-sm font-semibold"
          >
            Shuffle
          </button>
          <div role="group" aria-label="Show as" className="flex">
            {(["list", "table"] as const).map((view) => (
              <button
                key={view}
                type="button"
                aria-pressed={filters.view === view}
                onClick={() => set({ view })}
                className={`min-h-9 border border-line px-3 text-sm font-semibold first:rounded-l-md last:rounded-r-md ${
                  filters.view === view ? "border-accent bg-accent text-accent-ink" : "bg-bg"
                }`}
              >
                {view === "list" ? "List" : "Table"}
              </button>
            ))}
          </div>
        </div>
      </div>

      <details ref={more} className="group">
        <summary className="cursor-pointer text-sm font-semibold text-accent">
          More filters
        </summary>
        <div className="mt-3 flex flex-col gap-4">
          <ChipGroup label="Time" choices={TIMES} value={filters.time} onChange={(time) => set({ time })} />
          <ChipGroup label="Kind" choices={KINDS} value={filters.kind} onChange={(kind) => set({ kind })} />
          <div className="flex flex-wrap items-end gap-4">
            <Select
              label="Language"
              value={filters.language}
              onChange={(language) => set({ language })}
              choices={[["", "Any language"], ...languages.map((l): [string, string] => [l, l])]}
            />
            <Select
              label="Skill"
              value={filters.skill}
              onChange={(skill) => set({ skill })}
              choices={[["", "Any skill"], ...skills.map((s): [string, string] => [s, s])]}
            />
            <Select
              label="Updated"
              value={filters.fresh}
              onChange={(fresh) => set({ fresh })}
              choices={[["", "Any time"], ...FRESH]}
            />
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-ink-2">
                Minimum repo health: <span className="font-semibold text-ink">{health}</span>
              </span>
              <input
                type="range"
                min={0}
                max={100}
                step={5}
                value={health}
                onChange={(e) => setHealth(Number(e.target.value))}
                className="min-h-9 w-48 accent-accent"
              />
            </label>
          </div>
          <div className="flex flex-wrap gap-x-6">
            <Check checked={filters.quiet} onChange={(quiet) => set({ quiet })}>
              Less competition (3 comments or fewer)
            </Check>
            <Check checked={filters.noProposal} onChange={(noProposal) => set({ noProposal })}>
              Hide issues that need a proposal first
            </Check>
          </div>
        </div>
      </details>

      {narrowing ? (
        <button
          type="button"
          onClick={() =>
            onChange({ ...NO_FILTERS, sort: filters.sort, order: filters.order, seed: filters.seed, view: filters.view })
          }
          className="self-start text-sm text-ink-2 underline"
        >
          Clear filters ({narrowing})
        </button>
      ) : null}
    </section>
  );
}
