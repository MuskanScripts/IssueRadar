// Repo pages: the commits chart in words, bar heights, and contributed repos.
import assert from "node:assert/strict";
import { test } from "node:test";
import { barHeights, commitSummary, contributedRepos, weekLabels } from "../src/lib/repo-page.ts";

test("weeks are labelled oldest first", () => {
  const labels = weekLabels(12);
  assert.equal(labels[0], "11 weeks ago");
  assert.deepEqual(labels.slice(-2), ["Last week", "This week"]);
});

test("the summary says the total, the busiest week, quiet weeks and the trend", () => {
  const weekly = [1, 1, 1, 1, 1, 1, 0, 4, 5, 6, 9, 3];
  assert.equal(
    commitSummary(weekly),
    "33 commits in 12 weeks, about 3 a week; the busiest was last week with 9; 1 week with none; busier lately.",
  );
  assert.equal(commitSummary(new Array(12).fill(0)), "No commits in the last 12 weeks.");
  assert.match(commitSummary([5, 5, 5, 5]), /steady\.$/);
});

test("bar heights scale to the busiest week and keep small weeks visible", () => {
  assert.deepEqual(barHeights([0, 50, 100, 1]), [0, 0.5, 1, 0.04]);
  assert.deepEqual(barHeights([0, 0]), [0, 0]);
});

test("contributed repos count pull requests, merged and open ones", () => {
  const rows = contributedRepos([
    { repo: "a/one", status: "merged", opened_at: "2026-10-01T00:00:00Z" },
    { repo: "A/One", status: "waiting_for_review", opened_at: "2026-12-01T00:00:00Z" },
    { repo: "b/two", status: "closed_unmerged", opened_at: "2026-11-01T00:00:00Z" },
  ]);
  assert.deepEqual(rows, [
    { repo: "a/one", pulls: 2, merged: 1, open: 1, last: "2026-12-01T00:00:00Z" },
    { repo: "b/two", pulls: 1, merged: 0, open: 0, last: "2026-11-01T00:00:00Z" },
  ]);
});
