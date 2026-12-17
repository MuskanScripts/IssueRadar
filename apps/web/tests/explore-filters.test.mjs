// Explore keeps its filters in the URL: a link must reproduce the same view.
import assert from "node:assert/strict";
import { test } from "node:test";
import { NO_FILTERS, activeCount, filterParams, readFilters, toggle } from "../src/lib/explore-filters.ts";

test("no filters make an empty query", () => {
  assert.equal(filterParams(NO_FILTERS).toString(), "");
  assert.deepEqual(readFilters(new URLSearchParams("")), NO_FILTERS);
});

test("every filter survives a trip through the URL", () => {
  const f = {
    ...NO_FILTERS,
    q: "parser",
    level: ["beginner", "pro"],
    time: ["half_a_day"],
    kind: ["docs", "ci"],
    language: "Python",
    fresh: "30",
    minHealth: 60,
    quiet: true,
    noProposal: true,
    sort: "shuffle",
    seed: "abc",
  };
  const query = filterParams(f).toString();
  assert.equal(
    query,
    "q=parser&level=beginner&level=pro&time=half_a_day&kind=docs&kind=ci&language=Python" +
      "&fresh=30&min_health=60&quiet=1&no_proposal=1&sort=shuffle&seed=abc",
  );
  assert.deepEqual(readFilters(new URLSearchParams(query)), f);
  assert.equal(activeCount(f), 10);
});

test("unknown or out-of-range values from an old link are dropped", () => {
  const f = readFilters(new URLSearchParams("level=wizard&level=pro&kind=chores&min_health=500&sort=random&fresh=2"));
  assert.deepEqual(f.level, ["pro"]);
  assert.deepEqual(f.kind, []);
  assert.equal(f.minHealth, 100);
  assert.equal(f.sort, "fit");
  assert.equal(f.fresh, "");
});

test("a chip toggles in and out of its group", () => {
  assert.deepEqual(toggle(["docs"], "ci"), ["docs", "ci"]);
  assert.deepEqual(toggle(["docs", "ci"], "docs"), ["ci"]);
});
