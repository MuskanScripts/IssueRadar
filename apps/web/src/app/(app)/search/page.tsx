"use client";

import Link from "next/link";
import { useSyncExternalStore } from "react";
import { ComingSoon } from "@/components/coming-soon";

const noop = () => () => undefined;
const query = () => new URLSearchParams(window.location.search).get("q")?.trim() ?? "";

export default function SearchPage() {
  // Read in the browser: the page itself is the same for every query.
  const q = useSyncExternalStore(noop, query, () => "");
  return (
    <main className="flex flex-col gap-4">
      <h1 className="text-3xl font-bold">Search</h1>
      {q ? (
        <p className="text-ink-2">
          You searched for <span className="font-semibold text-ink">{q}</span>.
        </p>
      ) : null}
      <ComingSoon feature="search" title="Search across FirstPR">
        One box for issues, repos and people, with results as you type.
      </ComingSoon>
      <p className="text-sm text-ink-2">
        For now, <Link href="/explore" className="underline">Explore Issues</Link> filters issues
        by language, kind and difficulty.
      </p>
    </main>
  );
}
