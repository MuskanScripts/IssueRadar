// The Repositories page: views and the rotation line.
import assert from "node:assert/strict";
import { test } from "node:test";
import { languages, showRepos, swapLine } from "../src/lib/catalogue.ts";

const repo = (full_name, extra = {}) => ({
  full_name,
  source: "trending",
  source_label: "Trending",
  added_at: "2026-12-01T00:00:00Z",
  analysed: true,
  health: 50,
  free_issues: 3,
  language: "Python",
  stars: 10,
  new: false,
  leaving_next: false,
  rotates: true,
  keepers: 0,
  kept_by_you: false,
  ...extra,
});

const repos = [
  repo("a/high", { health: 90 }),
  repo("p/pack", { rotates: false, source: "pack", language: "Rust" }),
  repo("t/fresh", { new: true }),
  repo("t/low", { leaving_next: true, health: 10 }),
  repo("t/kept", { kept_by_you: true, keepers: 1 }),
];
const names = (list) => list.map((r) => r.full_name);

test("each view picks its repos", () => {
  assert.equal(showRepos(repos).length, 5);
  assert.deepEqual(names(showRepos(repos, { view: "new" })), ["t/fresh"]);
  assert.deepEqual(names(showRepos(repos, { view: "leaving" })), ["t/low"]);
  assert.deepEqual(names(showRepos(repos, { view: "kept" })), ["t/kept"]);
  assert.equal(showRepos(repos, { view: "trending" }).length, 4);
});

test("search matches the name, language or description", () => {
  assert.deepEqual(names(showRepos(repos, { query: "rust" })), ["p/pack"]);
  assert.deepEqual(names(showRepos(repos, { query: " T/LOW " })), ["t/low"]);
  const described = [repo("d/one", { description: "A web framework" }), ...repos];
  assert.deepEqual(names(showRepos(described, { query: "framework" })), ["d/one"]);
});

test("language, minimum health and sorting", () => {
  assert.deepEqual(languages(repos), ["Python", "Rust"]);
  assert.deepEqual(names(showRepos(repos, { language: "Rust" })), ["p/pack"]);
  assert.deepEqual(names(showRepos(repos, { minHealth: 75 })), ["a/high"]);
  assert.equal(names(showRepos(repos))[0], "a/high");
  assert.equal(names(showRepos(repos)).at(-1), "t/low");
  const starry = [repo("s/star", { stars: 9000, health: 20 }), ...repos];
  assert.equal(names(showRepos(starry, { sort: "stars" }))[0], "s/star");
  const busy = [repo("i/many", { free_issues: 40, health: 30 }), ...repos];
  assert.equal(names(showRepos(busy, { sort: "issues" }))[0], "i/many");
});

test("the swap line says whether repos are leaving yet", () => {
  const base = { repos, swaps_per_day: 2, new_days: 3, trending_cap: 50 };
  assert.match(swapLine({ ...base, trending_count: 12 }), /12 of 50.*nothing leaves/);
  assert.match(swapLine({ ...base, trending_count: 50 }), /2 new trending repos join and the 2 with the lowest health leave/);
});
