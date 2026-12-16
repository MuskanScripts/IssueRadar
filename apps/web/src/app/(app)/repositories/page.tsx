"use client";

import Link from "next/link";
import { ComingSoon } from "@/components/coming-soon";

export default function RepositoriesPage() {
  return (
    <main className="flex flex-col gap-4">
      <h1 className="text-3xl font-bold">Repositories</h1>
      <ComingSoon feature="repositories" title="Repository pages">
        A page for every repo in the catalogue: its health, how fast it reviews pull requests,
        and its open beginner issues.
      </ComingSoon>
      <p className="text-sm text-ink-2">
        For now, <Link href="/repos" className="underline">My Repositories</Link> shows the repos
        you watch, and <Link href="/trending" className="underline">Trending</Link> the ones
        growing fastest.
      </p>
    </main>
  );
}
