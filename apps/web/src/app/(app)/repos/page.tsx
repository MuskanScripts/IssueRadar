"use client";

// /repos, Repositories: every repo in the shared catalogue, healthiest first. New repos are
// marked, and so are the trending repos that leave at the next daily swap; keeping
// one (adding it to My Repositories) saves it.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { NewRepoTag } from "@/components/result-note";
import { getJson, send, sendJson, type WatchedRepo } from "@/lib/api";
import {
  BROWSE,
  languages,
  showRepos,
  SORTS,
  swapLine,
  VIEWS,
  type Browse,
  type Catalogue,
  type CatalogueRepo,
  type Sort,
  type View,
} from "@/lib/catalogue";

function healthStyle(health: number | null) {
  if (health === null) return "text-ink-2";
  if (health >= 75) return "text-good";
  if (health >= 50) return "text-ink";
  return "text-warn";
}

export default function RepositoriesPage() {
  const queryClient = useQueryClient();
  const [browse, setBrowse] = useState<Browse>(BROWSE);
  const set = (change: Partial<Browse>) => setBrowse((b) => ({ ...b, ...change }));
  const [busy, setBusy] = useState<string | null>(null);
  const catalogue = useQuery({
    queryKey: ["catalogue"],
    queryFn: () => getJson<Catalogue>("/api/v1/catalogue", "the repositories"),
  });
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["catalogue"] });
    queryClient.invalidateQueries({ queryKey: ["watches"] });
  };
  const keep = useMutation({
    mutationFn: (name: string) =>
      sendJson<WatchedRepo[]>("/api/v1/me/watches", "keep this repo", { json: { repo: name } }),
    onMutate: (name) => setBusy(name),
    onSettled: () => setBusy(null),
    onSuccess: refresh,
  });
  const unkeep = useMutation({
    mutationFn: (name: string) => send(`/api/v1/me/watches/${name}`, { method: "DELETE" }),
    onMutate: (name) => setBusy(name),
    onSettled: () => setBusy(null),
    onSuccess: refresh,
  });

  const data = catalogue.data;
  const leaving = data?.repos.filter((r) => r.leaving_next) ?? [];
  const shown = data ? showRepos(data.repos, browse) : [];
  const langs = data ? languages(data.repos) : [];
  const error = keep.error ?? unkeep.error;

  return (
    <main className="flex flex-col gap-5">
      <div>
        <h1 className="text-3xl font-bold">Repositories</h1>
        <p className="text-ink-2">
          Every repo FirstPR finds issues in, healthiest first. Their issues are in Explore and your
          daily picks.
        </p>
      </div>

      {data ? (
        <section aria-labelledby="swap-title" className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-5">
          <h2 id="swap-title" className="font-semibold">
            How trending repos change
          </h2>
          <p className="text-sm text-ink-2">
            {swapLine(data)} Repos that joined in the last {data.new_days} days are marked{" "}
            <NewRepoTag /> and never leave in that time. Keep a repo to save it: it goes into{" "}
            <Link href="/my-repos" className="underline">
              My Repositories
            </Link>{" "}
            and stays in the list for as long as anyone keeps it.
          </p>
          {leaving.length ? (
            <div className="rounded-md border border-warn/50 p-3 text-sm">
              <p className="font-semibold text-warn">Leaving at the next swap</p>
              <ul className="mt-1 flex flex-col gap-1">
                {leaving.map((repo) => (
                  <li key={repo.full_name} className="flex flex-wrap items-center gap-2">
                    <span className="font-mono">{repo.full_name}</span>
                    <span className="text-ink-2">health {repo.health ?? "unknown"}</span>
                    <button
                      type="button"
                      onClick={() => keep.mutate(repo.full_name)}
                      disabled={busy === repo.full_name}
                      className="rounded-md border border-line px-2 py-0.5 font-semibold disabled:opacity-50"
                    >
                      Keep it
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </section>
      ) : null}

      <div className="flex flex-wrap items-end gap-3">
        <div role="group" aria-label="Show" className="flex flex-wrap gap-2">
          {(Object.keys(VIEWS) as View[]).map((key) => (
            <button
              key={key}
              type="button"
              aria-pressed={browse.view === key}
              onClick={() => set({ view: key })}
              className={`min-h-9 rounded-full border px-3 text-sm font-semibold ${
                browse.view === key ? "border-accent bg-accent text-accent-ink" : "border-line"
              }`}
            >
              {VIEWS[key]}
            </button>
          ))}
        </div>
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-semibold">Search</span>
          <input
            type="search"
            value={browse.query}
            onChange={(e) => set({ query: e.target.value })}
            placeholder="Name, language or topic"
            className="min-h-9 rounded-md border border-line bg-bg px-3"
          />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-semibold">Language</span>
          <select
            value={browse.language}
            onChange={(e) => set({ language: e.target.value })}
            className="min-h-9 rounded-md border border-line bg-bg px-2"
          >
            <option value="">Any</option>
            {langs.map((lang) => (
              <option key={lang} value={lang}>
                {lang}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-semibold">Health</span>
          <select
            value={browse.minHealth}
            onChange={(e) => set({ minHealth: Number(e.target.value) })}
            className="min-h-9 rounded-md border border-line bg-bg px-2"
          >
            <option value={0}>Any</option>
            <option value={50}>50 or more</option>
            <option value={75}>75 or more</option>
            <option value={90}>90 or more</option>
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-semibold">Sort by</span>
          <select
            value={browse.sort}
            onChange={(e) => set({ sort: e.target.value as Sort })}
            className="min-h-9 rounded-md border border-line bg-bg px-2"
          >
            {(Object.keys(SORTS) as Sort[]).map((key) => (
              <option key={key} value={key}>
                {SORTS[key]}
              </option>
            ))}
          </select>
        </label>
      </div>

      {error ? <p className="text-sm text-warn">{error.message}</p> : null}
      {catalogue.error ? <p className="text-warn">{catalogue.error.message}</p> : null}
      {catalogue.isPending ? <p className="text-ink-2">Loading the repositories</p> : null}

      {data ? (
        <>
          <p className="text-sm text-ink-2" aria-live="polite">
            {shown.length} of {data.repos.length} repositories
          </p>
          {shown.length === 0 ? (
            <p className="text-ink-2">Nothing here with these choices.</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {shown.map((repo) => (
                <RepoRow
                  key={repo.full_name}
                  repo={repo}
                  busy={busy === repo.full_name}
                  onKeep={() => keep.mutate(repo.full_name)}
                  onUnkeep={() => unkeep.mutate(repo.full_name)}
                />
              ))}
            </ul>
          )}
        </>
      ) : null}
    </main>
  );
}

function RepoRow({
  repo,
  busy,
  onKeep,
  onUnkeep,
}: {
  repo: CatalogueRepo;
  busy: boolean;
  onKeep: () => void;
  onUnkeep: () => void;
}) {
  return (
    <li
      className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-surface px-4 py-3 ${
        repo.leaving_next ? "border-warn/60" : "border-line"
      }`}
    >
      <div className="flex min-w-0 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2">
          <Link href={`/repos/${repo.full_name}`} className="font-mono font-semibold underline-offset-2 hover:underline">
            {repo.full_name}
          </Link>
          {repo.new ? <NewRepoTag /> : null}
          {repo.leaving_next ? (
            <span className="rounded-full border border-warn px-2 py-0.5 text-xs font-semibold text-warn">
              Leaving next
            </span>
          ) : null}
          {repo.kept_by_you ? <span className="text-xs font-semibold text-good">Kept by you</span> : null}
        </div>
        {repo.description ? <p className="text-sm">{repo.description}</p> : null}
        <p className="text-sm text-ink-2">
          {repo.source_label}
          {repo.stars !== null ? ` · ${repo.stars.toLocaleString()} stars` : ""}
          {repo.language ? ` · ${repo.language}` : ""}
          {repo.analysed ? ` · ${repo.free_issues} free issues` : " · waiting for the first sync"}
          {repo.keepers > 0 ? ` · kept by ${repo.keepers} ${repo.keepers === 1 ? "person" : "people"}` : ""}
        </p>
      </div>
      <div className="flex items-center gap-4">
        <div className="text-right">
          <p className={`text-2xl font-bold tabular-nums ${healthStyle(repo.health)}`}>{repo.health ?? "-"}</p>
          <p className="text-xs text-ink-2">health</p>
        </div>
        {repo.kept_by_you ? (
          <button
            type="button"
            onClick={onUnkeep}
            disabled={busy}
            aria-label={`Stop keeping ${repo.full_name}`}
            className="min-h-9 rounded-md border border-line px-3 text-sm font-semibold disabled:opacity-50"
          >
            Stop keeping
          </button>
        ) : (
          <button
            type="button"
            onClick={onKeep}
            disabled={busy}
            aria-label={`Keep ${repo.full_name}`}
            className="min-h-9 rounded-md bg-accent px-3 text-sm font-semibold text-accent-ink hover:opacity-90 disabled:opacity-50"
          >
            {busy ? "Saving" : "Keep"}
          </button>
        )}
      </div>
    </li>
  );
}
