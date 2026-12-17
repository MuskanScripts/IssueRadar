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
    counts: `Before: ${plural(diff.before, nouns.one, nouns.many)} → After: ${diff.after}`,
    details,
  };
}
