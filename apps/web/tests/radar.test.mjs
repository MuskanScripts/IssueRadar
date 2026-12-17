// The Explore radar: dots stay put, sit in their language's slice and level's ring,
// and the glow lines up with the beam.
import assert from "node:assert/strict";
import { test } from "node:test";
import { BANDS, CENTER, MAX_SLICES, SWEEP_SECONDS, glowDelay, layout, openedToday, slices } from "../src/lib/radar.ts";
import { readFilters, filterParams, apiParams } from "../src/lib/explore-filters.ts";

const LANGS = ["python", "typescript", "go", "rust", "java", "ruby", "c", "kotlin", "swift", "elixir"];
const TIERS = ["beginner", "intermediate", "pro"];
const NOW = new Date(2026, 11, 17, 15, 0);

function issues(n) {
  return Array.from({ length: n }, (_, i) => ({
    repo: `org${i % 37}/repo${i % 11}`,
    number: i + 1,
    language: LANGS[i % LANGS.length],
    tier: TIERS[i % 3],
    availability: i % 4 === 0 ? "likely_free" : "free",
    held_by_you: false,
    fit: (i * 7) % 101,
    opened_at: i % 50 === 0 ? new Date(2026, 11, 17, 9).toISOString() : "2026-11-01T10:00:00Z",
  }));
}

const key = (d) => `${d.issue.repo}#${d.issue.number}`;
const angleOf = (d) => (Math.atan2(d.x - CENTER, CENTER - d.y) + Math.PI * 2) % (Math.PI * 2);

test("the same issues land on the same spots, whatever order they come in", () => {
  const list = issues(300);
  const first = new Map(layout(list, NOW).dots.map((d) => [key(d), [d.x, d.y]]));
  const again = new Map(layout([...list].reverse(), NOW).dots.map((d) => [key(d), [d.x, d.y]]));
  assert.equal(first.size, 300);
  assert.deepEqual(again, first);
});

test("each dot sits in its level's ring and its language's slice", () => {
  const { dots, slices: parts } = layout(issues(300), NOW);
  assert.equal(parts.length, MAX_SLICES);
  for (const d of dots) {
    const [inner, outer] = BANDS[d.issue.tier];
    const radius = Math.hypot(d.x - CENTER, d.y - CENTER);
    assert.ok(radius >= inner && radius <= outer, `${key(d)} at ${radius} outside ${inner}-${outer}`);
    const slice = parts.find((s) => s.label === d.issue.language) ?? parts.find((s) => s.label === "other");
    const a = angleOf(d);
    assert.ok(a >= slice.start && a <= slice.end, `${key(d)} outside the ${slice.label} slice`);
  }
});

test("the busiest languages get slices and the rest share one", () => {
  const parts = slices(issues(300));
  assert.equal(parts.at(-1).label, "other");
  assert.ok(parts.length <= MAX_SLICES);
  assert.deepEqual(slices([]), []);
});

test("better fits are bigger, free issues are amber, issues opened today pulse", () => {
  const { dots } = layout(issues(300), NOW);
  const low = dots.find((d) => d.issue.fit === 0);
  const high = dots.find((d) => d.issue.fit === 100);
  assert.ok(high.r > low.r);
  assert.equal(dots.filter((d) => !d.free).length, 75);
  assert.equal(dots.filter((d) => d.today).length, 6);
  assert.equal(openedToday(null, NOW), false);
});

test("Tab goes round the circle, and each dot glows when the beam passes it", () => {
  const { dots } = layout(issues(300), NOW);
  for (let i = 1; i < dots.length; i++) assert.ok(dots[i].angle >= dots[i - 1].angle);
  assert.equal(glowDelay(0), -SWEEP_SECONDS);
  assert.equal(glowDelay(Math.PI), -SWEEP_SECONDS / 2);
});

test("most dots find a spot clear of the others", () => {
  const { dots } = layout(issues(300), NOW);
  let overlapping = 0;
  for (const a of dots) {
    if (dots.some((b) => b !== a && Math.hypot(a.x - b.x, a.y - b.y) < a.r + b.r)) overlapping++;
  }
  assert.ok(overlapping < 15, `${overlapping} of 300 overlap`);
});

test("the radar view stays in the page address but is not sent to the API", () => {
  const f = readFilters(new URLSearchParams("view=radar&level=pro"));
  assert.equal(f.view, "radar");
  assert.equal(filterParams(f).toString(), "level=pro&view=radar");
  assert.equal(apiParams(f).toString(), "level=pro");
  assert.equal(readFilters(new URLSearchParams("view=globe")).view, "list");
});
