"use client";

// Explore's radar: every filtered issue as a dot. The beam, the glow and the pulse are
// CSS animations (globals.css, .radar-*), so React draws the dots once and the browser
// moves them; prefers-reduced-motion turns all three off. Each dot is a button.

import { memo, useMemo } from "react";
import type { Issue } from "@/lib/api";
import { CENTER, OUTER, RINGS, SIZE, glowDelay, layout, point, type RadarDot } from "@/lib/radar";

const keyOf = (issue: Issue) => `${issue.repo}#${issue.number}`;
const PAD = 72;

function label(dot: RadarDot<Issue>): string {
  const { issue } = dot;
  return [
    issue.title,
    `${issue.repo} #${issue.number}`,
    issue.language ?? "other language",
    issue.tier,
    issue.held_by_you ? "your pick" : issue.availability_label,
    issue.fit !== null ? `${issue.fit}% fit` : null,
    dot.today ? "opened today" : null,
  ]
    .filter(Boolean)
    .join(", ");
}

const Dots = memo(function Dots({
  dots,
  selected,
  onSelect,
}: {
  dots: RadarDot<Issue>[];
  selected: string | null;
  onSelect(issue: Issue): void;
}) {
  return (
    <g>
      {dots.map((dot) => {
        const key = keyOf(dot.issue);
        const chosen = key === selected;
        const choose = () => onSelect(dot.issue);
        return (
          <g
            key={key}
            role="button"
            tabIndex={0}
            aria-label={label(dot)}
            aria-pressed={chosen}
            className="radar-dot cursor-pointer"
            onClick={choose}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                choose();
              }
            }}
          >
            {/* A larger, invisible target than the mark itself. */}
            <circle cx={dot.x} cy={dot.y} r={Math.max(dot.r + 5, 11)} fill="transparent" />
            <circle
              className="radar-glow"
              cx={dot.x}
              cy={dot.y}
              r={dot.r + 6}
              style={{ animationDelay: `${glowDelay(dot.angle)}s` }}
            />
            {dot.today ? <circle className="radar-pulse" cx={dot.x} cy={dot.y} r={dot.r + 4} /> : null}
            <circle
              cx={dot.x}
              cy={dot.y}
              r={dot.r}
              fill={dot.free ? "var(--amber)" : "var(--radar-dark)"}
              stroke={dot.free ? "var(--radar-dark)" : "var(--amber)"}
              strokeWidth={dot.free ? 1 : 2.5}
            />
            <circle
              className={chosen ? "radar-chosen" : "radar-focus"}
              cx={dot.x}
              cy={dot.y}
              r={dot.r + 5}
              fill="none"
              stroke="var(--ink)"
              strokeWidth={2}
            />
          </g>
        );
      })}
    </g>
  );
});

export function IssueRadar({
  issues,
  selected,
  onSelect,
  now,
}: {
  issues: Issue[];
  selected: string | null;
  onSelect(issue: Issue): void;
  now: Date;
}) {
  const { dots, slices } = useMemo(() => layout(issues, now), [issues, now]);
  const free = dots.filter((d) => d.free).length;
  const today = dots.filter((d) => d.today).length;
  // The beam's tail, 30 degrees behind its leading edge.
  const [tailX, tailY] = point(-Math.PI / 6, OUTER + 6);

  return (
    <figure className="flex flex-col gap-3">
      <svg
        viewBox={`${-PAD} ${-PAD / 2} ${SIZE + PAD * 2} ${SIZE + PAD}`}
        className="mx-auto h-auto w-full max-w-[640px] touch-manipulation"
        role="group"
        aria-labelledby="radar-caption"
      >
        <circle cx={CENTER} cy={CENTER} r={OUTER + 6} fill="var(--surface)" stroke="var(--line)" />
        {RINGS.map(([name, r]) => (
          <circle key={name} cx={CENTER} cy={CENTER} r={r} fill="none" stroke="var(--line)" strokeWidth={1.5} />
        ))}
        {slices.length > 1
          ? slices.map((s) => {
              const [x, y] = point(s.start, OUTER + 6);
              return <line key={s.label} x1={CENTER} y1={CENTER} x2={x} y2={y} stroke="var(--line)" />;
            })
          : null}
        {/* The beam trails behind its leading edge, which starts at the top and turns clockwise. */}
        <g className="radar-beam" aria-hidden="true">
          <path
            d={`M${CENTER} ${CENTER}L${tailX} ${tailY}A${OUTER + 6} ${OUTER + 6} 0 0 1 ${CENTER} ${CENTER - OUTER - 6}Z`}
            fill="var(--amber)"
            fillOpacity={0.12}
          />
          <line x1={CENTER} y1={CENTER} x2={CENTER} y2={CENTER - OUTER - 6} stroke="var(--amber)" strokeOpacity={0.6} strokeWidth={2} />
        </g>
        {RINGS.map(([name, r]) => (
          <text
            key={name}
            x={CENTER + 6}
            y={CENTER - r + 16}
            aria-hidden="true"
            className="fill-ink-2 text-[13px]"
            stroke="var(--surface)"
            strokeWidth={4}
            paintOrder="stroke"
          >
            {name}
          </text>
        ))}
        {slices.map((s) => {
          const [x, y] = point(s.mid, OUTER + 18);
          const side = Math.sin(s.mid);
          return (
            <text
              key={s.label}
              x={x}
              y={y + 5}
              aria-hidden="true"
              textAnchor={side > 0.25 ? "start" : side < -0.25 ? "end" : "middle"}
              className="fill-ink text-[15px] font-semibold"
            >
              {s.label}
            </text>
          );
        })}
        <Dots dots={dots} selected={selected} onSelect={onSelect} />
      </svg>
      <figcaption id="radar-caption" className="flex flex-col gap-2 text-sm text-ink-2">
        <span>
          Radar of {dots.length} {dots.length === 1 ? "issue" : "issues"}, {free} free
          {today ? `, ${today} opened today` : ""}. Slices are languages, rings are levels.
        </span>
        <span className="flex flex-wrap gap-x-4 gap-y-1" aria-hidden="true">
          <span className="flex items-center gap-1.5">
            <svg width="14" height="14" viewBox="0 0 14 14">
              <circle cx="7" cy="7" r="5" fill="var(--amber)" stroke="var(--radar-dark)" />
            </svg>
            Free
          </span>
          <span className="flex items-center gap-1.5">
            <svg width="14" height="14" viewBox="0 0 14 14">
              <circle cx="7" cy="7" r="4.5" fill="var(--radar-dark)" stroke="var(--amber)" strokeWidth="2.5" />
            </svg>
            Taken or likely taken
          </span>
          <span>Bigger dot: better fit</span>
          <span>Ring: opened today</span>
        </span>
      </figcaption>
    </figure>
  );
}
