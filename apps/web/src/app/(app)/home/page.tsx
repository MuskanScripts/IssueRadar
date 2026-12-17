"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { ActivityCalendar } from "@/components/activity-calendar";
import { ComingSoon } from "@/components/coming-soon";
import { ProgressStrip } from "@/components/progress-bits";
import { PickCard } from "@/components/pick-card";
import { useNow } from "@/components/use-now";
import { getJson, sendJson, type Progress, type Slot, type Today } from "@/lib/api";
import { useMe } from "../auth-gate";

export default function HomePage() {
  const { data: me } = useMe();
  const queryClient = useQueryClient();
  const now = useNow();
  const { data, error } = useQuery({
    queryKey: ["today"],
    queryFn: () => getJson<Today>("/api/v1/me/today", "today's picks"),
  });
  const progress = useQuery({
    queryKey: ["progress", 17],
    queryFn: () => getJson<Progress>("/api/v1/me/progress?weeks=17", "your progress"),
    refetchInterval: 120_000,
  });
  const another = useMutation({
    mutationFn: (slot: Slot) =>
      sendJson<Today>("/api/v1/me/today/another", "find another issue", { json: { slot } }),
    onSuccess: (today) => queryClient.setQueryData(["today"], today),
  });

  return (
    <main className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold">Hi {me?.name ?? me?.handle}</h1>
          <p className="text-ink-2">
            Three issues a day: your best match, a quick win and a stretch, each held for you for 48 hours.
          </p>
        </div>
        <Link href="/onboarding" className="text-sm text-ink-2 underline">
          Change your level and skills
        </Link>
      </div>

      {error ? <p className="text-warn">{error.message}</p> : null}
      {!data && !error ? <p className="text-ink-2">Finding today&apos;s picks</p> : null}

      {data ? (
        <div className="grid gap-4 lg:grid-cols-3">
          {data.picks.map((daily) => (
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

      {progress.data ? (
        <>
          <ProgressStrip data={progress.data} />
          <section className="rounded-lg border border-line bg-surface p-5">
            <div className="mb-2 flex items-center justify-between gap-3">
              <h2 className="font-semibold">Your activity</h2>
              <Link href="/progress" className="text-sm underline">
                Full year and badges
              </Link>
            </div>
            <ActivityCalendar days={progress.data.calendar} today={progress.data.today} />
          </section>
        </>
      ) : null}

      <ComingSoon feature="learned-ranking" title="Picks that learn from you" compact>
        Picks will get better as FirstPR learns which issues you open, skip and finish.
      </ComingSoon>
    </main>
  );
}
