"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { ComingSoon } from "@/components/coming-soon";
import { FitBadge, IssueMeta, StateBadge, timeAgo } from "@/components/issue-bits";
import { ResultNote } from "@/components/result-note";
import { StartWorking } from "@/components/start-working";
import { timeLeft, useNow } from "@/components/use-now";
import { getJson, issuePath, logEvent, sendJson, type Issue, type IssueDetail } from "@/lib/api";
import { checkNote, type NoteContent } from "@/lib/notes";

function Panel({
  title,
  tag,
  children,
}: {
  title: string;
  // A short label that says what kind of information this is.
  tag?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="rounded-lg border border-line bg-surface p-5">
      <div className="mb-2 flex flex-wrap items-baseline gap-2">
        <h2 className="font-semibold">{title}</h2>
        {tag ? <span className="rounded-full border border-line px-2 py-0.5 text-xs text-ink-2">{tag}</span> : null}
      </div>
      {children}
    </section>
  );
}

function Lines({ items }: { items: string[] }) {
  if (!items.length) return <p className="text-sm text-ink-2">Nothing to add.</p>;
  return (
    <ul className="list-disc space-y-1 pl-5 text-sm text-ink-2">
      {items.map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  );
}

/** A term and its value, for the Facts and Estimates lists. */
function Row({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-3">
      <dt className="shrink-0 text-ink-2 sm:w-44">{term}</dt>
      <dd>{children}</dd>
    </div>
  );
}

const NOT_KNOWN = <span className="text-ink-2">Not measured yet</span>;

function Facts({ issue }: { issue: IssueDetail }) {
  const f = issue.facts;
  return (
    <Panel title="Facts" tag="From GitHub and your history">
      <dl className="flex flex-col gap-2 text-sm">
        <Row term="Labels">{f.labels.length ? f.labels.join(", ") : <span className="text-ink-2">None</span>}</Row>
        <Row term="Maintainer reply time">
          {f.reply_median_days !== null
            ? `A median of ${f.reply_median_days} days to a first reply (${f.reply_samples} issues)`
            : NOT_KNOWN}
        </Row>
        <Row term="Outside PRs accepted">
          {f.outside_prs_decided !== null
            ? `${f.outside_prs_accepted} of the last ${f.outside_prs_decided} from people outside the project`
            : NOT_KNOWN}
        </Row>
        <Row term="Last push">{f.pushed_at ? timeAgo(f.pushed_at) : NOT_KNOWN}</Row>
        <Row term={f.language ? `You and ${f.language}` : "You and this language"}>
          {f.language ? (
            <>
              {f.your_level ? `You said you know it (${f.your_level}). ` : "Not in your skills. "}
              {f.your_merged
                ? `${f.your_merged} merged pull request${f.your_merged === 1 ? "" : "s"} in ${f.language} repos.`
                : `This would be your first merged pull request in ${f.language}.`}
            </>
          ) : (
            <span className="text-ink-2">The repo has no main language.</span>
          )}
        </Row>
      </dl>
    </Panel>
  );
}

const PART_NAMES: Record<string, string> = {
  tier_fit: "Level",
  stack_fit: "What you know",
  repo_health: "Repo health",
  freshness: "Recent activity",
  low_competition: "Few comments",
};

function Estimates({ issue }: { issue: IssueDetail }) {
  const e = issue.estimates;
  const parts = Object.entries(e.fit_parts).filter(([key]) => key in PART_NAMES);
  return (
    <Panel title="Estimates" tag="Our guess, could be wrong">
      <dl className="flex flex-col gap-2 text-sm">
        <Row term="Time">{e.time_label}</Row>
        <Row term="Likely files">
          {e.likely_files.length ? (
            <ul className="flex flex-col gap-0.5">
              {e.likely_files.map((file) => (
                <li key={file} className="font-mono text-xs">
                  {file}
                </li>
              ))}
            </ul>
          ) : (
            <span className="text-ink-2">The issue names no files. Search the repo for the words in its title.</span>
          )}
        </Row>
        <Row term="Fit score">
          {e.fit !== null ? (
            <>
              {e.fit}% for you
              {parts.length ? (
                <span className="block text-xs text-ink-2">
                  {parts.map(([key, value]) => `${PART_NAMES[key]} ${value}`).join(" · ")}
                </span>
              ) : null}
            </>
          ) : (
            <span className="text-ink-2">No score: the issue is not open to start.</span>
          )}
        </Row>
      </dl>
    </Panel>
  );
}

function Similar({ owner, name, number }: { owner: string; name: string; number: string }) {
  const similar = useQuery({
    queryKey: ["similar", owner, name, number],
    queryFn: () => getJson<Issue[]>(`/api/v1/issues/${owner}/${name}/${number}/similar`, "similar issues"),
    staleTime: 5 * 60_000,
  });
  return (
    <aside aria-labelledby="similar-title" className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5">
      <h2 id="similar-title" className="font-semibold">
        Similar issues
      </h2>
      {similar.isPending ? <p className="text-sm text-ink-2">Looking for similar issues</p> : null}
      {similar.error ? <p className="text-sm text-warn">{similar.error.message}</p> : null}
      {similar.data && !similar.data.length ? (
        <p className="text-sm text-ink-2">
          Nothing close to this one is free right now.{" "}
          <Link href="/explore" className="underline">
            Browse Explore
          </Link>
        </p>
      ) : null}
      <ul className="flex flex-col gap-3">
        {similar.data?.map((other) => (
          <li key={`${other.repo}#${other.number}`} className="flex flex-col gap-1 text-sm">
            <span className="font-mono text-xs text-ink-2">
              {other.repo} #{other.number}
            </span>
            <Link href={issuePath(other)} className="font-semibold hover:underline">
              {other.title}
            </Link>
            <span className="text-xs text-ink-2">
              {other.time_label}
              {other.fit !== null ? ` · ${other.fit}% fit` : ""}
            </span>
          </li>
        ))}
      </ul>
    </aside>
  );
}

export default function IssuePage() {
  const { owner, name, number } = useParams<{ owner: string; name: string; number: string }>();
  const queryClient = useQueryClient();
  const key = ["issue", owner, name, number];
  // Re-renders the "Checked N minutes ago" line every half minute.
  const now = useNow();
  const { data: issue, error } = useQuery({
    queryKey: key,
    queryFn: () => getJson<IssueDetail>(`/api/v1/issues/${owner}/${name}/${number}`, "this issue"),
  });
  const [note, setNote] = useState<NoteContent | null>(null);
  const check = useMutation({
    mutationFn: () =>
      sendJson<IssueDetail>(`/api/v1/issues/${owner}/${name}/${number}/check`, "check GitHub"),
    onSuccess: (fresh) => {
      if (issue && fresh.live) {
        const before = issue.live ?? { open: true, assignees: [], comments: issue.comments };
        setNote(checkNote(before, fresh.live));
      }
      queryClient.setQueryData(key, fresh);
    },
  });

  if (error) {
    return (
      <main className="flex flex-col gap-3">
        <p className="text-warn">{error.message}</p>
        <Link href="/explore" className="font-semibold text-accent underline">
          Back to Explore
        </Link>
      </main>
    );
  }
  if (!issue) return <p className="text-ink-2">Loading</p>;
  const open = issue.availability === "free" || issue.availability === "likely_free";
  const checkedAt = issue.live?.checked_at ?? issue.refreshed_at;

  return (
    <main className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_18rem]">
      <div className="flex min-w-0 flex-col gap-5">
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm text-ink-2">
              {issue.repo} #{issue.number}
            </span>
            <StateBadge issue={issue} />
            <FitBadge fit={issue.fit} />
            {issue.held_until ? (
              <span className="rounded-full border border-accent/40 px-2 py-0.5 text-xs font-semibold text-accent">
                Your pick, held for {timeLeft(issue.held_until, now)}
              </span>
            ) : null}
          </div>
          <h1 className="text-3xl font-bold">{issue.title}</h1>
          <IssueMeta issue={issue} />
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <span className="text-ink-2" title={new Date(checkedAt).toLocaleString()}>
              Checked {timeAgo(checkedAt)} on GitHub
            </span>
            <button
              type="button"
              onClick={() => check.mutate()}
              disabled={check.isPending}
              className="rounded-md border border-line px-3 py-1 font-semibold disabled:opacity-50"
            >
              {check.isPending ? "Checking" : "Check now"}
            </button>
          </div>
          {check.error ? <p className="text-sm text-warn">{check.error.message}</p> : null}
          <ResultNote note={note} />
        </div>

        {issue.why.length === 1 && issue.why[0].startsWith("Someone else") ? (
          <p className="rounded-md border border-line border-l-4 border-l-accent bg-surface p-3 text-sm">{issue.why[0]}</p>
        ) : null}
        {issue.live?.note ? (
          <p role="alert" className="rounded-md border border-warn/40 border-l-4 border-l-warn bg-surface p-3 text-sm">
            {issue.live.note}
          </p>
        ) : null}

        <div className="flex flex-wrap gap-3">
          {issue.url ? (
            <a
              href={issue.url}
              target="_blank"
              rel="noreferrer"
              onClick={() => logEvent(issue, "issue", "github")}
              className="rounded-md bg-accent px-4 py-2 font-semibold text-accent-ink hover:opacity-90"
            >
              Open on GitHub
            </a>
          ) : null}
          <Link href="/explore" className="rounded-md border border-line px-4 py-2 font-semibold">
            Back to Explore
          </Link>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <Facts issue={issue} />
          <Estimates issue={issue} />
          <Panel title={open ? "Why we think it is free" : "What our last sync saw"}>
            <Lines items={issue.availability_reasons} />
          </Panel>
          <Panel title="How hard it looks">
            <Lines items={issue.difficulty_reasons} />
            {issue.discussion_first ? (
              <p className="mt-2 text-sm text-warn">Agree on the approach in the issue before coding.</p>
            ) : null}
          </Panel>
          <Panel title="What to do first">
            <ol className="list-decimal space-y-1 pl-5 text-sm text-ink-2">
              {issue.checklist.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ol>
            {issue.repo_notes ? <p className="mt-2 text-sm">{issue.repo_notes}</p> : null}
          </Panel>
          <Panel title={`Repo health${issue.health !== null ? `: ${issue.health} of 100` : ""}`}>
            {issue.repo_description ? <p className="mb-2 text-sm">{issue.repo_description}</p> : null}
            <Lines items={issue.health_reasons} />
          </Panel>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <StartWorking repo={issue.repo} number={issue.number} open={open || issue.held_until !== null} />
          <ComingSoon feature="ai-mentor" title="Mentor">
            Ask for a hint when you are stuck: where the code lives, how to run the tests, what the
            maintainers expect.
          </ComingSoon>
        </div>
      </div>

      <div className="lg:sticky lg:top-4">
        <Similar owner={owner} name={name} number={number} />
      </div>
    </main>
  );
}
