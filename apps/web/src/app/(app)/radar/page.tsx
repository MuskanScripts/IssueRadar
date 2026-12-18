"use client";

// /radar: the skills your pull requests show, now against 3 months ago (dashed), a
// breakdown with score and pull request count, and three issues from your weakest skills.

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { ChartFrame } from "@/components/charts";
import { IssueRow } from "@/components/issue-bits";
import { getJson } from "@/lib/api";
import { chartAxes, polygon, radarSummary, type Axis, type RadarData } from "@/lib/insights";

const SIZE = 320;
const C = SIZE / 2;
const R = 110;

function SkillChart({ axes }: { axes: Axis[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const now = polygon(
    axes.map((a) => a.score),
    C,
    C,
    R,
  );
  const then = polygon(
    axes.map((a) => a.then),
    C,
    C,
    R,
  );
  const tips = polygon(
    axes.map(() => 100),
    C,
    C,
    R,
  );
  const labels = polygon(
    axes.map(() => 100),
    C,
    C,
    R + 22,
  );
  const path = (pts: [number, number][]) => pts.map(([x, y]) => `${x},${y}`).join(" ");
  return (
    <div className="flex flex-col items-center gap-3">
      <svg viewBox={`0 0 ${SIZE} ${SIZE}`} className="w-full max-w-sm overflow-visible">
        {[25, 50, 75, 100].map((ring) => (
          <polygon
            key={ring}
            points={path(polygon(axes.map(() => ring), C, C, R))}
            fill="none"
            stroke="var(--line)"
            strokeWidth={1}
          />
        ))}
        {tips.map(([x, y], i) => (
          <line key={axes[i].name} x1={C} y1={C} x2={x} y2={y} stroke="var(--line)" strokeWidth={1} />
        ))}
        <polygon points={path(then)} fill="none" stroke="var(--ink-2)" strokeWidth={2} strokeDasharray="5 4" />
        <polygon points={path(now)} fill="var(--accent)" fillOpacity={0.18} stroke="var(--accent)" strokeWidth={2} />
        {now.map(([x, y], i) => (
          <g key={axes[i].name} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            {/* A hit area bigger than the dot. */}
            <circle cx={x} cy={y} r={14} fill="transparent" />
            <circle cx={x} cy={y} r={hover === i ? 6 : 4} fill="var(--accent)" stroke="var(--surface)" strokeWidth={2} />
          </g>
        ))}
        {labels.map(([x, y], i) => (
          <text
            key={axes[i].name}
            x={x}
            y={y}
            textAnchor={Math.abs(x - C) < 4 ? "middle" : x > C ? "start" : "end"}
            dominantBaseline="middle"
            fontSize={12}
            fill="var(--ink)"
          >
            {axes[i].name}
          </text>
        ))}
        {hover !== null ? (
          <g pointerEvents="none">
            <rect
              x={Math.min(Math.max(now[hover][0] - 70, 0), SIZE - 140)}
              y={Math.max(now[hover][1] - 52, 0)}
              width={140}
              height={40}
              rx={6}
              fill="var(--surface)"
              stroke="var(--line)"
            />
            <text
              x={Math.min(Math.max(now[hover][0] - 70, 0), SIZE - 140) + 8}
              y={Math.max(now[hover][1] - 52, 0) + 16}
              fontSize={12}
              fill="var(--ink)"
              fontWeight={600}
            >
              {axes[hover].name}: {axes[hover].score}
            </text>
            <text
              x={Math.min(Math.max(now[hover][0] - 70, 0), SIZE - 140) + 8}
              y={Math.max(now[hover][1] - 52, 0) + 32}
              fontSize={11}
              fill="var(--ink-2)"
            >
              3 months ago: {axes[hover].then}
            </text>
          </g>
        ) : null}
      </svg>
      <ul className="flex flex-wrap gap-4 text-sm" aria-hidden="true">
        <li className="flex items-center gap-2">
          <span className="inline-block h-3 w-5 rounded-sm border-2 border-accent bg-accent/20" />
          Now
        </li>
        <li className="flex items-center gap-2">
          <svg width="22" height="6" aria-hidden="true">
            <line x1="0" y1="3" x2="22" y2="3" stroke="var(--ink-2)" strokeWidth="2" strokeDasharray="5 4" />
          </svg>
          3 months ago
        </li>
      </ul>
    </div>
  );
}

export default function RadarPage() {
  const [by, setBy] = useState<"language" | "kind">("language");
  const radar = useQuery({
    queryKey: ["skill-radar"],
    queryFn: () => getJson<RadarData>("/api/v1/me/radar", "your skills"),
  });
  const data = radar.data;
  const all = data ? (by === "language" ? data.by_language : data.by_kind) : [];
  const axes = chartAxes(all);

  return (
    <main className="flex flex-col gap-5">
      <div>
        <h1 className="text-3xl font-bold">Radar</h1>
        <p className="text-ink-2">
          The skills your pull requests show.
          {data
            ? ` Each skill gets ${data.merged_points} points per merged pull request and ${data.open_points} per open one, up to 100.`
            : ""}
        </p>
      </div>
      {radar.error ? <p className="text-warn">{radar.error.message}</p> : null}
      {radar.isPending ? <p className="text-ink-2">Loading</p> : null}

      {data ? (
        <>
          <div role="group" aria-label="Skills by" className="flex gap-2">
            {(
              [
                ["language", "By language"],
                ["kind", "By kind of change"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                aria-pressed={by === key}
                onClick={() => setBy(key)}
                className={`min-h-9 rounded-full border px-3 text-sm font-semibold ${
                  by === key ? "border-accent bg-accent text-accent-ink" : "border-line"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {data.pulls === 0 ? (
            <p className="rounded-lg border border-line bg-surface p-5 text-ink-2">
              No pull requests yet. Once FirstPR tracks your first one, your skills show here.{" "}
              <Link href="/explore" className="underline">
                Find an issue to start with
              </Link>
              .
            </p>
          ) : (
            <div className="grid gap-5 lg:grid-cols-2">
              <ChartFrame
                id="skills-title"
                title={by === "language" ? "Skills by language" : "Skills by kind of change"}
                summary={radarSummary(axes, data.then_days)}
                head={["Skill", "Score now", "3 months ago", "Pull requests", "Merged"]}
                rows={all.map((a) => [a.name, a.score, a.then, a.pulls, a.merged])}
              >
                {axes.length >= 3 ? (
                  <SkillChart axes={axes} />
                ) : (
                  <p className="text-sm text-ink-2">The chart needs three skills; the list shows them for now.</p>
                )}
              </ChartFrame>
              <section aria-labelledby="breakdown-title" className="rounded-lg border border-line bg-surface p-5">
                <h2 id="breakdown-title" className="mb-3 text-lg font-semibold">
                  Breakdown
                </h2>
                <ul className="flex flex-col divide-y divide-line">
                  {all.map((a) => (
                    <li key={a.name} className="flex flex-wrap items-center justify-between gap-2 py-2">
                      <span className="font-semibold">{a.name}</span>
                      <span className="text-sm text-ink-2">
                        <span className="font-semibold tabular-nums text-ink">{a.score}</span> / 100
                        {a.score !== a.then ? ` (${a.score > a.then ? "+" : ""}${a.score - a.then})` : ""} · {a.pulls}{" "}
                        {a.pulls === 1 ? "pull request" : "pull requests"}, {a.merged} merged
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
            </div>
          )}

          <section aria-labelledby="grow-title" className="flex flex-col gap-3">
            <div>
              <h2 id="grow-title" className="text-lg font-semibold">
                Where to grow next
              </h2>
              <p className="text-sm text-ink-2">Free issues from the skills you use least, best fit first.</p>
            </div>
            {data.grow.length ? (
              <ul className="flex flex-col gap-3">
                {data.grow.map((g) => (
                  <IssueRow
                    key={`${g.issue.repo}#${g.issue.number}`}
                    issue={g.issue}
                    surface="explore"
                    badge={<span className="text-xs text-ink-2">{g.why}</span>}
                  />
                ))}
              </ul>
            ) : (
              <p className="text-ink-2">
                No free issues match your weakest skills right now.{" "}
                <Link href="/settings" className="underline">
                  Add skills in Settings
                </Link>{" "}
                or check back after the next sync.
              </p>
            )}
          </section>
        </>
      ) : null}
    </main>
  );
}
