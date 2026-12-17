"use client";

import { useSyncExternalStore } from "react";
import type { NoteContent } from "@/lib/notes";

/** The one way every refresh, check and save says what happened. Read out by screen readers. */
export function ResultNote({
  note,
  children,
}: {
  note: NoteContent | null;
  children?: React.ReactNode;
}) {
  return (
    // Always in the page, so screen readers announce the note when it fills in.
    <div role="status" aria-live="polite" className={note ? "" : "sr-only"}>
      {note ? (
        <div className="flex flex-wrap items-start justify-between gap-3 rounded-md border border-accent/40 bg-surface p-3 text-sm">
          <div className="flex flex-col gap-0.5">
            <p className="font-semibold">{note.title}</p>
            {note.counts ? <p className="text-ink-2">{note.counts}</p> : null}
            {note.details?.length ? (
              <ul className="text-ink-2">
                {note.details.slice(0, 3).map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            ) : null}
          </div>
          {children}
        </div>
      ) : null}
    </div>
  );
}

export function NewTag() {
  return (
    <span className="rounded-full border border-accent px-2 py-0.5 text-xs font-semibold text-accent">
      New
    </span>
  );
}

/** A repo that joined the catalogue in the last few days; filled, unlike a new issue's tag. */
export function NewRepoTag() {
  return (
    <span className="rounded-full bg-accent px-2 py-0.5 text-xs font-semibold text-accent-ink">
      New repo
    </span>
  );
}

// ------------------------------------------------------------ "New" until the next refresh

const EVENT = "firstpr-new-keys";
const storageKey = (scope: string) => `firstpr-new:${scope}`;
const EMPTY: string[] = [];
const cache = new Map<string, { raw: string | null; keys: string[] }>();

function read(scope: string): string[] {
  let raw: string | null;
  try {
    raw = localStorage.getItem(storageKey(scope));
  } catch {
    return EMPTY;
  }
  // The same array for the same stored text, so React sees no change between reads.
  const hit = cache.get(scope);
  if (hit && hit.raw === raw) return hit.keys;
  const keys = raw ? (JSON.parse(raw) as string[]) : EMPTY;
  cache.set(scope, { raw, keys });
  return keys;
}

/** Replaces the "New" items of one list, for example when a refresh lands. */
export function setNewKeys(scope: string, keys: string[]) {
  write(scope, keys);
}

function write(scope: string, keys: string[]) {
  try {
    if (keys.length) localStorage.setItem(storageKey(scope), JSON.stringify(keys));
    else localStorage.removeItem(storageKey(scope));
  } catch {
    // Private browsing: the tags just do not survive a reload.
  }
  window.dispatchEvent(new Event(EVENT));
}

function subscribe(onChange: () => void) {
  window.addEventListener(EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}

/** Items that came in with the last refresh, kept in this browser until the next one. */
export function useNewKeys(scope: string) {
  const keys = useSyncExternalStore(subscribe, () => read(scope), () => EMPTY);
  return {
    keys: new Set(keys),
    set: (next: string[]) => write(scope, next),
    clear: () => write(scope, []),
  };
}
