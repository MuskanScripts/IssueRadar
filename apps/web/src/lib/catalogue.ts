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

/** The repos one view shows, in the order the server gave (healthiest first). */
export function showRepos(repos: CatalogueRepo[], view: View, query: string): CatalogueRepo[] {
  const q = query.trim().toLowerCase();
  return repos.filter((repo) => {
    if (q && !repo.full_name.toLowerCase().includes(q) && !(repo.language ?? "").toLowerCase().includes(q))
      return false;
    if (view === "new") return repo.new;
    if (view === "leaving") return repo.leaving_next;
    if (view === "trending") return repo.rotates;
    if (view === "kept") return repo.kept_by_you;
    return true;
  });
}

/** One line on how the trending slots rotate, for the top of the page. */
export function swapLine(data: Catalogue): string {
  const left = data.trending_cap - data.trending_count;
  if (left > 0)
    return `${data.trending_count} of ${data.trending_cap} trending slots are used. New trending repos join each day until they are full; nothing leaves before then.`;
  return `All ${data.trending_cap} trending slots are used, so each day ${data.swaps_per_day} new trending repos join and the ${data.swaps_per_day} with the lowest health leave.`;
}
