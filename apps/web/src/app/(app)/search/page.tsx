"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useRef } from "react";
import { SEARCH_HINT, searchAll, type SearchKind, type SearchResults } from "@/lib/api";

const LIMIT = 50;
const TABS: { kind: SearchKind; label: string }[] = [
  { kind: "issues", label: "Issues" },
  { kind: "repos", label: "Repos" },
  { kind: "people", label: "People" },
];

function count(n: number) {
  return n >= LIMIT ? `${LIMIT}+` : String(n);
}

function Results({ kind, data }: { kind: SearchKind; data: SearchResults }) {
  if (kind === "issues") {
    return (
      <ul className="flex flex-col gap-2">
        {data.issues.map((i) => (
          <li key={`${i.repo}-${i.number}`} className="rounded-lg border border-line bg-surface p-4">
            <Link href={`/issues/${i.repo}/${i.number}`} className="font-semibold underline">
              {i.title}
            </Link>
            <p className="text-sm text-ink-2">
              {i.repo} #{i.number} · {i.availability_label} · {i.tier}
              {i.language ? ` · ${i.language}` : ""}
            </p>
          </li>
        ))}
      </ul>
    );
  }
  if (kind === "repos") {
    return (
      <ul className="flex flex-col gap-2">
        {data.repos.map((r) => (
          <li key={r.full_name} className="rounded-lg border border-line bg-surface p-4">
            <a href={`https://github.com/${r.full_name}`} className="font-semibold underline">
              {r.full_name}
            </a>
            {r.description ? <p className="text-sm">{r.description}</p> : null}
            <p className="text-sm text-ink-2">
              {r.open_issues} open {r.open_issues === 1 ? "issue" : "issues"} on FirstPR
              {r.language ? ` · ${r.language}` : ""} · opens on GitHub
            </p>
          </li>
        ))}
      </ul>
    );
  }
  return (
    <ul className="flex flex-col gap-2">
      {data.people.map((p) => (
        <li key={p.handle} className="flex items-center gap-3 rounded-lg border border-line bg-surface p-4">
          {p.avatar_url ? (
            // eslint-disable-next-line @next/next/no-img-element -- small GitHub avatar
            <img src={p.avatar_url} alt="" width={32} height={32} className="rounded-full" />
          ) : null}
          <span>
            <Link href={`/u/${p.handle}`} className="font-semibold underline">
              {p.name ?? p.handle}
            </Link>
            <span className="block text-sm text-ink-2">@{p.handle}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

function SearchResultsPage() {
  const params = useSearchParams();
  const router = useRouter();
  const q = (params.get("q") ?? "").trim();
  const asked = params.get("kind");
  const kind: SearchKind = asked === "repos" || asked === "people" ? asked : "issues";
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);

  const { data, error, isPending } = useQuery({
    queryKey: ["search", q, LIMIT],
    queryFn: () => searchAll(q, LIMIT),
    enabled: q.length > 0,
  });

  function pick(next: SearchKind, focus = false) {
    const query = new URLSearchParams({ q, kind: next });
    router.replace(`/search?${query}`, { scroll: false });
    if (focus) tabs.current[TABS.findIndex((t) => t.kind === next)]?.focus();
  }

  function onTabKey(event: React.KeyboardEvent, i: number) {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    event.preventDefault();
    const step = event.key === "ArrowRight" ? 1 : -1;
    pick(TABS[(i + step + TABS.length) % TABS.length].kind, true);
  }

  if (!q) {
    return (
      <p className="text-ink-2">
        Type in the search box at the top (or press /) to find issues, repos and people.
      </p>
    );
  }
  if (error) return <p className="text-warn">{error.message}</p>;
  if (isPending) return <p className="text-ink-2">Searching</p>;
  if (!data.searched) {
    return <p className="text-ink-2">Type at least two letters or digits to search.</p>;
  }

  const total = data.issues.length + data.repos.length + data.people.length;
  return (
    <div className="flex flex-col gap-4">
      <p className="text-ink-2">
        Results for <span className="font-semibold text-ink">{q}</span>
      </p>
      {total === 0 ? (
        <p className="rounded-lg border border-line bg-surface p-4">
          Nothing matched. {SEARCH_HINT} Or browse{" "}
          <Link href="/explore" className="underline">
            Explore Issues
          </Link>
          .
        </p>
      ) : (
        <>
          <div role="tablist" aria-label="Kinds of results" className="flex gap-1 border-b border-line">
            {TABS.map((tab, i) => {
              const selected = tab.kind === kind;
              return (
                <button
                  key={tab.kind}
                  ref={(el) => {
                    tabs.current[i] = el;
                  }}
                  type="button"
                  role="tab"
                  id={`tab-${tab.kind}`}
                  aria-selected={selected}
                  aria-controls={`panel-${tab.kind}`}
                  tabIndex={selected ? 0 : -1}
                  onClick={() => pick(tab.kind)}
                  onKeyDown={(event) => onTabKey(event, i)}
                  className={`-mb-px border-b-2 px-3 py-2 text-sm ${
                    selected ? "border-accent font-semibold text-ink" : "border-transparent text-ink-2 hover:text-ink"
                  }`}
                >
                  {tab.label} ({count(data[tab.kind].length)})
                </button>
              );
            })}
          </div>
          <div role="tabpanel" id={`panel-${kind}`} aria-labelledby={`tab-${kind}`}>
            {data[kind].length ? (
              <Results kind={kind} data={data} />
            ) : (
              <p className="text-ink-2">
                No {kind} matched. {SEARCH_HINT}
              </p>
            )}
          </div>
        </>
      )}
    </div>
  );
}

export default function SearchPage() {
  return (
    <main className="flex flex-col gap-4">
      <h1 className="text-3xl font-bold">Search</h1>
      {/* useSearchParams needs a Suspense boundary on a page Next.js builds ahead of time. */}
      <Suspense fallback={<p className="text-ink-2">Loading</p>}>
        <SearchResultsPage />
      </Suspense>
    </main>
  );
}
