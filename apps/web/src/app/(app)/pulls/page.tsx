"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { timeAgo } from "@/components/issue-bits";
import { NewTag, ResultNote, setNewKeys, useNewKeys } from "@/components/result-note";
import { useNow } from "@/components/use-now";
import { getJson, sendJson, type Pull, type PullChanges, type Pulls } from "@/lib/api";
import { diffNote } from "@/lib/notes";

const DONE = new Set(["merged", "closed_unmerged"]);
// Stop waiting for the check to land after this long; it keeps going in the background.
const CHECK_WAIT_MS = 3 * 60_000;
const PULL_NOUNS = {
  one: "pull request",
  many: "pull requests",
  added: "new",
  removed: "no longer tracked",
  changed: "with a new status or activity",
};

const keyOf = (p: Pull) => `${p.repo}#${p.number}`;

function PullCard({ pull, isNew }: { pull: Pull; isNew: boolean }) {
  const [copied, setCopied] = useState(false);
  const tone = pull.needs_you
    ? "border-warn/40 text-warn"
    : DONE.has(pull.status)
      ? "border-line text-ink-2"
      : "border-good/40 text-good";
  return (
    <li className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-sm text-ink-2">
          {pull.repo} #{pull.number}
        </span>
        <span className={`rounded-full border px-2 py-0.5 text-xs font-semibold ${tone}`}>
          {pull.status_label}
        </span>
        {pull.draft ? <span className="text-xs text-ink-2">Draft</span> : null}
        {isNew ? <NewTag /> : null}
      </div>
      {pull.url ? (
        <a href={pull.url} target="_blank" rel="noreferrer" className="text-lg font-semibold hover:underline">
          {pull.title}
        </a>
      ) : (
        <span className="text-lg font-semibold">{pull.title}</span>
      )}
      <p className={pull.needs_you ? "font-semibold" : "text-ink-2"}>{pull.what_to_do}</p>
      {pull.reasons.length ? (
        <ul className="list-disc pl-5 text-sm text-ink-2">
          {pull.reasons.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      ) : null}
      {pull.timeline.length ? (
        <details className="text-sm">
          <summary className="cursor-pointer text-ink-2">Recent activity</summary>
          <ul className="mt-1 space-y-0.5">
            {pull.timeline.map((t) => (
              <li key={`${t.at}${t.text}`}>
                <span className="text-ink-2">{timeAgo(t.at)}:</span> {t.text}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {pull.nudge ? (
        <div className="rounded-md border border-line p-3 text-sm">
          <p className="mb-1 font-semibold">A polite nudge, ready to copy</p>
          <p className="mb-2 text-ink-2">{pull.nudge}</p>
          <button
            type="button"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(pull.nudge ?? "");
                setCopied(true);
              } catch {
                setCopied(false);
              }
            }}
            className="rounded-md border border-line px-3 py-1 font-semibold"
          >
            {copied ? "Copied. Paste it as a comment on GitHub" : "Copy"}
          </button>
          <p className="mt-1 text-xs text-ink-2">FirstPR never posts it for you.</p>
        </div>
      ) : null}
    </li>
  );
}

function Group({
  title,
  pulls,
  empty,
  fresh,
}: {
  title: string;
  pulls: Pull[];
  empty: string;
  fresh: Set<string>;
}) {
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-xl font-semibold">
        {title} <span className="text-ink-2">({pulls.length})</span>
      </h2>
      {pulls.length ? (
        <ul className="flex flex-col gap-3">
          {pulls.map((p) => (
            <PullCard key={keyOf(p)} pull={p} isNew={fresh.has(keyOf(p))} />
          ))}
        </ul>
      ) : (
        <p className="text-sm text-ink-2">{empty}</p>
      )}
    </section>
  );
}

export default function PullsPage() {
  const queryClient = useQueryClient();
  const now = useNow(15_000);
  const { data, error } = useQuery({
    queryKey: ["pulls"],
    queryFn: () => getJson<Pulls>("/api/v1/me/pulls", "your pull requests"),
    refetchInterval: 60_000,
  });
  const [asked, setAsked] = useState<number | null>(null);
  const refresh = useMutation({
    mutationFn: () => sendJson<Pulls>("/api/v1/me/pulls/refresh", "check GitHub"),
    onSuccess: (fresh) => {
      queryClient.setQueryData(["pulls"], fresh);
      queryClient.removeQueries({ queryKey: ["pull-changes"] });
      setAsked(Date.now());
      // "New" lasts until the next check.
      setNewKeys("pulls", []);
    },
  });
  // The check runs in the background; ask every few seconds what it changed.
  const waiting = asked !== null && now - asked < CHECK_WAIT_MS;
  const checkChanges = useQuery({
    queryKey: ["pull-changes"],
    queryFn: () => getJson<PullChanges>("/api/v1/me/pulls/changes", "what changed"),
    enabled: asked !== null,
    refetchInterval: (query) => (query.state.data?.landed || !waiting ? false : 5_000),
  });
  const landed = checkChanges.data?.landed ? checkChanges.data : null;
  const diff = landed?.diff ?? null;
  useEffect(() => {
    if (!diff) return;
    setNewKeys("pulls", diff.added);
    queryClient.invalidateQueries({ queryKey: ["pulls"] });
  }, [diff, queryClient]);
  const fresh = useNewKeys("pulls").keys;
  const note =
    landed && diff ? diffNote(diff, "Checked GitHub", landed.checked_at ?? new Date(), PULL_NOUNS) : null;

  if (error) return <p className="text-warn">{error.message}</p>;
  if (!data) return <p className="text-ink-2">Loading</p>;
  const needs = data.items.filter((p) => p.needs_you);
  const waitingOn = data.items.filter((p) => !p.needs_you && !DONE.has(p.status));
  const done = data.items.filter((p) => DONE.has(p.status));
  const waitUntil = data.next_refresh_at ? new Date(data.next_refresh_at).getTime() : 0;
  const cooling = waitUntil > now;

  return (
    <main className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold">My pull requests</h1>
          <p className="text-ink-2">
            What needs you first. Checked {timeAgo(data.checked_at)}; GitHub is checked every 2
            hours, and within a minute when a webhook arrives.
          </p>
        </div>
        <div className="flex flex-col items-end gap-1">
          <button
            type="button"
            onClick={() => refresh.mutate()}
            disabled={refresh.isPending || cooling}
            className="rounded-md border border-line px-4 py-2 font-semibold disabled:opacity-50"
          >
            {refresh.isPending ? "Asking GitHub" : "Check now"}
          </button>
          {cooling ? (
            <span className="text-xs text-ink-2">
              Again in {Math.max(1, Math.round((waitUntil - now) / 60_000))} min
            </span>
          ) : null}
        </div>
      </div>
      {refresh.error ? <p className="text-sm text-warn">{refresh.error.message}</p> : null}
      {asked !== null && !landed ? (
        <p className="rounded-md border border-line bg-surface p-3 text-sm">
          {waiting
            ? "Checking GitHub. This page updates when it is done."
            : "The check is taking longer than usual. Changes show up here as they arrive."}
        </p>
      ) : null}
      <ResultNote note={note} />
      {data.items.length === 0 ? (
        <p className="rounded-lg border border-line bg-surface p-5 text-ink-2">
          No pull requests yet. Ones you open through FirstPR, and your other public pull requests
          from the last 90 days, show up here after the next check.
        </p>
      ) : (
        <>
          <Group title="Needs you" pulls={needs} empty="Nothing needs you right now." fresh={fresh} />
          <Group title="Waiting on others" pulls={waitingOn} empty="Nothing waiting." fresh={fresh} />
          <Group title="Done" pulls={done} empty="Nothing merged or closed yet." fresh={fresh} />
        </>
      )}
    </main>
  );
}
