"use client";

import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { ExploreFilterBar } from "@/components/explore-filter-bar";
import { ExploreTable, KeyHelp, keyOf, rowId } from "@/components/explore-table";
import { ListActions } from "@/components/list-actions";
import { IssueRow } from "@/components/issue-bits";
import { IssueRadar } from "@/components/issue-radar";
import { NewTag, ResultNote, useNewKeys } from "@/components/result-note";
import { SavedViews } from "@/components/saved-views";
import { apiParams, filterParams, readFilters, sortBy, type ExploreFilters } from "@/lib/explore-filters";
import { type NoteContent } from "@/lib/notes";
import {
  getJson,
  hideIssue,
  issuePath,
  logEvent,
  unhideIssue,
  type Hidden,
  type Issue,
  type IssuePage,
  type Options,
  type Profile,
} from "@/lib/api";

// The radar draws up to this many issues at once; the API allows the same.
const RADAR_LIMIT = 300;

type Pages = { pages: IssuePage[]; pageParams: unknown[] };

/** One issue taken off a cached list, whether it is the paged list or the radar's single page. */
function without(old: Pages | IssuePage | undefined, gone: Issue): Pages | IssuePage | undefined {
  const drop = (page: IssuePage, first: boolean): IssuePage => {
    const items = page.items.filter((it) => keyOf(it) !== keyOf(gone));
    const removed = items.length < page.items.length;
    return { ...page, items, total: first && removed ? Math.max(0, page.total - 1) : page.total };
  };
  if (!old) return old;
  if ("pages" in old) return { ...old, pages: old.pages.map((page, i) => drop(page, i === 0)) };
  return drop(old, true);
}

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
  const router = useRouter();
  const pathname = usePathname();
  const query = useSearchParams();
  const filters = readFilters(new URLSearchParams(query.toString()));
  const setFilters = (next: ExploreFilters) => {
    const search = filterParams(next).toString();
    router.replace(search ? `${pathname}?${search}` : pathname, { scroll: false });
  };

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
    enabled: filters.view !== "radar",
  });
  // The radar shows the whole filtered list at once, so it asks for one big page.
  const radar = useQuery({
    queryKey: ["issues", "radar", params.toString()],
    queryFn: () => {
      const page = new URLSearchParams(params);
      page.set("limit", String(RADAR_LIMIT));
      return getJson<IssuePage>(`/api/v1/issues?${page}`, "issues");
    },
    placeholderData: keepPreviousData,
    enabled: filters.view === "radar",
  });
  const onRadar = filters.view === "radar";
  const [radarKey, setRadarKey] = useState<string | null>(null);
  const [now] = useState(() => new Date());
  // Stable, so choosing a dot redraws the card and not all the dots.
  const chooseDot = useCallback((issue: Issue) => {
    setRadarKey(keyOf(issue));
    // On a phone the card is below the radar.
    requestAnimationFrame(() => document.getElementById("radar-card")?.scrollIntoView({ block: "nearest" }));
  }, []);

  const newKeys = useNewKeys("explore");
  const items = (onRadar ? radar.data?.items : issues.data?.pages.flatMap((p) => p.items)) ?? [];
  const total = onRadar ? radar.data?.total : issues.data?.pages[0]?.total;
  const loading = onRadar ? radar.isPlaceholderData : issues.isPlaceholderData;
  const failed = onRadar ? radar.error : issues.error;
  const radarIssue = onRadar ? items.find((it) => keyOf(it) === radarKey) : undefined;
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
      // Take it off the list and the radar at once; the next load agrees.
      queryClient.setQueriesData<Pages | IssuePage>({ queryKey: ["issues"] }, (old) => without(old, issue));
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
  const latest = useRef({ items, current, keyed, hasNextPage: issues.hasNextPage, onRadar });
  useEffect(() => {
    latest.current = { items, current, keyed, hasNextPage: issues.hasNextPage, onRadar };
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
      const { items: list, current: at, keyed: chosen, hasNextPage, onRadar: radarShown } = latest.current;
      // On the radar, Tab and Enter move between dots instead.
      if (!list.length || radarShown) return;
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
      <div>
        <h1 className="text-3xl font-bold">Explore</h1>
        <p className="text-ink-2">Open issues nobody has claimed, best fit first.</p>
      </div>
      <ListActions
        scope="explore"
        queryKey={["issues"]}
        items={items}
        total={total}
        onShuffle={() => setFilters({ ...filters, sort: "shuffle", seed: newSeed() })}
        shuffling={filters.sort === "shuffle"}
        settled={!loading}
      />

      <ExploreFilterBar
        filters={filters}
        onChange={setFilters}
        languages={options.data?.skills.languages ?? []}
        skills={mySkills}
        total={total}
        loading={loading}
      />
      <SavedViews filters={filters} onOpen={setFilters} total={total} />

      {failed ? <p className="text-warn">{failed.message}</p> : null}
      {(onRadar ? radar.isPending : issues.isPending) ? <p className="text-ink-2">Loading issues</p> : null}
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

      {onRadar && items.length ? (
        <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <div className="flex flex-col gap-2">
            <IssueRadar
              issues={items}
              selected={radarKey}
              onSelect={chooseDot}
              now={now}
            />
            {total !== undefined && total > items.length ? (
              <p className="text-sm text-ink-2">
                Showing the first {items.length} of {total} in the current order. Add a filter to see the rest.
              </p>
            ) : null}
          </div>
          <section id="radar-card" aria-label="Chosen issue" className="lg:sticky lg:top-4">
            {radarIssue ? (
              <ul>
                <IssueRow
                  issue={radarIssue}
                  surface="explore"
                  badge={newKeys.keys.has(keyOf(radarIssue)) ? <NewTag /> : null}
                  actions={rowActions(radarIssue)}
                />
              </ul>
            ) : (
              <p className="rounded-lg border border-line bg-surface p-4 text-ink-2">
                Pick a dot to see the issue here. Tab moves between dots and Enter picks one.
              </p>
            )}
          </section>
        </div>
      ) : onRadar ? null : filters.view === "table" && items.length ? (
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
      {!onRadar && issues.hasNextPage ? (
        <button
          type="button"
          onClick={() => issues.fetchNextPage()}
          disabled={issues.isFetchingNextPage}
          className="self-center rounded-md border border-line px-4 py-2 font-semibold disabled:opacity-50"
        >
          {issues.isFetchingNextPage ? "Loading" : "Load more"}
        </button>
      ) : null}
      {items.length && !onRadar ? <KeyHelp /> : null}
    </main>
  );
}
