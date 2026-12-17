// The words of a "what changed" note. Plain functions, so server-rendered pages
// (Trending) and client pages use the same ones; the note itself is components/result-note.
import type { Diff } from "@/lib/api";

/** "10:42" in the reader's own time. */
export function clock(iso: string | Date) {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

export type NoteContent = {
  title: string;
  // "Before: 12 issues → After: 13"; left out when there is nothing to count.
  counts?: string;
  // At most three lines: added, removed, changed.
  details?: string[];
};

/** Words for one kind of list, used to turn a diff into a note. */
export type Nouns = {
  one: string;
  many: string;
  added: string; // "new"
  removed: string; // "closed or claimed"
  changed: string; // "with new activity"
};

/** Turns a diff into a note: "Checked GitHub at 10:42 · 3 changes", counts and details. */
export function diffNote(diff: Diff, action: string, at: string | Date, nouns: Nouns): NoteContent {
  const total = diff.added_count + diff.removed_count + diff.changed_count;
  const unchanged = Math.max(0, diff.before - diff.removed_count - diff.changed_count);
  const details = [
    diff.added_count ? `${plural(diff.added_count, nouns.one, nouns.many)} ${nouns.added}` : null,
    diff.removed_count
      ? `${plural(diff.removed_count, nouns.one, nouns.many)} ${nouns.removed}`
      : null,
    diff.changed_count
      ? `${plural(diff.changed_count, nouns.one, nouns.many)} ${nouns.changed}`
      : null,
  ].filter((line): line is string => line !== null);
  return {
    title: `${action} at ${clock(at)} · ${diff.nothing ? "nothing changed" : plural(total, "change", "changes")}`,
    counts: `Before: ${plural(diff.before, nouns.one, nouns.many)} → After: ${diff.after} · ${unchanged} unchanged`,
    details,
  };
}

/** "Shuffled at 10:42 · 18 of 20 moved": how many of the issues on screen changed place. */
export function shuffleNote(before: string[], after: string[], total: number | undefined): NoteContent {
  const shown = Math.min(before.length, after.length);
  const moved = before.slice(0, shown).filter((key, i) => after[i] !== key).length;
  return {
    title: `Shuffled at ${clock(new Date())} · ${moved} of ${shown} moved`,
    counts: total === undefined ? undefined : `Before: ${plural(total, "issue", "issues")} → After: ${total}`,
    details: ["Same issues, in a random order. Pick an order or click a column to sort again."],
  };
}
