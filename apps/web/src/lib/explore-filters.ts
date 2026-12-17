// Explore's filters, kept in the URL so a link reproduces the view. The URL uses the
// same names as GET /api/v1/issues, so one function builds both.

export type Column = "title" | "repo" | "level" | "time" | "health" | "fit";
export type Sort = Column | "newest" | "shuffle";
export type Order = "asc" | "desc";
export type View = "list" | "table" | "radar";
export const VIEWS: [View, string][] = [
  ["list", "List"],
  ["table", "Table"],
  ["radar", "Radar"],
];

export type ExploreFilters = {
  q: string;
  level: string[];
  time: string[];
  kind: string[];
  language: string;
  skill: string;
  fresh: string;
  minHealth: number;
  quiet: boolean;
  noProposal: boolean;
  sort: Sort;
  // Empty: the column's usual direction.
  order: Order | "";
  seed: string;
  view: View;
};

export const LEVELS: [string, string][] = [
  ["beginner", "Beginner"],
  ["intermediate", "Intermediate"],
  ["pro", "Pro"],
];
export const TIMES: [string, string][] = [
  ["under_an_hour", "Under an hour"],
  ["half_a_day", "Half a day"],
  ["a_weekend", "A weekend"],
  ["a_week_or_more", "A week or more"],
];
export const KINDS: [string, string][] = [
  ["docs", "Docs"],
  ["tests", "Tests"],
  ["bug", "Bug"],
  ["feature", "Feature"],
  ["refactor", "Refactor"],
  ["ci", "CI"],
];
export const FRESH: [string, string][] = [
  ["7", "This week"],
  ["30", "This month"],
  ["90", "Last 3 months"],
];
const SORTS: Sort[] = ["fit", "newest", "shuffle", "title", "repo", "level", "time", "health"];
// These start with the highest first, as the API does; the rest start A to Z or easiest first.
const HIGH_FIRST = new Set<Sort>(["fit", "newest", "health"]);

export const NO_FILTERS: ExploreFilters = {
  q: "",
  level: [],
  time: [],
  kind: [],
  language: "",
  skill: "",
  fresh: "",
  minHealth: 0,
  quiet: false,
  noProposal: false,
  sort: "fit",
  order: "",
  seed: "",
  view: "list",
};

const known = (choices: [string, string][]) => new Set(choices.map(([key]) => key));
const pick = (params: URLSearchParams, name: string, choices: [string, string][]) => {
  const allowed = known(choices);
  return [...new Set(params.getAll(name))].filter((v) => allowed.has(v));
};

/** Reads the filters from a URL query. Unknown values are dropped, so an old link still opens. */
export function readFilters(params: URLSearchParams): ExploreFilters {
  const health = Number(params.get("min_health"));
  const sort = params.get("sort") as Sort;
  return {
    q: (params.get("q") ?? "").slice(0, 200),
    level: pick(params, "level", LEVELS),
    time: pick(params, "time", TIMES),
    kind: pick(params, "kind", KINDS),
    language: params.get("language") ?? "",
    skill: params.get("skill") ?? "",
    fresh: known(FRESH).has(params.get("fresh") ?? "") ? (params.get("fresh") as string) : "",
    minHealth: Number.isFinite(health) ? Math.max(0, Math.min(100, Math.round(health))) : 0,
    quiet: params.get("quiet") === "1",
    noProposal: params.get("no_proposal") === "1",
    sort: SORTS.includes(sort) ? sort : "fit",
    order: params.get("order") === "asc" || params.get("order") === "desc" ? (params.get("order") as Order) : "",
    seed: (params.get("seed") ?? "").slice(0, 40),
    view: VIEWS.some(([v]) => v === params.get("view")) ? (params.get("view") as View) : "list",
  };
}

/** The query for both the page URL and the API. Defaults are left out to keep links short. */
export function filterParams(f: ExploreFilters): URLSearchParams {
  const params = new URLSearchParams();
  if (f.q.trim()) params.set("q", f.q.trim());
  for (const name of ["level", "time", "kind"] as const) {
    for (const value of f[name]) params.append(name, value);
  }
  if (f.language) params.set("language", f.language);
  if (f.skill) params.set("skill", f.skill);
  if (f.fresh) params.set("fresh", f.fresh);
  if (f.minHealth > 0) params.set("min_health", String(f.minHealth));
  if (f.quiet) params.set("quiet", "1");
  if (f.noProposal) params.set("no_proposal", "1");
  if (f.sort !== "fit") params.set("sort", f.sort);
  if (f.order && f.sort !== "shuffle" && f.order !== usualOrder(f.sort)) params.set("order", f.order);
  if (f.sort === "shuffle" && f.seed) params.set("seed", f.seed);
  if (f.view !== "list") params.set("view", f.view);
  return params;
}

/** The query for GET /api/v1/issues: the URL's, without what only the page uses. */
export function apiParams(f: ExploreFilters): URLSearchParams {
  const params = filterParams(f);
  params.delete("view");
  return params;
}

function usualOrder(sort: Sort): Order {
  return HIGH_FIRST.has(sort) ? "desc" : "asc";
}

/** Which way the list is sorted now, or null when shuffled. */
export function direction(f: ExploreFilters): Order | null {
  if (f.sort === "shuffle") return null;
  return f.order || usualOrder(f.sort);
}

/** A click on a column header: sort by it, or flip it if it is already the sort. */
export function sortBy(f: ExploreFilters, column: Column): ExploreFilters {
  if (f.sort !== column) return { ...f, sort: column, order: "" };
  return { ...f, order: direction(f) === "asc" ? "desc" : "asc" };
}

/** How many filters narrow the list (search and order not counted). */
export function activeCount(f: ExploreFilters): number {
  return (
    f.level.length +
    f.time.length +
    f.kind.length +
    [f.language, f.skill, f.fresh].filter(Boolean).length +
    (f.minHealth > 0 ? 1 : 0) +
    (f.quiet ? 1 : 0) +
    (f.noProposal ? 1 : 0)
  );
}

/** Adds the value to a chip group, or takes it out if it is there. */
export function toggle(list: string[], value: string): string[] {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}

/** The filters as a saved view keeps them: each address parameter and its values. */
export function toQuery(f: ExploreFilters): Record<string, string[]> {
  const query: Record<string, string[]> = {};
  for (const [key, value] of filterParams(f)) (query[key] ??= []).push(value);
  return query;
}

/** A saved view's query back into filters, through the same checks as a link. */
export function fromQuery(query: Record<string, string[]>): ExploreFilters {
  const params = new URLSearchParams();
  for (const [key, values] of Object.entries(query)) for (const value of values) params.append(key, value);
  return readFilters(params);
}

/** True when the page shows exactly what the saved view holds. */
export function isShowing(f: ExploreFilters, query: Record<string, string[]>): boolean {
  return filterParams(f).toString() === filterParams(fromQuery(query)).toString();
}
