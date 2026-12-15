"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { getJson, send, sendJson, type WatchedRepo } from "@/lib/api";

function healthStyle(health: number | null) {
  if (health === null) return "text-ink-2";
  if (health >= 75) return "text-good";
  if (health >= 50) return "text-ink";
  return "text-warn";
}

function RepoCard({ repo, onRemove }: { repo: WatchedRepo; onRemove: () => void }) {
  const a = repo.analysis;
  return (
    <li className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <a
            href={`https://github.com/${repo.full_name}`}
            target="_blank"
            rel="noreferrer"
            className="font-mono font-semibold underline-offset-2 hover:underline"
          >
            {repo.full_name}
          </a>
          <p className="text-sm text-ink-2">
            {a.analysed ? `${a.free_issues} free issues` : "Waiting for the first sync"}
            {repo.synced_with === "app" ? ", synced by FirstPR" : ", synced with your token"}
          </p>
        </div>
        <div className="text-right">
          <p className={`text-3xl font-bold ${healthStyle(a.health)}`}>{a.health ?? "–"}</p>
          <p className="text-xs text-ink-2">health</p>
        </div>
      </div>

      <p
        className={`rounded-md px-3 py-2 text-sm ${
          a.on_trending
            ? "bg-accent text-accent-ink"
            : a.good_enough
              ? "border border-line"
              : "border border-dashed border-line text-ink-2"
        }`}
      >
        {a.on_trending ? "★ " : ""}
        {a.verdict}
      </p>

      {a.health_reasons.length ? (
        <details>
          <summary className="cursor-pointer text-sm">Why this health score</summary>
          <ul className="mt-2 list-disc pl-5 text-sm text-ink-2">
            {a.health_reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </details>
      ) : null}

      <div>
        <button type="button" onClick={onRemove} className="text-sm text-ink-2 underline">
          Stop watching
        </button>
      </div>
    </li>
  );
}

export default function ReposPage() {
  const queryClient = useQueryClient();
  const [repo, setRepo] = useState("");
  const { data, error } = useQuery({
    queryKey: ["watches"],
    queryFn: () => getJson<WatchedRepo[]>("/api/v1/me/watches", "your repos"),
    // A new repo is analysed by a sync a minute or so later: check back until it is.
    refetchInterval: (query) =>
      query.state.data?.some((w) => !w.analysis.analysed) ? 15_000 : false,
  });
  const add = useMutation({
    mutationFn: (name: string) =>
      sendJson<WatchedRepo[]>("/api/v1/me/watches", "add this repo", { json: { repo: name } }),
    onSuccess: (fresh) => {
      setRepo("");
      queryClient.setQueryData(["watches"], fresh);
    },
  });
  const remove = useMutation({
    mutationFn: (name: string) => send(`/api/v1/me/watches/${name}`, { method: "DELETE" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["watches"] }),
  });

  return (
    <main className="flex flex-col gap-5">
      <div>
        <h1 className="text-3xl font-bold">My repos</h1>
        <p className="text-ink-2">
          Add any public GitHub repo. FirstPR syncs it, scores how healthy it is, and adds its
          issues to your picks and Explore. Repos with health 75+ and at least 3 free issues also
          join Trending, so everyone gets them.
        </p>
      </div>

      <form
        className="flex flex-wrap gap-2 rounded-lg border border-line bg-surface p-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (repo.trim()) add.mutate(repo.trim());
        }}
      >
        <input
          aria-label="Repository link"
          value={repo}
          onChange={(e) => setRepo(e.target.value)}
          placeholder="https://github.com/owner/name or owner/name"
          className="min-w-0 flex-1 rounded-md border border-line bg-bg px-3 py-2 font-mono text-sm"
        />
        <button
          type="submit"
          disabled={add.isPending || !repo.trim()}
          className="rounded-md bg-accent px-4 py-2 font-semibold text-accent-ink disabled:opacity-50"
        >
          {add.isPending ? "Checking…" : "Add and analyse"}
        </button>
        {add.error ? <p className="w-full text-sm text-warn">{add.error.message}</p> : null}
      </form>

      {error ? <p className="text-warn">{error.message}</p> : null}
      {!data && !error ? <p className="text-ink-2">Loading</p> : null}
      {data && !data.length ? (
        <p className="text-ink-2">No repos of your own yet. Paste a link above to add one.</p>
      ) : null}
      {data?.length ? (
        <ul className="grid gap-4 md:grid-cols-2">
          {data.map((w) => (
            <RepoCard key={w.full_name} repo={w} onRemove={() => remove.mutate(w.full_name)} />
          ))}
        </ul>
      ) : null}
    </main>
  );
}
