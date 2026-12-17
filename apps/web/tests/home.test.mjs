// The Home dashboard's words and numbers.
import assert from "node:assert/strict";
import { test } from "node:test";
import { ago, forDigest, levelProgress, radarPoints, recentFirst, sinceLine, skillAxes } from "../src/lib/home.ts";

const NOW = new Date("2026-12-17T12:00:00Z");

test("the line under the greeting says what is new since the last visit", () => {
  assert.equal(sinceLine(null, NOW, { issues: 3, updates: 0, xp: 0 }), "Welcome. Your picks for today are below.");
  assert.equal(
    sinceLine("2026-12-15T12:00:00Z", NOW, { issues: 3, updates: 1, xp: 100 }),
    "Since your last visit 2 days ago: 3 issues with new activity, 1 update for you, +100 XP.",
  );
  assert.equal(
    sinceLine("2026-12-17T09:00:00Z", NOW, { issues: 0, updates: 0, xp: 0 }),
    "Nothing new since your last visit 3 hours ago.",
  );
  assert.equal(ago("2026-12-17T11:59:50Z", NOW), "just now");
  assert.equal(ago("2026-12-17T11:59:00Z", NOW), "1 minute ago");
});

test("the XP bar fills toward the next level and is full at the top", () => {
  const level = { number: 2, name: "Contributor I", xp: 200, floor: 100, next_at: 300, next_name: "Contributor II" };
  assert.deepEqual(levelProgress(level), { percent: 50, toGo: 100 });
  assert.deepEqual(levelProgress({ ...level, xp: 5000, floor: 4000, next_at: null, next_name: null }), {
    percent: 100,
    toGo: 0,
  });
});

test("the mini radar shows the strongest skills, languages first on a tie", () => {
  const skills = [
    { kind: "frameworks", name: "django", level: "strong" },
    { kind: "languages", name: "python", level: "strong" },
    { kind: "languages", name: "go", level: "learning" },
    { kind: "domains", name: "web", level: "medium" },
  ];
  assert.deepEqual(skillAxes(skills, 3), [
    { name: "python", value: 3 },
    { name: "django", value: 3 },
    { name: "web", value: 2 },
  ]);
  // Axis 0 points straight up; a full value reaches the full radius.
  assert.deepEqual(radarPoints([3, 3, 3, 3], 50, 50, 40)[0], [50, 10]);
  assert.deepEqual(radarPoints([3, 3, 3, 3], 50, 50, 40)[1], [90, 50]);
});

test("recent pull requests are newest first, and the digest holds the last day", () => {
  const pulls = [
    { n: 1, opened_at: "2026-12-01T00:00:00Z" },
    { n: 2, opened_at: null },
    { n: 3, opened_at: "2026-12-10T00:00:00Z" },
    { n: 4, opened_at: "2026-12-05T00:00:00Z" },
  ];
  assert.deepEqual(recentFirst(pulls).map((p) => p.n), [3, 4, 1]);
  const notes = [
    { id: 1, created_at: "2026-12-17T08:00:00Z" },
    { id: 2, created_at: "2026-12-15T08:00:00Z" },
  ];
  assert.deepEqual(forDigest(notes, NOW).map((n) => n.id), [1]);
});
