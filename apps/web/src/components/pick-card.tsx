"use client";

// One of the day's three picks on Home: slot name, repo, title, labels, time, one
// reason and a button.

import Link from "next/link";
import { FitBadge, StateBadge } from "@/components/issue-bits";
import { timeLeft } from "@/components/use-now";
import { issuePath, logEvent, type DailyPick } from "@/lib/api";

export function PickCard({
  daily,
  now,
  onAnother,
  finding,
  error,
}: {
  daily: DailyPick;
  now: number;
  onAnother: () => void;
  finding: boolean;
  error: string | null;
}) {
  const { pick, slot, slot_label: label } = daily;
  const heading = `pick-${slot}`;
  if (!pick) {
    return (
      <section aria-labelledby={heading} className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-5">
        <h3 id={heading} className="text-sm font-semibold uppercase tracking-wide text-ink-2">
          {label}
        </h3>
        <p className="text-ink-2">{daily.empty_reason}</p>
        <Link href="/explore" className="font-semibold text-accent underline">
          Browse issues in Explore
        </Link>
      </section>
    );
  }
  return (
    <section
      aria-labelledby={heading}
      className="flex flex-col gap-3 rounded-lg border border-accent/40 bg-surface p-5"
    >
      <div className="flex flex-wrap items-center gap-2">
        <h3 id={heading} className="text-sm font-semibold uppercase tracking-wide text-accent">
          {label}
        </h3>
        <StateBadge issue={pick} />
        <FitBadge fit={pick.fit} />
      </div>
      <div>
        <p className="font-mono text-sm text-ink-2">
          {pick.repo} #{pick.number}
        </p>
        <p className="text-lg font-bold">
          <Link
            href={issuePath(pick)}
            onClick={() => logEvent(pick, "daily", "opened")}
            className="hover:underline"
          >
            {pick.title}
          </Link>
        </p>
        {daily.held_until ? (
          <p className="text-sm text-ink-2" title="Nobody else gets this issue until then">
            Held for you for {timeLeft(daily.held_until, now)}
          </p>
        ) : null}
      </div>
      <div className="flex flex-wrap gap-1.5 text-xs">
        <span className="rounded-full bg-accent/10 px-2 py-0.5 font-semibold text-accent">{pick.time_label}</span>
        {pick.labels.slice(0, 3).map((name) => (
          <span key={name} className="rounded-full border border-line px-2 py-0.5 text-ink-2">
            {name}
          </span>
        ))}
      </div>
      {/* The first reason says why it is in this slot; the next says why it fits you. */}
      <p className="text-sm text-ink-2">
        <span className="sr-only">Why we picked this: </span>
        {pick.why[1] ?? pick.why[0]}
      </p>
      <div className="mt-auto flex flex-wrap items-center gap-2">
        {daily.started ? (
          <Link href="/workspaces" className="rounded-md border border-line px-3 py-2 text-sm font-semibold">
            You started this. Go to My work
          </Link>
        ) : (
          <Link
            href={issuePath(pick)}
            onClick={() => logEvent(pick, "daily", "opened")}
            className="rounded-md bg-accent px-3 py-2 text-sm font-semibold text-accent-ink hover:opacity-90"
          >
            Open the issue
          </Link>
        )}
        <button
          type="button"
          onClick={onAnother}
          disabled={finding || daily.swaps_left === 0 || daily.started}
          aria-label={`Show me another ${label.toLowerCase()}`}
          className="rounded-md border border-line px-3 py-2 text-sm font-semibold disabled:opacity-50"
        >
          {finding ? "Finding another" : "Show me another"}
        </button>
        <span className="text-xs text-ink-2">
          {daily.started
            ? "Started picks stay yours until you stop."
            : daily.swaps_left === 0
              ? "No more swaps for this one today."
              : `${daily.swaps_left} swap${daily.swaps_left === 1 ? "" : "s"} left`}
        </span>
      </div>
      {error ? <p className="text-sm text-warn">{error}</p> : null}
    </section>
  );
}
