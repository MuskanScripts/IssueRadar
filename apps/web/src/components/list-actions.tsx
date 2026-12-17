"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { timeAgo } from "@/components/issue-bits";
import { ResultNote, setNewKeys } from "@/components/result-note";
import { useNow } from "@/components/use-now";
import { getJson, sendJson, type Changes, type Issue, type RefreshState } from "@/lib/api";
import { clock, diffNote, shuffleNote, type NoteContent } from "@/lib/notes";

// Stop waiting for a refresh to land after this long; the sync keeps going.
const REFRESH_WAIT_MS = 3 * 60_000;

const ISSUE_NOUNS = {
  one: "issue",
  many: "issues",
  added: "new",
  removed: "closed or taken by someone",
  changed: "with new activity",
};

const keyOf = (issue: Issue) => `${issue.repo}#${issue.number}`;

/**
 * Refresh and Shuffle, above an issue list, with the notes that say what they did.
 * scope names the list for its "New" tags; queryKey is the list's query, reloaded on request.
 */
export function ListActions({
  scope,
  queryKey,
  items,
  total,
  onShuffle,
  shuffling,
  settled,
}: {
  scope: string;
  queryKey: string[];
  items: Issue[];
  total: number | undefined;
  onShuffle: () => void;
  // The list is in shuffled order now (a sort brings it back and ends the note).
  shuffling: boolean;
  // The list on screen is the one for the current order, not the previous one still showing.
  settled: boolean;
}) {
  const queryClient = useQueryClient();
  const now = useNow(10_000);
  const [since, setSince] = useState<string | null>(null);
  const [reused, setReused] = useState(false);
  // The issues on screen when Shuffle was pressed; the note compares the new order with them.
  const [shuffledFrom, setShuffledFrom] = useState<string[] | null>(null);

  const waiting = since !== null && now - new Date(since).getTime() < REFRESH_WAIT_MS;
  const refreshState = useQuery({
    queryKey: ["refresh-state"],
    queryFn: () => getJson<RefreshState>("/api/v1/me/refresh", "the refresh state"),
    refetchInterval: waiting ? 10_000 : 60_000,
  });
  const updated = refreshState.data?.data_updated_at ?? null;
  // A reused check is already in; otherwise wait until the data is newer than the press.
  const landed = since !== null && (reused || (updated !== null && new Date(updated) > new Date(since)));
  const changes = useQuery({
    queryKey: ["changes", since],
    queryFn: () => getJson<Changes>(`/api/v1/issues/changes?since=${encodeURIComponent(since ?? "")}`, "changes"),
    enabled: landed,
  });
  const refresh = useMutation({
    mutationFn: () => sendJson<RefreshState>("/api/v1/me/refresh", "refresh"),
    onSuccess: (state) => {
      queryClient.setQueryData(["refresh-state"], state);
      queryClient.removeQueries({ queryKey: ["changes"] });
      setSince(state.requested_at);
      setReused(state.reused);
      setShuffledFrom(null);
      // "New" lasts until the next refresh.
      setNewKeys(scope, []);
    },
  });
  const diff = landed ? (changes.data?.diff ?? null) : null;
  useEffect(() => {
    if (diff) setNewKeys(scope, diff.added);
  }, [diff, scope]);

  let note: NoteContent | null = null;
  if (landed && changes.data) {
    const at = changes.data.data_updated_at ?? new Date();
    // Without a snapshot (it expired), say what moved since the button was pressed.
    note = diff
      ? diffNote(diff, "Checked GitHub", at, ISSUE_NOUNS)
      : {
          title: `Checked GitHub at ${clock(at)}`,
          details: [
            `${changes.data.new_activity} with new activity`,
            `${changes.data.now_taken} taken by someone`,
          ],
        };
  }
  const shuffled =
    shuffledFrom && shuffling && settled ? shuffleNote(shuffledFrom, items.map(keyOf), total) : null;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => refresh.mutate()}
          disabled={refresh.isPending}
          className="min-h-10 rounded-md border border-line px-4 font-semibold disabled:opacity-50"
        >
          {refresh.isPending ? "Asking GitHub" : "Refresh"}
        </button>
        <button
          type="button"
          onClick={() => {
            setShuffledFrom(items.map(keyOf));
            setSince(null);
            onShuffle();
          }}
          disabled={!items.length}
          className="min-h-10 rounded-md border border-line px-4 font-semibold disabled:opacity-50"
        >
          Shuffle
        </button>
        <span className="text-sm text-ink-2">
          {updated ? `Checked GitHub ${timeAgo(updated)}.` : "Not checked yet."} Refresh checks again; a
          check from the last 2 minutes is reused.
        </span>
      </div>

      {refresh.error ? <p className="text-sm text-warn">{refresh.error.message}</p> : null}
      {since && !landed ? (
        <p role="status" className="rounded-md border border-line bg-surface p-3 text-sm">
          {waiting
            ? "Checking GitHub for changes. This page updates when it is done."
            : "The check is taking longer than usual. New activity shows up here as it arrives."}
        </p>
      ) : null}
      <ResultNote note={note ?? shuffled}>
        {note && !diff?.nothing ? (
          <button
            type="button"
            onClick={() => {
              setSince(null);
              queryClient.invalidateQueries({ queryKey });
            }}
            className="font-semibold text-accent underline"
          >
            Show the new list
          </button>
        ) : null}
      </ResultNote>
    </div>
  );
}
