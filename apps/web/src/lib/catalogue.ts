// The Repositories page's pure parts: which repos a view shows, and the swap line.

export type CatalogueRepo = {
  full_name: string;
  source: string;
  source_label: string;
  added_at: string;
  analysed: boolean;
  health: number | null;
  free_issues: number;
  language: string | null;
  stars: number | null;
  description?: string | null;
  new: boolean;
  leaving_next: boolean;
  rotates: boolean;
  keepers: number;
  kept_by_you: boolean;
};

export type Catalogue = {
  repos: CatalogueRepo[];
  trending_count: number;
  trending_cap: number;
  swaps_per_day: number;
  new_days: number;
};

export type View = "all" | "new" | "leaving" | "trending" | "kept";

export const VIEWS: Record<View, string> = {
  all: "All",
  new: "New",
  leaving: "Leaving next",
  trending: "Trending",
  kept: "Kept by you",
};

export type Sort = "health" | "stars" | "issues";
export const SORTS: Record<Sort, string> = { health: "Health", stars: "Stars", issues: "Open good issues" };

export type Browse = { view: View; query: string; language: string; minHealth: number; sort: Sort };
export const BROWSE: Browse = { view: "all", query: "", language: "", minHealth: 0, sort: "health" };

/** The languages to offer, most common first. */
export function languages(repos: CatalogueRepo[]): string[] {
  const counts = new Map<string, number>();
  for (const repo of repos) if (repo.language) counts.set(repo.language, (counts.get(repo.language) ?? 0) + 1);
  return [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([name]) => name);
}

/** The repos to show with these choices. Ties keep the healthiest first. */
export function showRepos(repos: CatalogueRepo[], browse: Partial<Browse> = {}): CatalogueRepo[] {
  const { view, query, language, minHealth, sort } = { ...BROWSE, ...browse };
  const q = query.trim().toLowerCase();
  const kept = repos.filter((repo) => {
    if (
      q &&
      !repo.full_name.toLowerCase().includes(q) &&
      !(repo.language ?? "").toLowerCase().includes(q) &&
      !(repo.description ?? "").toLowerCase().includes(q)
    )
      return false;
    if (language && repo.language !== language) return false;
    if (minHealth && (repo.health ?? -1) < minHealth) return false;
    if (view === "new") return repo.new;
    if (view === "leaving") return repo.leaving_next;
    if (view === "trending") return repo.rotates;
    if (view === "kept") return repo.kept_by_you;
    return true;
  });
  const health = (r: CatalogueRepo) => r.health ?? -1;
  const by: Record<Sort, (r: CatalogueRepo) => number> = {
    health,
    stars: (r) => r.stars ?? -1,
    issues: (r) => r.free_issues,
  };
  return kept
    .map((repo, i) => ({ repo, i }))
    .sort((a, b) => by[sort](b.repo) - by[sort](a.repo) || health(b.repo) - health(a.repo) || a.i - b.i)
    .map(({ repo }) => repo);
}

/** One line on how the trending slots rotate, for the top of the page. */
export function swapLine(data: Catalogue): string {
  const left = data.trending_cap - data.trending_count;
  if (left > 0)
    return `${data.trending_count} of ${data.trending_cap} trending slots are used. New trending repos join each day until they are full; nothing leaves before then.`;
  return `All ${data.trending_cap} trending slots are used, so each day ${data.swaps_per_day} new trending repos join and the ${data.swaps_per_day} with the lowest health leave.`;
}
