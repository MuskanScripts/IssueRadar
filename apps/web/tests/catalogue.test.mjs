// The Repositories page: views and the rotation line.
import assert from "node:assert/strict";
import { test } from "node:test";
import { showRepos, swapLine } from "../src/lib/catalogue.ts";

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

test("each view keeps the server's healthiest-first order", () => {
  assert.equal(showRepos(repos, "all", "").length, 5);
  assert.deepEqual(names(showRepos(repos, "new", "")), ["t/fresh"]);
  assert.deepEqual(names(showRepos(repos, "leaving", "")), ["t/low"]);
  assert.deepEqual(names(showRepos(repos, "kept", "")), ["t/kept"]);
  assert.equal(showRepos(repos, "trending", "").length, 4);
});

test("search matches the name or the language", () => {
  assert.deepEqual(names(showRepos(repos, "all", "rust")), ["p/pack"]);
  assert.deepEqual(names(showRepos(repos, "all", " T/LOW ")), ["t/low"]);
});

test("the swap line says whether repos are leaving yet", () => {
  const base = { repos, swaps_per_day: 2, new_days: 3, trending_cap: 50 };
  assert.match(swapLine({ ...base, trending_count: 12 }), /12 of 50.*nothing leaves/);
  assert.match(swapLine({ ...base, trending_count: 50 }), /2 new trending repos join and the 2 with the lowest health leave/);
});
