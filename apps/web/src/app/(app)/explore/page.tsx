"use client";

import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { ExploreFilterBar } from "@/components/explore-filter-bar";
import { ExploreTable, KeyHelp, keyOf, rowId } from "@/components/explore-table";
import { IssueRow, timeAgo } from "@/components/issue-bits";
import { NewTag, ResultNote, setNewKeys, useNewKeys } from "@/components/result-note";
import { SavedViews } from "@/components/saved-views";
import { useNow } from "@/components/use-now";
import { apiParams, filterParams, readFilters, sortBy, type ExploreFilters } from "@/lib/explore-filters";
import { clock, diffNote, type NoteContent } from "@/lib/notes";
import {
  getJson,
  hideIssue,
  issuePath,
  logEvent,
  sendJson,
  unhideIssue,
  type Changes,
  type Hidden,
  type Issue,
  type IssuePage,
  type Options,
  type Profile,
  type RefreshState,
} from "@/lib/api";

// Stop waiting for a refresh to land after this long; the sync keeps going.
const REFRESH_WAIT_MS = 3 * 60_000;

const ISSUE_NOUNS = {
  one: "issue",
  many: "issues",
  added: "new",
  removed: "closed or claimed",
  changed: "with new activity",
};

function newSeed() {
  return Math.random().toString(36).slice(2, 10);
}

export default function ExplorePage() {
  // The filters come from the URL, which needs a Suspense boundary.
  return (
    <Suspense fallback={<p className="text-ink-2">Loading issues</p>}>
      <Explore />
    </Suspense>
  );
}

function Explore() {
  const queryClient = useQueryClient();
  const now = useNow(10_000);
  const router = useRouter();
  const pathname = usePathname();
  const query = useSearchParams();
  const filters = readFilters(new URLSearchParams(query.toString()));
  const setFilters = (next: ExploreFilters) => {
    const search = filterParams(next).toString();
    router.replace(search ? `${pathname}?${search}` : pathname, { scroll: false });
  };
  const [since, setSince] = useState<string | null>(null);

  const options = useQuery({
    queryKey: ["onboarding-options"],
    queryFn: () => getJson<Options>("/api/v1/onboarding/options", "the filters"),
    staleTime: Infinity,
  });
  const profile = useQuery({
    queryKey: ["profile"],
    queryFn: () => getJson<Profile>("/api/v1/me/profile", "your profile"),
  });

  const params = apiParams(filters);
  const issues = useInfiniteQuery({
    queryKey: ["issues", params.toString()],
    queryFn: ({ pageParam }) => {
      const page = new URLSearchParams(params);
      if (pageParam) page.set("cursor", pageParam);
      return getJson<IssuePage>(`/api/v1/issues?${page}`, "issues");
    },
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    // Keep the old list and count on screen while the new filters load.
    placeholderData: keepPreviousData,
  });

  const waiting = since !== null && now - new Date(since).getTime() < REFRESH_WAIT_MS;
  const refreshState = useQuery({
    queryKey: ["refresh-state"],
    queryFn: () => getJson<RefreshState>("/api/v1/me/refresh", "the refresh state"),
    refetchInterval: waiting ? 10_000 : 60_000,
  });
  const landed =
    since !== null &&
    refreshState.data?.data_updated_at != null &&
    new Date(refreshState.data.data_updated_at) > new Date(since);
  const changes = useQuery({
    queryKey: ["changes", since],
    queryFn: () =>
      getJson<Changes>(`/api/v1/issues/changes?since=${encodeURIComponent(since ?? "")}`, "changes"),
    enabled: landed,
  });
  const refresh = useMutation({
    mutationFn: () => sendJson<RefreshState>("/api/v1/me/refresh", "refresh"),
    onSuccess: (state) => {
      queryClient.setQueryData(["refresh-state"], state);
      setSince(state.requested_at);
      // "New" lasts until the next refresh.
      setNewKeys("explore", []);
    },
  });
  const newKeys = useNewKeys("explore");
  const diff = landed ? (changes.data?.diff ?? null) : null;
  useEffect(() => {
    if (diff) setNewKeys("explore", diff.added);
  }, [diff]);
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
            `${changes.data.now_taken} claimed by others`,
          ],
        };
  }

  const nextAllowed = refreshState.data?.next_allowed_at;
  const coolingDown = nextAllowed != null && new Date(nextAllowed).getTime() > now;
  const items = issues.data?.pages.flatMap((p) => p.items) ?? [];
  const total = issues.data?.pages[0]?.total;
  const mySkills = [...new Set(profile.data?.skills.map((s) => s.name) ?? [])].sort();

  // ------------------------------------------------ selection, keys, dismiss and snooze
  const [selected, setSelected] = useState(0);
  const [keyed, setKeyed] = useState(false);
  const current = Math.max(0, Math.min(selected, items.length - 1));
  const [hidden, setHidden] = useState<Hidden | null>(null);
  const [hiddenTitle, setHiddenTitle] = useState("");
  const hide = useMutation({
    mutationFn: ({ issue, action }: { issue: Issue; action: Hidden["action"] }) => hideIssue(issue, action),
    onSuccess: (result, { issue }) => {
      setHidden(result);
      setHiddenTitle(issue.title);
      // Take it off the list at once; the next page load agrees.
      queryClient.setQueriesData<{ pages: IssuePage[]; pageParams: unknown[] }>(
        { queryKey: ["issues"] },
        (old) =>
          old && {
            ...old,
            pages: old.pages.map((page, i) => ({
              ...page,
              items: page.items.filter((it) => keyOf(it) !== keyOf(issue)),
              total: i === 0 ? Math.max(0, page.total - 1) : page.total,
            })),
          },
      );
    },
  });
  const undo = useMutation({
    mutationFn: (issue: Hidden) => unhideIssue(issue),
    onSuccess: () => {
      setHidden(null);
      queryClient.invalidateQueries({ queryKey: ["issues"] });
    },
  });
  const hiddenNote: NoteContent | null = hidden
    ? {
        title:
          hidden.action === "dismiss"
            ? `Dismissed ${hidden.repo} #${hidden.number}`
            : `Snoozed ${hidden.repo} #${hidden.number} until ${new Date(hidden.until ?? "").toLocaleDateString([], { month: "short", day: "numeric" })}`,
        details: [
          hiddenTitle,
          hidden.action === "dismiss"
            ? "It will not show up in Explore or your daily picks again."
            : "It is back in Explore and your daily picks after that.",
        ],
      }
    : null;

  // The keys read the latest list through a ref, so the listener is added once.
  const latest = useRef({ items, current, keyed, hasNextPage: issues.hasNextPage });
  useEffect(() => {
    latest.current = { items, current, keyed, hasNextPage: issues.hasNextPage };
  });
  const fetchMore = issues.fetchNextPage;
  const hideNow = hide.mutate;
  const pick = (index: number) => {
    setSelected(index);
    setKeyed(true);
  };
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      // Keys do nothing while typing in a field.
      if (target?.closest("input, textarea, select, [contenteditable='true']")) return;
      const { items: list, current: at, keyed: chosen, hasNextPage } = latest.current;
      if (!list.length) return;
      const issue = list[at];
      if (event.key === "j") {
        if (at >= list.length - 2 && hasNextPage) fetchMore();
        // The first press picks the first issue.
        setSelected(chosen ? Math.min(at + 1, list.length - 1) : 0);
        setKeyed(true);
      } else if (event.key === "k") {
        setSelected(Math.max(at - 1, 0));
        setKeyed(true);
      } else if (event.key === "o") {
        logEvent(issue, "explore", "opened");
        router.push(issuePath(issue));
      } else if (event.key === "x" || event.key === "s") {
        hideNow({ issue, action: event.key === "x" ? "dismiss" : "snooze" });
      } else {
        return;
      }
      event.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [fetchMore, hideNow, router]);
  const selectedIssue = items[current];
  useEffect(() => {
    if (keyed && selectedIssue) document.getElementById(rowId(selectedIssue))?.scrollIntoView({ block: "nearest" });
  }, [keyed, selectedIssue]);
  const rowActions = (issue: Issue) => (
    <div className="flex gap-2">
      {(["dismiss", "snooze"] as const).map((action) => (
        <button
          key={action}
          type="button"
          onClick={() => hide.mutate({ issue, action })}
          disabled={hide.isPending}
          aria-label={`${action === "dismiss" ? "Dismiss" : "Snooze for a week"}: ${issue.title}`}
          className="min-h-8 rounded-md border border-line px-2 text-xs font-semibold text-ink-2 hover:text-ink disabled:opacity-50"
        >
          {action === "dismiss" ? "Dismiss" : "Snooze"}
        </button>
      ))}
    </div>
  );

  return (
    <main className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold">Explore</h1>
          <p className="text-ink-2">
            Open issues nobody has claimed, best fit first.{" "}
            {refreshState.data?.data_updated_at
              ? `Updated ${timeAgo(refreshState.data.data_updated_at)}.`
              : null}
          </p>
        </div>
        <div className="flex flex-col items-end gap-1">
          <button
            type="button"
            onClick={() => refresh.mutate()}
            disabled={refresh.isPending || coolingDown}
            className="rounded-md border border-line px-4 py-2 font-semibold disabled:opacity-50"
          >
            {refresh.isPending ? "Asking GitHub" : "Refresh"}
          </button>
          <span className="text-xs text-ink-2">
            {coolingDown && nextAllowed
              ? `Again in ${Math.max(1, Math.round((new Date(nextAllowed).getTime() - now) / 60_000))} min`
              : "Checks GitHub for new activity"}
          </span>
        </div>
      </div>

      {refresh.error ? <p className="text-sm text-warn">{refresh.error.message}</p> : null}
      {since && !landed && waiting ? (
        <p role="status" className="rounded-md border border-line bg-surface p-3 text-sm">
          Checking GitHub for changes. This page updates when it is done.
        </p>
      ) : null}
      {since && !landed && !waiting ? (
        <p role="status" className="rounded-md border border-line bg-surface p-3 text-sm">
          The check is taking longer than usual. New activity shows up here as it arrives.
        </p>
      ) : null}
      <ResultNote note={note}>
        <button
          type="button"
          onClick={() => {
            setSince(null);
            queryClient.invalidateQueries({ queryKey: ["issues"] });
          }}
          className="font-semibold text-accent underline"
        >
          Show the new list
        </button>
      </ResultNote>

      <ExploreFilterBar
        filters={filters}
        onChange={setFilters}
        languages={options.data?.skills.languages ?? []}
        skills={mySkills}
        total={total}
        loading={issues.isPlaceholderData}
        onShuffle={() => setFilters({ ...filters, sort: "shuffle", seed: newSeed() })}
      />
      <SavedViews filters={filters} onOpen={setFilters} total={total} />

      {issues.error ? <p className="text-warn">{issues.error.message}</p> : null}
      {issues.isPending ? <p className="text-ink-2">Loading issues</p> : null}
      {total === 0 ? (
        <p className="rounded-lg border border-line bg-surface p-5 text-ink-2">
          Nothing matches. Try fewer filters, or Refresh to check GitHub.
        </p>
      ) : null}
      {hide.error ? <p className="text-sm text-warn">{hide.error.message}</p> : null}
      {undo.error ? <p className="text-sm text-warn">{undo.error.message}</p> : null}
      <ResultNote note={hiddenNote}>
        {hidden ? (
          <button
            type="button"
            onClick={() => undo.mutate(hidden)}
            disabled={undo.isPending}
            className="font-semibold text-accent underline"
          >
            Undo
          </button>
        ) : null}
      </ResultNote>
      <p className="sr-only" role="status" aria-live="polite">
        {keyed && selectedIssue ? `Selected ${current + 1} of ${items.length}: ${selectedIssue.title}` : ""}
      </p>

      {filters.view === "table" && items.length ? (
        <ExploreTable
          items={items}
          filters={filters}
          onSort={(column) => setFilters(sortBy(filters, column))}
          selected={keyed ? current : -1}
          onSelect={pick}
          fresh={newKeys.keys}
          actions={rowActions}
        />
      ) : (
        <ul className="flex flex-col gap-3">
          {items.map((issue, index) => (
            <IssueRow
              key={keyOf(issue)}
              id={rowId(issue)}
              issue={issue}
              surface="explore"
              selected={keyed && index === current}
              onFocus={() => pick(index)}
              badge={newKeys.keys.has(keyOf(issue)) ? <NewTag /> : null}
              actions={rowActions(issue)}
            />
          ))}
        </ul>
      )}
      {issues.hasNextPage ? (
        <button
          type="button"
          onClick={() => issues.fetchNextPage()}
          disabled={issues.isFetchingNextPage}
          className="self-center rounded-md border border-line px-4 py-2 font-semibold disabled:opacity-50"
        >
          {issues.isFetchingNextPage ? "Loading" : "Load more"}
        </button>
      ) : null}
      {items.length ? <KeyHelp /> : null}
    </main>
  );
}
