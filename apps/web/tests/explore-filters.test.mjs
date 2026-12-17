// Explore keeps its filters in the URL: a link must reproduce the same view.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  NO_FILTERS,
  activeCount,
  apiParams,
  direction,
  filterParams,
  fromQuery,
  isShowing,
  readFilters,
  sortBy,
  toQuery,
  toggle,
} from "../src/lib/explore-filters.ts";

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
    order: "",
    seed: "abc",
    view: "table",
  };
  const query = filterParams(f).toString();
  assert.equal(
    query,
    "q=parser&level=beginner&level=pro&time=half_a_day&kind=docs&kind=ci&language=Python" +
      "&fresh=30&min_health=60&quiet=1&no_proposal=1&sort=shuffle&seed=abc&view=table",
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

test("a header click sorts by that column, and a second click flips it", () => {
  const byTitle = sortBy(NO_FILTERS, "title");
  assert.equal(direction(byTitle), "asc");
  assert.equal(filterParams(byTitle).toString(), "sort=title");
  const flipped = sortBy(byTitle, "title");
  assert.equal(direction(flipped), "desc");
  assert.equal(filterParams(flipped).toString(), "sort=title&order=desc");
  assert.equal(direction(sortBy(flipped, "title")), "asc");
  // Health and fit start highest first; another column starts fresh.
  assert.equal(direction(sortBy(flipped, "health")), "desc");
  assert.equal(direction(sortBy(NO_FILTERS, "fit")), "asc"); // fit is already the sort: flip
  assert.deepEqual(readFilters(new URLSearchParams("sort=title&order=desc")), flipped);
});

test("the table view stays in the page address but is not sent to the API", () => {
  const f = { ...NO_FILTERS, view: "table", level: ["pro"] };
  assert.equal(filterParams(f).toString(), "level=pro&view=table");
  assert.equal(apiParams(f).toString(), "level=pro");
});

test("a saved view keeps the filters and opens them again unchanged", () => {
  const f = { ...NO_FILTERS, level: ["beginner", "pro"], kind: ["docs"], minHealth: 50, view: "table" };
  const query = toQuery(f);
  assert.deepEqual(query, { level: ["beginner", "pro"], kind: ["docs"], min_health: ["50"], view: ["table"] });
  assert.deepEqual(fromQuery(query), f);
  assert.ok(isShowing(f, query));
  assert.ok(!isShowing({ ...f, quiet: true }, query));
  assert.deepEqual(toQuery(NO_FILTERS), {});
});
