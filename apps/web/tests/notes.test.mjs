// The words of the "what changed" note, for added, removed, changed and no change.
import assert from "node:assert/strict";
import { test } from "node:test";
import { diffNote, shuffleNote } from "../src/lib/notes.ts";

const NOUNS = { one: "issue", many: "issues", added: "new", removed: "closed", changed: "updated" };
const AT = new Date(2026, 11, 17, 10, 42);

function diff(added, removed, changed, before, after) {
  return {
    before,
    after,
    added: [],
    removed: [],
    changed: [],
    added_count: added,
    removed_count: removed,
    changed_count: changed,
    nothing: added + removed + changed === 0,
  };
}

test("added, removed and changed each get a line, and the title counts them", () => {
  const note = diffNote(diff(2, 1, 3, 12, 13), "Checked GitHub", AT, NOUNS);
  assert.match(note.title, /^Checked GitHub at .*10.42.* · 6 changes$/);
  assert.equal(note.counts, "Before: 12 issues → After: 13 · 8 unchanged");
  assert.deepEqual(note.details, ["2 issues new", "1 issue closed", "3 issues updated"]);
});

test("only the kinds that happened are listed", () => {
  const note = diffNote(diff(1, 0, 0, 4, 5), "Checked GitHub", AT, NOUNS);
  assert.match(note.title, /· 1 change$/);
  assert.deepEqual(note.details, ["1 issue new"]);
});

test("nothing changed says so", () => {
  const note = diffNote(diff(0, 0, 0, 7, 7), "Checked GitHub", AT, NOUNS);
  assert.match(note.title, /· nothing changed$/);
  assert.equal(note.counts, "Before: 7 issues → After: 7 · 7 unchanged");
  assert.deepEqual(note.details, []);
});

test("a shuffle says how many of the issues on screen changed place", () => {
  const note = shuffleNote(["a", "b", "c", "d"], ["b", "a", "c", "e"], 9);
  assert.match(note.title, /· 3 of 4 moved$/);
  assert.equal(note.counts, "Before: 9 issues → After: 9");
  // More loaded before than after: only the ones on screen count.
  assert.match(shuffleNote(["a", "b", "c"], ["a"], 3).title, /· 0 of 1 moved$/);
});
