// /radar and /insights: shapes and words for the charts. Every chart also has a table.

import type { Issue } from "./api";

export type Axis = { name: string; score: number; then: number; pulls: number; merged: number };

export type RadarData = {
  by_language: Axis[];
  by_kind: Axis[];
  pulls: number;
  then_days: number;
  merged_points: number;
  open_points: number;
  grow: { skill: string; why: string; issue: Issue }[];
};

export type Insights = {
  months: { month: string; opened: number; merged: number }[];
  pulls: number;
  merged: number;
  merge_days_median: number | null;
  languages: { language: string; repos: number }[];
  replies: { repo: string; median_days: number | null; samples: number }[];
};

export const MAX_AXES = 8;

/** The axes to draw: the strongest MAX_AXES, in a stable order. */
export function chartAxes(axes: Axis[]): Axis[] {
  return axes.slice(0, MAX_AXES);
}

/** Polygon points for scores 0-100: axis i at angle 2πi/n from the top. */
export function polygon(values: number[], cx: number, cy: number, r: number): [number, number][] {
  const n = values.length;
  return values.map((v, i) => {
    const angle = (Math.PI * 2 * i) / n;
    const len = (Math.max(0, Math.min(100, v)) / 100) * r;
    return [Number((cx + len * Math.sin(angle)).toFixed(2)), Number((cy - len * Math.cos(angle)).toFixed(2))];
  });
}

/** One sentence on the radar, for screen readers and as the chart's caption. */
export function radarSummary(axes: Axis[], thenDays: number): string {
  if (!axes.length) return "No pull requests yet, so there are no skills to show.";
  const top = axes[0];
  const grew = axes.filter((a) => a.score > a.then).sort((a, b) => b.score - b.then - (a.score - a.then));
  const months = Math.round(thenDays / 30);
  const growth = grew.length
    ? `${grew[0].name} grew the most since ${months} months ago (${grew[0].then} to ${grew[0].score})`
    : `nothing changed since ${months} months ago`;
  return `${axes.length} ${axes.length === 1 ? "skill" : "skills"}; strongest is ${top.name} at ${top.score} of 100; ${growth}.`;
}

const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-03" as "Mar 2026" (or "Mar" when short). */
export function monthLabel(key: string, short = false): string {
  const [year, month] = key.split("-").map(Number);
  const name = MONTH_NAMES[(month || 1) - 1];
  return short ? name : `${name} ${year}`;
}

export function monthsSummary(months: Insights["months"]): string {
  const opened = months.reduce((a, m) => a + m.opened, 0);
  const merged = months.reduce((a, m) => a + m.merged, 0);
  if (!opened && !merged) return `No pull requests in the last ${months.length} months.`;
  const best = months.reduce((a, m) => (m.opened > a.opened ? m : a), months[0]);
  return `${opened} opened and ${merged} merged in ${months.length} months; the busiest month was ${monthLabel(best.month)} with ${best.opened} opened.`;
}

export function languagesSummary(rows: Insights["languages"]): string {
  if (!rows.length) return "No repos yet.";
  const total = rows.reduce((a, r) => a + r.repos, 0);
  return `${total} ${total === 1 ? "repo" : "repos"} in ${rows.length} ${rows.length === 1 ? "language" : "languages"}; most are ${rows[0].language} (${rows[0].repos}).`;
}

export function repliesSummary(rows: Insights["replies"]): string {
  const known = rows.filter((r) => r.median_days !== null);
  if (!known.length) return "Not enough data yet on how fast these repos reply.";
  const fastest = known[0];
  const slowest = known[known.length - 1];
  return known.length === 1
    ? `${fastest.repo} replies in about ${days(fastest.median_days)}.`
    : `From ${days(fastest.median_days)} (${fastest.repo}) to ${days(slowest.median_days)} (${slowest.repo}) to a first reply.`;
}

export function days(value: number | null): string {
  if (value === null) return "Not enough data";
  if (value < 1) return `${Math.max(1, Math.round(value * 24))} h`;
  const n = value < 10 ? Number(value.toFixed(1)) : Math.round(value);
  return `${n} ${n === 1 ? "day" : "days"}`;
}
