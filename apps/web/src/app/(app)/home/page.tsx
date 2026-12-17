"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { ComingSoon } from "@/components/coming-soon";
import {
  DigestPreview,
  RecentPulls,
  SkillRadarMini,
  StatCards,
  TrendingTop,
  WhatsNew,
} from "@/components/home-cards";
import { PickCard } from "@/components/pick-card";
import { useNow } from "@/components/use-now";
import { getJson, sendJson, type Slot, type Today } from "@/lib/api";
import { useMe } from "../auth-gate";

// Home: what to work on today. Every card fetches its own data, so the page fills in
// as each part arrives and one slow part never blocks the others.
export default function HomePage() {
  const { data: me } = useMe();
  const queryClient = useQueryClient();
  const now = useNow();
  const today = useQuery({
    queryKey: ["today"],
    queryFn: () => getJson<Today>("/api/v1/me/today", "today's picks"),
  });
  const another = useMutation({
    mutationFn: (slot: Slot) =>
      sendJson<Today>("/api/v1/me/today/another", "find another issue", { json: { slot } }),
    onSuccess: (next) => queryClient.setQueryData(["today"], next),
  });

  return (
    <main className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold">Hi {me?.name ?? me?.handle}</h1>
          <WhatsNew />
        </div>
        <Link href="/onboarding" className="text-sm text-ink-2 underline">
          Change your level and skills
        </Link>
      </div>

      <StatCards />

      <section aria-labelledby="picks-title" className="flex flex-col gap-3">
        <div>
          <h2 id="picks-title" className="text-xl font-semibold">
            Today&apos;s picks
          </h2>
          <p className="text-sm text-ink-2">
            Your best match, a quick win and a stretch, each held for you for 48 hours.
          </p>
        </div>
        {today.error ? (
          <p className="text-warn">
            {today.error.message}{" "}
            <button type="button" onClick={() => today.refetch()} className="font-semibold underline">
              Try again
            </button>
          </p>
        ) : null}
        {today.isPending ? <p className="text-ink-2">Finding today&apos;s picks</p> : null}
        {today.data ? (
          <div className="grid gap-4 lg:grid-cols-3">
            {today.data.picks.map((daily) => (
              <PickCard
                key={daily.slot}
                daily={daily}
                now={now}
                onAnother={() => another.mutate(daily.slot)}
                finding={another.isPending && another.variables === daily.slot}
                error={another.error && another.variables === daily.slot ? another.error.message : null}
              />
            ))}
          </div>
        ) : null}
      </section>

      <div className="grid gap-4 lg:grid-cols-2">
        <TrendingTop />
        <SkillRadarMini />
        <RecentPulls />
        <DigestPreview />
      </div>

      <ComingSoon feature="learned-ranking" title="Picks that learn from you" compact>
        Picks will get better as FirstPR learns which issues you open, skip and finish.
      </ComingSoon>
    </main>
  );
}
