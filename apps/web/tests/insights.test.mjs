// /radar and /insights: chart geometry and the sentences that describe each chart.
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  chartAxes,
  days,
  languagesSummary,
  monthLabel,
  monthsSummary,
  polygon,
  radarSummary,
  repliesSummary,
} from "../src/lib/insights.ts";

test("the radar polygon puts axis 0 at the top and scales 0-100 to the radius", () => {
  const pts = polygon([100, 50, 0, 100], 100, 100, 80);
  assert.deepEqual(pts[0], [100, 20]);
  assert.deepEqual(pts[1], [140, 100]);
  assert.deepEqual(pts[2], [100, 100]);
  assert.deepEqual(polygon([150], 0, 0, 10)[0], [0, -10]); // capped at 100
});

test("only the strongest eight axes are drawn", () => {
  const axes = Array.from({ length: 10 }, (_, i) => ({ name: `s${i}`, score: 10 - i, then: 0, pulls: 1, merged: 0 }));
  assert.equal(chartAxes(axes).length, 8);
});

test("the radar summary names the strongest skill and the biggest growth", () => {
  const axes = [
    { name: "Python", score: 80, then: 70, pulls: 5, merged: 4 },
    { name: "Go", score: 40, then: 0, pulls: 2, merged: 2 },
  ];
  assert.equal(
    radarSummary(axes, 90),
    "2 skills; strongest is Python at 80 of 100; Go grew the most since 3 months ago (0 to 40).",
  );
  assert.match(radarSummary([], 90), /No pull requests yet/);
});

test("months, languages and reply times in words", () => {
  const months = [
    { month: "2026-10", opened: 1, merged: 0 },
    { month: "2026-11", opened: 4, merged: 2 },
    { month: "2026-12", opened: 0, merged: 1 },
  ];
  assert.equal(monthsSummary(months), "5 opened and 3 merged in 3 months; the busiest month was Nov 2026 with 4 opened.");
  assert.equal(monthLabel("2026-03", true), "Mar");
  assert.equal(languagesSummary([{ language: "Python", repos: 3 }, { language: "Go", repos: 1 }]), "4 repos in 2 languages; most are Python (3).");
  const replies = [
    { repo: "a/fast", median_days: 0.5, samples: 4 },
    { repo: "b/slow", median_days: 12, samples: 9 },
    { repo: "c/none", median_days: null, samples: 0 },
  ];
  assert.equal(repliesSummary(replies), "From 12 h (a/fast) to 12 days (b/slow) to a first reply.");
  assert.equal(days(null), "Not enough data");
  assert.equal(days(1), "1 day");
  assert.equal(days(1.5), "1.5 days");
});
