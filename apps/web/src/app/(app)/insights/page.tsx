"use client";

// /insights: your pull requests per month, how long merging takes, the languages of the
// repos you worked in, and how fast those repos reply. Every chart has a table view.

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Bars, ChartFrame, Columns } from "@/components/charts";
import { getJson } from "@/lib/api";
import {
  days,
  languagesSummary,
  monthLabel,
  monthsSummary,
  repliesSummary,
  type Insights,
} from "@/lib/insights";

export default function InsightsPage() {
  const insights = useQuery({
    queryKey: ["insights"],
    queryFn: () => getJson<Insights>("/api/v1/me/insights", "your insights"),
  });
  const data = insights.data;
  return (
    <main className="flex flex-col gap-5">
      <div>
        <h1 className="text-3xl font-bold">Insights</h1>
        <p className="text-ink-2">Your pull requests and the repos you worked in, from what FirstPR tracks.</p>
      </div>
      {insights.error ? <p className="text-warn">{insights.error.message}</p> : null}
      {insights.isPending ? <p className="text-ink-2">Loading</p> : null}
      {data ? (
        <>
          <dl className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-lg border border-line bg-surface p-4">
              <dt className="text-sm text-ink-2">Pull requests</dt>
              <dd className="text-3xl font-bold tabular-nums">{data.pulls}</dd>
            </div>
            <div className="rounded-lg border border-line bg-surface p-4">
              <dt className="text-sm text-ink-2">Merged</dt>
              <dd className="text-3xl font-bold tabular-nums">{data.merged}</dd>
            </div>
            <div className="rounded-lg border border-line bg-surface p-4">
              <dt className="text-sm text-ink-2">Median time to merge</dt>
              <dd className="text-3xl font-bold tabular-nums">
                {data.merge_days_median === null ? "-" : days(data.merge_days_median)}
              </dd>
              {data.merge_days_median === null ? (
                <dd className="text-xs text-ink-2">Not enough data: no merged pull requests yet.</dd>
              ) : null}
            </div>
          </dl>

          {data.pulls === 0 ? (
            <p className="text-ink-2">
              Nothing to chart yet.{" "}
              <Link href="/explore" className="underline">
                Find an issue
              </Link>{" "}
              and your first pull request shows up here.
            </p>
          ) : null}

          <ChartFrame
            id="months-title"
            title="Pull requests opened per month"
            summary={monthsSummary(data.months)}
            head={["Month", "Opened", "Merged"]}
            rows={data.months.map((m) => [monthLabel(m.month), m.opened, m.merged])}
          >
            <Columns
              rows={data.months.map((m) => ({
                label: monthLabel(m.month),
                value: m.opened,
                note: `${m.merged} merged`,
              }))}
              short={(row) => row.label.slice(0, 3)}
            />
          </ChartFrame>

          <div className="grid gap-5 lg:grid-cols-2">
            <ChartFrame
              id="languages-title"
              title="Repos you worked in, by language"
              summary={languagesSummary(data.languages)}
              head={["Language", "Repos"]}
              rows={data.languages.map((l) => [l.language, l.repos])}
            >
              <Bars rows={data.languages.map((l) => ({ label: l.language, value: l.repos }))} />
            </ChartFrame>
            <ChartFrame
              id="replies-title"
              title="How fast those repos reply"
              summary={repliesSummary(data.replies)}
              head={["Repo", "Median first reply", "Issues measured"]}
              rows={data.replies.map((r) => [r.repo, days(r.median_days), r.samples])}
            >
              <Bars
                rows={data.replies.map((r) => ({ label: r.repo, value: r.median_days }))}
                format={(v) => days(v)}
              />
            </ChartFrame>
          </div>
        </>
      ) : null}
    </main>
  );
}
