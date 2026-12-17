// Pure helpers for the Home dashboard, kept here so the node tests can check them.

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** "just now", "5 minutes ago", "3 hours ago", "2 days ago". */
export function ago(iso: string, now: Date): string {
  const minutes = Math.max(0, Math.round((now.getTime() - new Date(iso).getTime()) / 60_000));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${plural(minutes, "minute")} ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${plural(hours, "hour")} ago`;
  return `${plural(Math.round(hours / 24), "day")} ago`;
}

export type Since = { issues: number; updates: number; xp: number };

/** The one line under the greeting: what is new since the last visit. */
export function sinceLine(since: string | null, now: Date, found: Since): string {
  if (!since) return "Welcome. Your picks for today are below.";
  const parts = [
    found.issues ? `${plural(found.issues, "issue")} with new activity` : "",
    found.updates ? `${plural(found.updates, "update")} for you` : "",
    found.xp ? `+${found.xp} XP` : "",
  ].filter(Boolean);
  const when = ago(since, now);
  if (!parts.length) return `Nothing new since your last visit ${when}.`;
  return `Since your last visit ${when}: ${parts.join(", ")}.`;
}

export type LevelInfo = {
  number: number;
  name: string;
  xp: number;
  floor: number;
  next_at: number | null;
  next_name: string | null;
};

/** How far through the current level, 0 to 100, and the XP still to go. */
export function levelProgress(level: LevelInfo): { percent: number; toGo: number } {
  if (level.next_at === null) return { percent: 100, toGo: 0 };
  const span = level.next_at - level.floor;
  const done = Math.min(Math.max(level.xp - level.floor, 0), span);
  return { percent: Math.round((done / span) * 100), toGo: level.next_at - level.xp };
}

const STRENGTH: Record<string, number> = { learning: 1, medium: 2, strong: 3 };

/** Up to `max` skills for the mini radar, strongest first, languages before the rest on ties. */
export function skillAxes(
  skills: { kind: string; name: string; level: string }[],
  max = 6,
): { name: string; value: number }[] {
  const order = (kind: string) => (kind === "languages" ? 0 : kind === "frameworks" ? 1 : 2);
  return [...skills]
    .sort(
      (a, b) =>
        (STRENGTH[b.level] ?? 0) - (STRENGTH[a.level] ?? 0) ||
        order(a.kind) - order(b.kind) ||
        a.name.localeCompare(b.name),
    )
    .slice(0, max)
    .map((s) => ({ name: s.name, value: STRENGTH[s.level] ?? 1 }));
}

/** The points of the radar polygon: axis i at angle 2πi/n from the top, radius value/3 of r. */
export function radarPoints(values: number[], cx: number, cy: number, r: number): [number, number][] {
  const n = values.length;
  return values.map((v, i) => {
    const angle = (Math.PI * 2 * i) / n;
    const len = (v / 3) * r;
    return [Number((cx + len * Math.sin(angle)).toFixed(2)), Number((cy - len * Math.cos(angle)).toFixed(2))];
  });
}

/** The newest few pull requests, by when they were opened. */
export function recentFirst<T extends { opened_at: string | null }>(items: T[], n = 3): T[] {
  return [...items]
    .sort((a, b) => (b.opened_at ?? "").localeCompare(a.opened_at ?? ""))
    .slice(0, n);
}

/** Notifications from the last day: what tomorrow's digest email would hold. */
export function forDigest<T extends { created_at: string }>(items: T[], now: Date): T[] {
  const dayAgo = now.getTime() - 24 * 60 * 60 * 1000;
  return items.filter((n) => new Date(n.created_at).getTime() >= dayAgo);
}
