// Repo pages: the commits chart's numbers and words, the health bar text, and the
// repos a user has contributed to.

export type RepoPage = {
  full_name: string;
  description: string | null;
  html_url: string;
  language: string | null;
  stars: number | null;
  forks: number | null;
  archived: boolean;
  in_catalogue: boolean;
  source_label: string | null;
  followed_by_you: boolean;
  health: number | null;
  parts: { key: string; label: string; value: number | null; detail: string }[];
  enough_data: boolean;
  health_reasons: string[];
  tests: { found: boolean; commands: string[]; source: string | null };
  contributing_url: string | null;
  weekly_commits: number[] | null;
  synced_at: string | null;
  issues: import("./api").Issue[];
  open_issues: number;
};

/** "12 weeks ago" ... "this week", oldest first, one per count. */
export function weekLabels(count: number): string[] {
  return Array.from({ length: count }, (_, i) => {
    const ago = count - 1 - i;
    return ago === 0 ? "This week" : ago === 1 ? "Last week" : `${ago} weeks ago`;
  });
}

/** What the commits chart shows, in one sentence for screen readers and everyone. */
export function commitSummary(weekly: number[]): string {
  if (!weekly.length) return "No commit counts yet.";
  const total = weekly.reduce((a, b) => a + b, 0);
  if (total === 0) return `No commits in the last ${weekly.length} weeks.`;
  const labels = weekLabels(weekly.length);
  const most = Math.max(...weekly);
  const busiest = labels[weekly.indexOf(most)].toLowerCase();
  const quiet = weekly.filter((c) => c === 0).length;
  const half = Math.floor(weekly.length / 2);
  const before = weekly.slice(0, half).reduce((a, b) => a + b, 0);
  const after = weekly.slice(half).reduce((a, b) => a + b, 0);
  const trend =
    after > before * 1.25 ? "busier lately" : after < before * 0.75 ? "quieter lately" : "steady";
  return (
    `${total} commits in ${weekly.length} weeks, about ${Math.round(total / weekly.length)} a week; ` +
    `the busiest was ${busiest} with ${most}` +
    `${quiet ? `; ${quiet} ${quiet === 1 ? "week" : "weeks"} with none` : ""}; ${trend}.`
  );
}

/** Bar heights from 0 to 1 against the busiest week (a small floor keeps 1 visible). */
export function barHeights(weekly: number[]): number[] {
  const most = Math.max(0, ...weekly);
  return weekly.map((c) => (most === 0 || c === 0 ? 0 : Math.max(c / most, 0.04)));
}

export type Contributed = { repo: string; pulls: number; merged: number; open: number; last: string | null };

const CLOSED = new Set(["merged", "closed_unmerged"]);

/** The repos a user opened pull requests in, the most recent first. */
export function contributedRepos(
  pulls: { repo: string; status: string; opened_at: string | null }[],
): Contributed[] {
  const by = new Map<string, Contributed>();
  for (const pull of pulls) {
    const key = pull.repo.toLowerCase();
    const row = by.get(key) ?? { repo: pull.repo, pulls: 0, merged: 0, open: 0, last: null };
    row.pulls += 1;
    if (pull.status === "merged") row.merged += 1;
    if (!CLOSED.has(pull.status)) row.open += 1;
    if (pull.opened_at && (!row.last || pull.opened_at > row.last)) row.last = pull.opened_at;
    by.set(key, row);
  }
  return [...by.values()].sort((a, b) => (b.last ?? "").localeCompare(a.last ?? "") || a.repo.localeCompare(b.repo));
}
