"use client";

// /repos/[owner]/[name]: one repo. Header with Follow, health with its parts, commits per
// week for 12 weeks, and the issues you could take, best fit first. From FirstPR's
// stored copy: opening this page never asks GitHub.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { IssueRow, timeAgo } from "@/components/issue-bits";
import { getJson, send, sendJson, type WatchedRepo } from "@/lib/api";
import { barHeights, commitSummary, weekLabels, type RepoPage } from "@/lib/repo-page";

function healthStyle(health: number | null) {
  if (health === null) return "text-ink-2";
  if (health >= 75) return "text-good";
  if (health >= 50) return "text-ink";
  return "text-warn";
}

function Header({ repo }: { repo: RepoPage }) {
  const queryClient = useQueryClient();
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["repo", repo.full_name.toLowerCase()] });
    queryClient.invalidateQueries({ queryKey: ["watches"] });
    queryClient.invalidateQueries({ queryKey: ["catalogue"] });
  };
  const follow = useMutation({
    mutationFn: () =>
      sendJson<WatchedRepo[]>("/api/v1/me/watches", "follow this repo", { json: { repo: repo.full_name } }),
    onSuccess: refresh,
  });
  const unfollow = useMutation({
    mutationFn: () => send(`/api/v1/me/watches/${repo.full_name}`, { method: "DELETE" }),
    onSuccess: refresh,
  });
  const facts = [
    repo.language,
    repo.stars !== null ? `${repo.stars.toLocaleString()} stars` : null,
    repo.forks !== null ? `${repo.forks.toLocaleString()} forks` : null,
    repo.source_label,
    repo.archived ? "Archived" : null,
  ].filter(Boolean);
  const busy = follow.isPending || unfollow.isPending;
  const error = follow.error ?? unfollow.error;
  return (
    <header className="flex flex-col gap-3">
      <p className="text-sm">
        <Link href="/repos" className="text-ink-2 underline">
          Repositories
        </Link>
      </p>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="break-words font-mono text-3xl font-bold">{repo.full_name}</h1>
          {repo.description ? <p className="mt-1 max-w-2xl">{repo.description}</p> : null}
          <p className="mt-1 text-sm text-ink-2">{facts.join(" · ")}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {repo.followed_by_you ? (
            <button
              type="button"
              onClick={() => unfollow.mutate()}
              disabled={busy}
              className="min-h-10 rounded-md border border-line px-4 font-semibold disabled:opacity-50"
            >
              Unfollow
            </button>
          ) : (
            <button
              type="button"
              onClick={() => follow.mutate()}
              disabled={busy}
              className="min-h-10 rounded-md bg-accent px-4 font-semibold text-accent-ink hover:opacity-90 disabled:opacity-50"
            >
              {follow.isPending ? "Following" : "Follow"}
            </button>
          )}
          <a
            href={repo.html_url}
            target="_blank"
            rel="noreferrer"
            className="flex min-h-10 items-center rounded-md border border-line px-4 font-semibold"
          >
            Open on GitHub
          </a>
        </div>
      </div>
      {error ? <p className="text-sm text-warn">{error.message}</p> : null}
    </header>
  );
}

function Health({ repo }: { repo: RepoPage }) {
  return (
    <section aria-labelledby="health-title" className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="health-title" className="text-lg font-semibold">
            Health
          </h2>
          <p className="text-sm text-ink-2">Will a maintainer look at your pull request? 0 to 100.</p>
        </div>
        <p className={`text-4xl font-bold tabular-nums ${healthStyle(repo.health)}`}>
          {repo.health ?? "-"}
          <span className="sr-only"> out of 100</span>
        </p>
      </div>
      {!repo.enough_data ? (
        <p className="text-sm text-ink-2">
          Not enough data yet: the parts below fill in after the repo&apos;s next full sync.
        </p>
      ) : null}
      <ul className="flex flex-col gap-3">
        {repo.parts.map((part) => (
          <li key={part.key} className="flex flex-col gap-1">
            <div className="flex flex-wrap justify-between gap-2 text-sm">
              <span className="font-semibold">{part.label}</span>
              <span className="tabular-nums text-ink-2">{part.value === null ? "Not enough data" : `${part.value} / 100`}</span>
            </div>
            <div
              role="meter"
              aria-label={part.label}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={part.value ?? undefined}
              aria-valuetext={part.value === null ? "Not enough data" : `${part.value} out of 100`}
              className="h-2 overflow-hidden rounded-full bg-line"
            >
              {part.value !== null ? (
                <div className="h-full rounded-full bg-accent" style={{ width: `${Math.max(part.value, 2)}%` }} />
              ) : null}
            </div>
            {part.detail ? <span className="text-xs text-ink-2">{part.detail}</span> : null}
          </li>
        ))}
        <li className="flex flex-col gap-1 text-sm">
          <span className="font-semibold">Tests</span>
          <span className="text-ink-2">
            {repo.tests.found ? (
              <>
                Run with <code className="font-mono text-ink">{repo.tests.commands.join(" && ")}</code>
                {repo.tests.source ? ` (from ${repo.tests.source})` : ""}
              </>
            ) : (
              "Not clear from the repo's files: check CONTRIBUTING."
            )}
            {repo.contributing_url ? (
              <>
                {" "}
                <a href={repo.contributing_url} target="_blank" rel="noreferrer" className="underline">
                  Open CONTRIBUTING
                </a>
              </>
            ) : null}
          </span>
        </li>
      </ul>
      {repo.health_reasons.length ? (
        <details className="text-sm">
          <summary className="cursor-pointer font-semibold">Why this score</summary>
          <ul className="mt-2 list-disc pl-5 text-ink-2">
            {repo.health_reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}

function Commits({ weekly }: { weekly: number[] | null }) {
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  if (!weekly) {
    return (
      <section aria-labelledby="commits-title" className="rounded-lg border border-line bg-surface p-5">
        <h2 id="commits-title" className="text-lg font-semibold">
          Commits per week
        </h2>
        <p className="text-sm text-ink-2">Not enough data yet: GitHub is still counting this repo&apos;s commits.</p>
      </section>
    );
  }
  const labels = weekLabels(weekly.length);
  const heights = barHeights(weekly);
  const summary = commitSummary(weekly);
  const most = Math.max(...weekly);
  return (
    <section aria-labelledby="commits-title" className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="commits-title" className="text-lg font-semibold">
          Commits per week, last {weekly.length} weeks
        </h2>
        <button type="button" onClick={() => setTable((t) => !t)} className="text-sm underline">
          {table ? "Show the chart" : "Show as a table"}
        </button>
      </div>
      <p className="text-sm text-ink-2">{summary}</p>
      {table ? (
        <table className="text-sm">
          <thead>
            <tr className="text-left text-ink-2">
              <th className="py-1 pr-4 font-normal">Week</th>
              <th className="py-1 font-normal">Commits</th>
            </tr>
          </thead>
          <tbody>
            {weekly.map((count, i) => (
              <tr key={labels[i]} className="border-t border-line">
                <td className="py-1 pr-4">{labels[i]}</td>
                <td className="py-1 tabular-nums">{count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        // The summary above says what the chart shows; the bars are for sighted readers.
        <div aria-hidden="true" className="flex flex-col gap-1">
          <div className="relative flex h-40 items-end gap-[2px] border-b border-line">
            <span className="absolute -top-1 left-0 text-xs text-ink-2">{most}</span>
            {weekly.map((count, i) => (
              <div
                key={labels[i]}
                onMouseEnter={() => setHover(i)}
                onMouseLeave={() => setHover(null)}
                className="relative flex h-full flex-1 items-end justify-center"
              >
                <div
                  className={`w-full max-w-6 rounded-t ${hover === i ? "bg-ink" : "bg-accent"}`}
                  style={{ height: `${heights[i] * 100}%` }}
                />
                {hover === i ? (
                  <div className="pointer-events-none absolute bottom-full z-10 mb-1 whitespace-nowrap rounded-md border border-line bg-surface px-2 py-1 text-xs shadow">
                    {labels[i]}: <span className="font-semibold tabular-nums">{count}</span>
                  </div>
                ) : null}
              </div>
            ))}
          </div>
          <div className="flex justify-between text-xs text-ink-2">
            <span>{labels[0]}</span>
            <span>{labels[labels.length - 1]}</span>
          </div>
        </div>
      )}
    </section>
  );
}

export default function RepoDetailPage() {
  const { owner, name } = useParams<{ owner: string; name: string }>();
  const full = `${owner}/${name}`;
  const repo = useQuery({
    queryKey: ["repo", full.toLowerCase()],
    queryFn: () => getJson<RepoPage>(`/api/v1/repos/${full}`, "this repo"),
  });
  if (repo.error) {
    return (
      <main className="flex flex-col gap-3">
        <h1 className="font-mono text-3xl font-bold">{full}</h1>
        <p className="text-warn">{repo.error.message}</p>
        <p>
          <Link href="/my-repos" className="underline">
            Add it in My Repositories
          </Link>{" "}
          or{" "}
          <Link href="/repos" className="underline">
            browse the repositories
          </Link>
          .
        </p>
      </main>
    );
  }
  const data = repo.data;
  if (!data) return <p className="text-ink-2">Loading</p>;
  return (
    <main className="flex flex-col gap-5">
      <Header repo={data} />
      <div className="grid gap-5 lg:grid-cols-2">
        <Health repo={data} />
        <Commits weekly={data.weekly_commits} />
      </div>
      <section aria-labelledby="issues-title" className="flex flex-col gap-3">
        <div>
          <h2 id="issues-title" className="text-lg font-semibold">
            Issues you could take
          </h2>
          <p className="text-sm text-ink-2">
            {data.open_issues
              ? `${data.open_issues} free ${data.open_issues === 1 ? "issue" : "issues"}, best fit for you first.`
              : "No free issues right now. Follow the repo to hear when new ones open."}
            {data.synced_at ? ` Checked ${timeAgo(data.synced_at)}.` : ""}
          </p>
        </div>
        {data.issues.length ? (
          <ul className="flex flex-col gap-3">
            {data.issues.map((issue) => (
              <IssueRow key={issue.number} issue={issue} surface="explore" />
            ))}
          </ul>
        ) : null}
      </section>
    </main>
  );
}
