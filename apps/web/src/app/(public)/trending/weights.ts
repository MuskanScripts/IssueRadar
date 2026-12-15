// Own Trending weights live in the URL (?stars=&forks=&commits=&issues=), so a
// visitor's list can be shared and reloaded. Only weights that differ from the
// default are written.
import type { TrendingWeights } from "@/lib/public";

/** URL parameter for each weight. */
export const WEIGHT_PARAMS: Record<keyof TrendingWeights, string> = {
  stars: "stars",
  forks: "forks",
  commits: "commits",
  good_issues: "issues",
};

export const WEIGHT_ITEMS: { key: keyof TrendingWeights; label: string }[] = [
  { key: "stars", label: "Stars gained" },
  { key: "forks", label: "Forks gained" },
  { key: "commits", label: "Commits this week" },
  { key: "good_issues", label: "Good first issues and help wanted" },
];

/** The weights asked for in a URL, as API parameters ("" when none). */
export function weightQuery(params: Record<string, string | undefined>): string {
  const out = new URLSearchParams();
  for (const name of Object.values(WEIGHT_PARAMS)) {
    const raw = params[name];
    if (raw === undefined || !/^\d{1,3}$/.test(raw)) continue;
    out.set(name, String(Math.min(100, Number(raw))));
  }
  return out.toString();
}

/** Adds the weights that differ from the defaults to a set of URL parameters. */
export function setWeights(params: URLSearchParams, weights: TrendingWeights, defaults: TrendingWeights) {
  for (const [key, name] of Object.entries(WEIGHT_PARAMS) as [keyof TrendingWeights, string][]) {
    params.delete(name);
    if (weights[key] !== defaults[key]) params.set(name, String(weights[key]));
  }
}

export const sameWeights = (a: TrendingWeights, b: TrendingWeights) =>
  WEIGHT_ITEMS.every(({ key }) => a[key] === b[key]);
