"use client";

import Link from "next/link";
import { ComingSoon } from "@/components/coming-soon";

export default function RadarPage() {
  return (
    <main className="flex flex-col gap-4">
      <h1 className="text-3xl font-bold">Radar</h1>
      <ComingSoon feature="radar" title="Your skill radar">
        A chart of the skills your merged pull requests show, compared with three months ago, and
        three issues picked from the skills you use least.
      </ComingSoon>
      <p className="text-sm text-ink-2">
        For now, <Link href="/progress" className="underline">Progress</Link> shows your merged
        work and streaks.
      </p>
    </main>
  );
}
