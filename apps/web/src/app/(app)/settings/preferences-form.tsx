"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { ResultNote } from "@/components/result-note";
import { WeightSliders } from "@/components/weight-sliders";
import { getJson, sendJson, type IssueKind, type Preferences, type PreferencesIn } from "@/lib/api";
import { clock, plural, type NoteContent } from "@/lib/notes";

const KIND_LABELS: Record<IssueKind, string> = {
  docs: "Documentation",
  tests: "Tests",
  bug: "Bug fixes",
  feature: "Small features",
  refactor: "Refactoring",
  ci: "CI and build",
};

// What each part of the form is called in the "what changed" note.
const SECTIONS: [keyof PreferencesIn, string][] = [
  ["trending", "Trending weights"],
  ["ranking", "issue ranking"],
  ["kinds", "kinds of issue"],
  ["min_health", "minimum repo health"],
  ["sizes", "repo sizes"],
  ["skip_discussion_first", "discussion-first issues"],
];

function inputOf(p: Preferences): PreferencesIn {
  return {
    trending: p.trending,
    ranking: p.ranking,
    kinds: p.kinds,
    min_health: p.min_health,
    sizes: p.sizes,
    skip_discussion_first: p.skip_discussion_first,
  };
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

function changedSections(before: PreferencesIn, after: PreferencesIn): string[] {
  return SECTIONS.filter(([key]) => !same(before[key], after[key])).map(([, label]) => label);
}

function toggle<T>(list: T[], value: T, on: boolean): T[] {
  return on ? [...list, value] : list.filter((v) => v !== value);
}

export function PreferencesForm() {
  const { data, error } = useQuery({
    queryKey: ["preferences"],
    queryFn: () => getJson<Preferences>("/api/v1/me/preferences", "your preferences"),
  });
  if (error) return <p className="text-warn">{error.message}</p>;
  if (!data) return <p className="text-ink-2">Loading</p>;
  return <Form data={data} />;
}

function Form({ data }: { data: Preferences }) {
  const queryClient = useQueryClient();
  const healthId = useId();
  const [draft, setDraft] = useState<PreferencesIn>(() => inputOf(data));
  const [note, setNote] = useState<NoteContent | null>(null);

  const save = useMutation({
    mutationFn: (body: PreferencesIn) =>
      sendJson<Preferences>("/api/v1/me/preferences", "save your preferences", { method: "PUT", json: body }),
    onSuccess: (fresh) => {
      const changed = changedSections(inputOf(data), inputOf(fresh));
      queryClient.setQueryData(["preferences"], fresh);
      setDraft(inputOf(fresh));
      const at = clock(new Date());
      setNote(
        changed.length
          ? {
              title: `Saved at ${at} · ${plural(changed.length, "change", "changes")}`,
              details: [
                ...changed.slice(0, 2).map((label) => `Changed: ${label}`),
                changed.length > 2
                  ? `Changed: ${changed.slice(2).join(", ")}`
                  : "Explore and your next daily pick use them.",
              ],
            }
          : { title: `Saved at ${at} · nothing changed`, details: ["These were already saved."] },
      );
    },
  });

  const dirty = !same(draft, inputOf(data));
  const atDefaults =
    same(draft.trending, data.defaults.trending) &&
    same(draft.ranking, data.defaults.ranking) &&
    draft.kinds.length === 0 &&
    draft.min_health === 0 &&
    draft.sizes.length === 0 &&
    !draft.skip_discussion_first;
  const zero = (w: Record<string, number>) => Object.values(w).every((v) => v === 0);
  const edit = (change: Partial<PreferencesIn>) => {
    setDraft({ ...draft, ...change });
    setNote(null);
  };

  return (
    <section className="flex flex-col gap-6 rounded-lg border border-line bg-surface p-5">
      <div>
        <h2 className="font-semibold">How things are ranked for you</h2>
        <p className="text-sm text-ink-2">
          Each slider sets how much one signal counts; the percentage is its share of the total.
        </p>
      </div>

      <fieldset className="flex flex-col gap-3">
        <legend className="mb-2 font-semibold">Trending repos</legend>
        <WeightSliders
          items={data.options.trending}
          values={draft.trending}
          defaults={data.defaults.trending}
          onChange={(next) => edit({ trending: next as PreferencesIn["trending"] })}
        />
      </fieldset>

      <fieldset className="flex flex-col gap-3">
        <legend className="mb-2 font-semibold">Issues for you (Explore and daily picks)</legend>
        <WeightSliders
          items={data.options.ranking}
          values={draft.ranking}
          defaults={data.defaults.ranking}
          onChange={(next) => edit({ ranking: next as PreferencesIn["ranking"] })}
        />
      </fieldset>

      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 font-semibold">Kinds of issue</legend>
        <p className="text-sm text-ink-2">None ticked means every kind.</p>
        <div className="grid gap-2 sm:grid-cols-3">
          {data.options.kinds.map((kind) => (
            <label key={kind} className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={draft.kinds.includes(kind)}
                onChange={(e) => edit({ kinds: toggle(draft.kinds, kind, e.target.checked) })}
                className="accent-[var(--accent)]"
              />
              {KIND_LABELS[kind]}
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset className="flex flex-col gap-3">
        <legend className="mb-1 font-semibold">Repo size and safety</legend>
        <div className="grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1 sm:grid-cols-[14rem_1fr_6rem]">
          <label htmlFor={healthId} className="text-sm font-semibold">
            Minimum repo health
          </label>
          <input
            id={healthId}
            type="range"
            min={0}
            max={100}
            step={5}
            value={draft.min_health}
            aria-valuetext={draft.min_health ? `${draft.min_health} or more` : "Any"}
            onChange={(e) => edit({ min_health: Number(e.target.value) })}
            className="col-span-2 row-start-2 w-full accent-[var(--accent)] sm:col-span-1 sm:row-start-auto"
          />
          <span className="text-right text-sm tabular-nums text-ink-2">
            {draft.min_health ? `${draft.min_health}+` : "Any"}
          </span>
        </div>
        <p className="text-sm text-ink-2">Repo sizes by stars. None ticked means any size.</p>
        <div className="flex flex-col gap-2">
          {data.options.sizes.map((size) => (
            <label key={size.key} className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={draft.sizes.includes(size.key)}
                onChange={(e) => edit({ sizes: toggle(draft.sizes, size.key, e.target.checked) })}
                className="accent-[var(--accent)]"
              />
              {size.label}
            </label>
          ))}
        </div>
        <label className="flex items-start gap-3">
          <input
            type="checkbox"
            checked={draft.skip_discussion_first}
            onChange={(e) => edit({ skip_discussion_first: e.target.checked })}
            className="mt-1 accent-[var(--accent)]"
          />
          <span>
            <span className="block font-semibold">Skip issues that need a discussion first</span>
            <span className="text-sm text-ink-2">
              Some issues ask you to agree an approach with the maintainers before writing code.
            </span>
          </span>
        </label>
      </fieldset>

      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => save.mutate(draft)}
          disabled={save.isPending || zero(draft.trending) || zero(draft.ranking)}
          className="rounded-md bg-accent px-4 py-2 font-semibold text-accent-ink disabled:opacity-50"
        >
          {save.isPending ? "Saving" : "Save"}
        </button>
        <button
          type="button"
          onClick={() =>
            edit({
              trending: data.defaults.trending,
              ranking: data.defaults.ranking,
              kinds: [],
              min_health: 0,
              sizes: [],
              skip_discussion_first: false,
            })
          }
          disabled={atDefaults}
          className="rounded-md border border-line px-4 py-2 font-semibold disabled:opacity-50"
        >
          Back to defaults
        </button>
        {dirty ? <span className="text-sm text-ink-2">Not saved yet</span> : null}
      </div>
      {save.error ? <p className="text-sm text-warn">{save.error.message}</p> : null}
      <ResultNote note={note} />
    </section>
  );
}
