"use client";

import Link from "next/link";
import { LevelDots, StateBadge } from "@/components/issue-bits";
import { NewRepoTag, NewTag } from "@/components/result-note";
import { issuePath, logEvent, type Issue } from "@/lib/api";
import { direction, type Column, type ExploreFilters } from "@/lib/explore-filters";

const COLUMNS: [Column, string][] = [
  ["title", "Issue"],
  ["repo", "Repository"],
  ["level", "Level"],
  ["time", "Time"],
  ["health", "Health"],
  ["fit", "Fit"],
];

export const keyOf = (issue: Issue) => `${issue.repo}#${issue.number}`;
export const rowId = (issue: Issue) => `issue-${issue.repo.replace("/", "-")}-${issue.number}`;

function Header({
  column,
  label,
  filters,
  onSort,
}: {
  column: Column;
  label: string;
  filters: ExploreFilters;
  onSort: (column: Column) => void;
}) {
  const sorted = filters.sort === column ? direction(filters) : null;
  return (
    <th
      scope="col"
      aria-sort={sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : "none"}
      className="border-b border-line px-3 py-2 text-left font-semibold"
    >
      <button
        type="button"
        onClick={() => onSort(column)}
        className="inline-flex min-h-8 items-center gap-1 whitespace-nowrap hover:underline"
      >
        {label}
        {/* The arrow is drawn, and aria-sort says the same to screen readers. */}
        <span aria-hidden="true" className={sorted ? "text-accent" : "text-transparent"}>
          {sorted === "asc" ? "▲" : "▼"}
        </span>
      </button>
    </th>
  );
}

export function ExploreTable({
  items,
  filters,
  onSort,
  selected,
  onSelect,
  fresh,
  actions,
}: {
  items: Issue[];
  filters: ExploreFilters;
  onSort: (column: Column) => void;
  selected: number;
  onSelect: (index: number) => void;
  fresh: Set<string>;
  actions: (issue: Issue) => React.ReactNode;
}) {
  return (
    // Wide tables scroll sideways on phones instead of squeezing the columns.
    <div className="overflow-x-auto rounded-lg border border-line bg-surface">
      <table className="w-full min-w-[46rem] border-collapse text-sm">
        <caption className="sr-only">
          Open issues. Column headers sort the table; press them again to flip the order.
        </caption>
        <thead>
          <tr>
            {COLUMNS.map(([column, label]) => (
              <Header key={column} column={column} label={label} filters={filters} onSort={onSort} />
            ))}
            <th scope="col" className="border-b border-line px-3 py-2 text-left font-semibold">
              <span className="sr-only">Actions</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((issue, index) => {
            const on = index === selected;
            return (
              <tr
                key={keyOf(issue)}
                id={rowId(issue)}
                aria-current={on ? "true" : undefined}
                onClick={() => onSelect(index)}
                className={`border-b border-line last:border-b-0 ${on ? "bg-bg outline-2 -outline-offset-2 outline-accent" : ""}`}
              >
                <td className="px-3 py-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Link
                      href={issuePath(issue)}
                      onClick={() => logEvent(issue, "explore", "opened")}
                      onFocus={() => onSelect(index)}
                      className="font-semibold hover:underline"
                    >
                      {issue.title}
                    </Link>
                    {fresh.has(keyOf(issue)) ? <NewTag /> : null}
                    {issue.held_by_you ? (
                      <span className="text-xs font-semibold text-accent">Your pick</span>
                    ) : null}
                  </div>
                  <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-ink-2">
                    <span className="font-mono">#{issue.number}</span>
                    <StateBadge issue={issue} />
                    {issue.discussion_first ? <span>Proposal first</span> : null}
                  </div>
                </td>
                <td className="px-3 py-2">
                  <span className="font-mono text-ink-2">{issue.repo}</span>
                  {issue.repo_new ? (
                    <span className="ml-2">
                      <NewRepoTag />
                    </span>
                  ) : null}
                </td>
                <td className="px-3 py-2">
                  <LevelDots level={issue.tier} />
                </td>
                <td className="whitespace-nowrap px-3 py-2">{issue.time_label}</td>
                <td className="px-3 py-2 tabular-nums">{issue.health ?? "-"}</td>
                <td className="px-3 py-2 tabular-nums">{issue.fit === null ? "-" : `${issue.fit}%`}</td>
                <td className="px-3 py-2">{actions(issue)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** The keys, shown under the list. */
export function KeyHelp() {
  const keys: [string, string][] = [
    ["j", "next"],
    ["k", "previous"],
    ["o", "open"],
    ["x", "dismiss"],
    ["s", "snooze a week"],
    ["/", "search"],
  ];
  return (
    <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-ink-2">
      <span className="font-semibold text-ink">Keys:</span>
      {keys.map(([key, text]) => (
        <span key={key}>
          <kbd className="rounded border border-line bg-surface px-1.5 font-mono text-ink">{key}</kbd> {text}
        </span>
      ))}
    </p>
  );
}
