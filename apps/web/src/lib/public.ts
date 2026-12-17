// Data for the public pages, fetched on the server and cached by Next.js.
import { serverApiUrl } from "./api";

export type PublicStats = {
  free_issues: number;
  repos: number;
  people: number;
  merged_this_week: number;
  merged_total: number;
};

export type PublicIssue = {
  repo: string;
  number: number;
  title: string;
  language: string | null;
  tier: "beginner" | "intermediate" | "pro";
  time_label: string;
  labels: string[];
  health: number | null;
  comments: number;
  updated_at: string | null;
  why_free: string | null;
};

export type IssuePreview = PublicIssue & {
  repo_description: string | null;
  availability: string;
  availability_label: string;
  url: string | null;
  checklist: string[];
  difficulty_reasons: string[];
  health_reasons: string[];
};

export type IssueList = { items: PublicIssue[] };

export type MergedItem = {
  repo: string;
  number: number;
  title: string;
  url: string | null;
  merged_at: string | null;
  handle: string | null;
};

export type Trending = {
  /** True for a visitor: each list is cut to the top 10, and `total` says how long it is. */
  preview: boolean;
  total: number;
  tab: string;
  issues: PublicIssue[];
  repos: { repo: string; description: string | null; language: string | null; free_issues: number; health: number | null }[];
  merged: MergedItem[];
};

export type TrendingRepo = {
  rank: number;
  repo: string;
  description: string | null;
  language: string | null;
  stars: number;
  stars_gained: number;
  forks_gained: number;
  score: number;
  help_wanted: number | null;
  commits_week: number | null;
  method: "growth" | "new";
  since: string;
  forks: number;
  good_first_issues: number | null;
  url: string | null;
  avatar_url: string | null;
  in_catalogue: boolean;
  // Entered the ranking in the last hourly run.
  new: boolean;
};

/** What the last hourly run changed in a window's ranking (all languages). */
export type RankChange = {
  entered: number;
  left: number;
  moved: number;
  first_run: boolean;
  nothing: boolean;
  computed_at: string;
  // Repos in the list before and after the run (0 from runs before this was kept).
  before: number;
  after: number;
};

/** How much each part counts in the Trending score: whole numbers, each its share of the total. */
export type TrendingWeights = { stars: number; forks: number; commits: number; good_issues: number };

export type TrendingRepos = {
  window: "day" | "week" | "month";
  language: string;
  weights: TrendingWeights;
  default_weights: TrendingWeights;
  /** True when the weights are not the defaults. */
  custom: boolean;
  /** False until the hourly run has stored the score's parts: the default order is shown. */
  weights_applied: boolean;
  /** With own weights: how many repos moved, or came into the list, against the default order. */
  versus_default: { moved: number; entered: number } | null;
  computed_at: string | null;
  change: RankChange | null;
  tracked: number;
  tracking_since: string | null;
  languages: string[];
  repos: TrendingRepo[];
  /** True for a visitor: only the top 10, with the default weights. */
  preview: boolean;
  /** How many repos the full list has. */
  total: number;
};

export type PublicProfile = {
  handle: string;
  name: string | null;
  avatar_url: string | null;
  xp: number;
  streak: number;
  best_streak: number;
  merged: number;
  repos: number;
  badges: string[];
  skills: string[];
  calendar: { day: string; minutes: number; green: boolean }[];
  merged_pulls: MergedItem[];
};

/** The site's own address, for links in metadata, the sitemap and preview images. */
export const siteUrl = () => (process.env.SITE_URL ?? "http://localhost:8080").replace(/\/$/, "");

/** A public API call from the server. Null when the API is down or says no, so a
 * page still renders (for example during `next build`, when no API runs). */
/** A public API read on the server. `revalidate` is how long Next.js may keep it, in
 * seconds; 0 means always ask the API (it keeps its own short Redis cache). */
export async function publicGet<T>(
  path: string,
  revalidate: number,
  headers?: Record<string, string>,
): Promise<T | null> {
  try {
    const caching: RequestInit = revalidate > 0 ? { next: { revalidate } } : { cache: "no-store" };
    const resp = await fetch(`${serverApiUrl()}/api/v1/public${path}`, { ...caching, headers });
    if (!resp.ok) return null;
    return (await resp.json()) as T;
  } catch {
    return null;
  }
}

export const levelLabel = { beginner: "Beginner", intermediate: "Intermediate", pro: "Pro" } as const;
