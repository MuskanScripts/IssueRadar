// Explore's filters, kept in the URL so a link reproduces the view. The URL uses the
// same names as GET /api/v1/issues, so one function builds both.

export type Sort = "fit" | "newest" | "shuffle";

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
  seed: string;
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
const SORTS: Sort[] = ["fit", "newest", "shuffle"];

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
  seed: "",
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
    seed: (params.get("seed") ?? "").slice(0, 40),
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
  if (f.sort === "shuffle" && f.seed) params.set("seed", f.seed);
  return params;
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
