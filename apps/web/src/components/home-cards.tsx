"use client";

// The Home dashboard's cards. Each one asks for its own data and shows its own
// loading, error and empty state, so one slow part never holds up the rest.

import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import Link from "next/link";
import { useSyncExternalStore } from "react";
import {
  getJson,
  type Notifications,
  type Profile,
  type Progress,
  type Pulls,
} from "@/lib/api";
import {
  ago,
  forDigest,
  levelProgress,
  radarPoints,
  recentFirst,
  sinceLine,
  skillAxes,
} from "@/lib/home";
import type { TrendingRepos } from "@/lib/public";

// ------------------------------------------------------------------ shared

export function useProgress() {
  return useQuery({
    queryKey: ["progress", 17],
    queryFn: () => getJson<Progress>("/api/v1/me/progress?weeks=17", "your progress"),
    refetchInterval: 120_000,
  });
}

const useNotes = () =>
  useQuery({
    queryKey: ["notifications"],
    queryFn: () => getJson<Notifications>("/api/v1/me/notifications", "notifications"),
  });

function Card({
  title,
  link,
  children,
}: {
  title: string;
  link?: { href: string; label: string };
  children: React.ReactNode;
}) {
  const id = `card-${title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5">
      <div className="flex items-baseline justify-between gap-3">
        <h2 id={id} className="font-semibold">
          {title}
        </h2>
        {link ? (
          <Link href={link.href} className="text-sm text-ink-2 underline">
            {link.label}
          </Link>
        ) : null}
      </div>
      {children}
    </section>
  );
}

/** Loading and error lines for a card; null once the data is in. */
function Waiting({ query, what }: { query: UseQueryResult<unknown>; what: string }) {
  if (query.isPending) return <p className="text-sm text-ink-2">Loading {what}</p>;
  if (query.error)
    return (
      <p className="text-sm text-warn">
        Could not load {what}.{" "}
        <button type="button" onClick={() => query.refetch()} className="font-semibold underline">
          Try again
        </button>
      </p>
    );
  return null;
}

// ------------------------------------------------------------------ what is new

const LAST_VISIT = "firstpr-last-visit";
const THIS_VISIT = "firstpr-visit-since";
let baseline: string | null | undefined;

/**
 * When the user last opened Home before this visit, or null the first time. Read once
 * per page load; the tab keeps it, so coming back to Home in one visit says the same.
 */
function readBaseline(): string | null {
  if (baseline !== undefined) return baseline;
  try {
    const kept = sessionStorage.getItem(THIS_VISIT);
    if (kept !== null) {
      baseline = kept || null;
    } else {
      baseline = localStorage.getItem(LAST_VISIT);
      sessionStorage.setItem(THIS_VISIT, baseline ?? "");
    }
    localStorage.setItem(LAST_VISIT, new Date().toISOString());
  } catch {
    baseline = null;
  }
  return baseline;
}

const noSubscribe = () => () => {};

export function WhatsNew() {
  // undefined while rendering on the server.
  const since = useSyncExternalStore(noSubscribe, readBaseline, () => undefined);
  const changes = useQuery({
    queryKey: ["home-since", since],
    queryFn: () =>
      getJson<{ new_activity: number }>(
        `/api/v1/issues/changes?since=${encodeURIComponent(since ?? "")}`,
        "what changed",
      ),
    enabled: Boolean(since),
    staleTime: Infinity,
  });
  const notes = useNotes();
  const progress = useProgress();
  const settled = (q: UseQueryResult<unknown>) => !q.isPending || q.isError;
  if (since === undefined || (since && !(settled(changes) && settled(notes) && settled(progress)))) {
    return <p className="text-ink-2">Checking what is new</p>;
  }
  const after = (iso: string) => since !== null && Date.parse(iso) > Date.parse(since);
  const line = sinceLine(since, new Date(), {
    issues: changes.data?.new_activity ?? 0,
    updates: notes.data?.items.filter((n) => after(n.created_at)).length ?? 0,
    xp: progress.data?.recent_xp.filter((x) => after(x.created_at)).reduce((sum, x) => sum + x.amount, 0) ?? 0,
  });
  return <p className="text-ink-2">{line}</p>;
}

// ------------------------------------------------------------------ the four numbers

function Stat({ label, value, note, href }: { label: string; value: React.ReactNode; note: React.ReactNode; href: string }) {
  return (
    <section aria-label={label} className="flex flex-col gap-1 rounded-lg border border-line bg-surface p-4">
      <p className="text-sm text-ink-2">{label}</p>
      <p className="text-2xl font-bold">{value}</p>
      <div className="text-xs text-ink-2">{note}</div>
      <Link href={href} className="mt-auto pt-1 text-xs underline">
        {label === "Level" ? "See your progress" : `See ${label.toLowerCase()}`}
      </Link>
    </section>
  );
}

export function StatCards() {
  const progress = useProgress();
  const data = progress.data;
  if (!data) {
    return (
      <div className="rounded-lg border border-line bg-surface p-4">
        <Waiting query={progress} what="your numbers" />
      </div>
    );
  }
  const { percent, toGo } = levelProgress(data.level);
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Stat
        label="Merged PRs"
        value={data.stats.merged}
        note={data.stats.merged ? `In ${data.stats.repos} repo${data.stats.repos === 1 ? "" : "s"}` : "Start one of your picks to get your first."}
        href="/pulls"
      />
      <Stat
        label="Open PRs"
        value={data.stats.open_prs}
        note={data.stats.open_prs ? "Waiting for review or for you" : "None open. Open the issue you picked and start."}
        href="/pulls"
      />
      <Stat
        label="Streak"
        value={`${data.streak.current} day${data.streak.current === 1 ? "" : "s"}`}
        note={
          data.streak.current
            ? `Best ${data.streak.best}. ${data.today_minutes >= data.goal_minutes ? "Today is green." : `${data.goal_minutes} minutes keeps it going.`}`
            : `${data.goal_minutes} active minutes or a pushed commit starts one.`
        }
        href="/progress"
      />
      <Stat
        label="Level"
        value={data.level.name}
        note={
          <>
            <div
              role="progressbar"
              aria-label="XP toward the next level"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={percent}
              className="mb-1 h-2 overflow-hidden rounded-full bg-line"
            >
              <div className="h-full rounded-full bg-accent" style={{ width: `${percent}%` }} />
            </div>
            {data.level.next_name
              ? `${data.level.xp} XP. ${toGo} more for ${data.level.next_name}.`
              : `${data.level.xp} XP. The top level.`}
          </>
        }
        href="/progress"
      />
    </div>
  );
}

// ------------------------------------------------------------------ trending

export function TrendingTop() {
  const trending = useQuery({
    queryKey: ["home-trending"],
    queryFn: () => getJson<TrendingRepos>("/api/v1/public/trending/repos?window=week", "trending repos"),
    staleTime: 10 * 60_000,
  });
  const top = trending.data?.repos.slice(0, 5) ?? [];
  return (
    <Card title="Trending this week" link={{ href: "/trending", label: "All trending" }}>
      <Waiting query={trending} what="trending repos" />
      {trending.data && !top.length ? (
        <p className="text-sm text-ink-2">
          The first ranking is still being worked out. It appears within the hour; until then,{" "}
          <Link href="/explore" className="underline">
            browse issues in Explore
          </Link>
          .
        </p>
      ) : null}
      {top.length ? (
        <ol className="flex flex-col gap-2">
          {top.map((repo) => (
            <li key={repo.repo} className="flex items-baseline gap-3 text-sm">
              <span className="w-4 text-right font-mono text-ink-2">{repo.rank}</span>
              <span className="min-w-0 flex-1 truncate font-mono">{repo.repo}</span>
              <span className="text-ink-2">{repo.language ?? ""}</span>
              <span className="whitespace-nowrap text-good">+{repo.stars_gained.toLocaleString()}</span>
            </li>
          ))}
        </ol>
      ) : null}
    </Card>
  );
}

// ------------------------------------------------------------------ skill radar

const SIZE = 180;
const MID = SIZE / 2;
const R = 62;

export function SkillRadarMini() {
  const profile = useQuery({
    queryKey: ["profile"],
    queryFn: () => getJson<Profile>("/api/v1/me/profile", "your profile"),
  });
  const axes = skillAxes(profile.data?.skills ?? []);
  return (
    <Card title="Your skills" link={{ href: "/radar", label: "Skill radar" }}>
      <Waiting query={profile} what="your skills" />
      {profile.data && axes.length < 3 ? (
        <p className="text-sm text-ink-2">
          Add at least three skills to see your chart, and to get better picks.{" "}
          <Link href="/onboarding" className="font-semibold text-accent underline">
            Add skills
          </Link>
        </p>
      ) : null}
      {axes.length >= 3 ? (
        <div className="flex flex-wrap items-center gap-4">
          <svg viewBox={`0 0 ${SIZE} ${SIZE}`} className="h-44 w-44" role="img" aria-labelledby="skill-list">
            {[1, 2, 3].map((ring) => (
              <polygon
                key={ring}
                points={radarPoints(axes.map(() => ring), MID, MID, R).join(" ")}
                fill="none"
                stroke="var(--line)"
              />
            ))}
            <polygon
              points={radarPoints(axes.map((a) => a.value), MID, MID, R).join(" ")}
              fill="var(--accent)"
              fillOpacity={0.25}
              stroke="var(--accent)"
              strokeWidth={2}
            />
            {radarPoints(axes.map(() => 3.9), MID, MID, R).map(([x, y], i) => (
              <text key={axes[i].name} x={x} y={y + 3} textAnchor="middle" className="fill-ink-2 text-[10px]">
                {axes[i].name}
              </text>
            ))}
          </svg>
          <ul id="skill-list" className="text-sm text-ink-2">
            {axes.map((a) => (
              <li key={a.name}>
                {a.name}: {["", "learning", "medium", "strong"][a.value]}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </Card>
  );
}

// ------------------------------------------------------------------ pull requests

export function RecentPulls() {
  const pulls = useQuery({
    queryKey: ["pulls"],
    queryFn: () => getJson<Pulls>("/api/v1/me/pulls", "your pull requests"),
  });
  const recent = recentFirst(pulls.data?.items ?? []);
  return (
    <Card title="Recent pull requests" link={{ href: "/pulls", label: "My PRs" }}>
      <Waiting query={pulls} what="your pull requests" />
      {pulls.data && !recent.length ? (
        <p className="text-sm text-ink-2">
          No pull requests yet. Open one of today&apos;s picks above and click Start working.
        </p>
      ) : null}
      {recent.length ? (
        <ul className="flex flex-col gap-2">
          {recent.map((pull) => (
            <li key={`${pull.repo}#${pull.number}`} className="flex flex-col text-sm">
              <span className="truncate font-semibold">{pull.title}</span>
              <span className="text-ink-2">
                <span className="font-mono">
                  {pull.repo} #{pull.number}
                </span>
                {" · "}
                {pull.status_label}
                {pull.needs_you ? <span className="font-semibold text-warn"> · needs you</span> : null}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}

// ------------------------------------------------------------------ digest

export function DigestPreview() {
  const notes = useNotes();
  const today = forDigest(notes.data?.items ?? [], new Date());
  return (
    <Card title="Today's digest" link={{ href: "/notifications", label: "All notifications" }}>
      <Waiting query={notes} what="today's digest" />
      {notes.data && !today.length ? (
        <p className="text-sm text-ink-2">
          Nothing in the last day yet. New pull request news and replies land here, and in a morning email
          if you turn it on in{" "}
          <Link href="/settings" className="underline">
            Settings
          </Link>
          .
        </p>
      ) : null}
      {today.length ? (
        <ul className="flex flex-col gap-2">
          {today.slice(0, 4).map((note) => (
            <li key={note.id} className="text-sm">
              <span className={note.read ? "" : "font-semibold"}>{note.title}</span>
              <span className="text-ink-2"> · {ago(note.created_at, new Date())}</span>
            </li>
          ))}
          {today.length > 4 ? <li className="text-sm text-ink-2">and {today.length - 4} more</li> : null}
        </ul>
      ) : null}
    </Card>
  );
}
