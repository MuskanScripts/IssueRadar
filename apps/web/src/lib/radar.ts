// Where each issue sits on the Explore radar. Slices are languages, rings are levels
// (Beginner inside, Pro outside), and a dot's place comes from a hash of its repo and
// number, so the same issue lands on the same spot every time the radar draws.

export type RadarIssue = {
  repo: string;
  number: number;
  language: string | null;
  tier: string;
  availability: string;
  held_by_you: boolean;
  fit: number | null;
  opened_at: string | null;
};

export type RadarDot<T extends RadarIssue = RadarIssue> = {
  issue: T;
  x: number;
  y: number;
  r: number;
  // Clockwise from the top, 0 to 2π; the beam passes the dot at angle / 2π of its turn.
  angle: number;
  free: boolean;
  today: boolean;
};

export type RadarSlice = { label: string; start: number; end: number; mid: number };

export const SIZE = 640;
export const CENTER = SIZE / 2;
export const OUTER = 292;
// Each level's band, from the centre out. The three cover about the same area, so an
// inner ring is as roomy as an outer one.
export const BANDS: Record<string, [number, number]> = {
  beginner: [34, 168],
  intermediate: [176, 236],
  pro: [244, OUTER],
};
export const RINGS: [string, number][] = [
  ["Beginner", 172],
  ["Intermediate", 240],
  ["Pro", OUTER],
];
export const MAX_SLICES = 8;
export const SWEEP_SECONDS = 6;
const MIN_GAP = 3;
const TRIES = 24;

/** A number from 0 up to 1 that is always the same for the same text (FNV-1a, then mixed). */
export function hash(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  // FNV alone leaves texts that differ in the last letter a fixed step apart; this spreads them.
  h = Math.imul(h ^ (h >>> 16), 0x85ebca6b);
  h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35);
  h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
}

const languageOf = (issue: RadarIssue) => (issue.language ?? "other").toLowerCase();

/**
 * The busiest languages get a slice each; the rest share one called other. A slice's width
 * follows how many issues it holds, but never less than half an even share, so a crowded
 * language has room and a quiet one stays readable.
 */
export function slices(issues: RadarIssue[]): RadarSlice[] {
  const counts = new Map<string, number>();
  for (const issue of issues) counts.set(languageOf(issue), (counts.get(languageOf(issue)) ?? 0) + 1);
  const ranked = [...counts.entries()]
    .filter(([name]) => name !== "other")
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([name]) => name);
  const named = ranked.length + (counts.has("other") ? 1 : 0) > MAX_SLICES ? ranked.slice(0, MAX_SLICES - 1) : ranked;
  const labels = named.length < counts.size ? [...named, "other"] : named;
  const sizes = new Map(labels.map((label) => [label, 0]));
  for (const [name, count] of counts) {
    const label = sizes.has(name) ? name : "other";
    sizes.set(label, (sizes.get(label) ?? 0) + count);
  }
  const floor = issues.length / Math.max(labels.length, 1) / 2;
  const weights = labels.map((label) => Math.max(sizes.get(label) ?? 0, floor));
  const sum = weights.reduce((a, b) => a + b, 0);
  let start = 0;
  return labels.map((label, i) => {
    const end = i === labels.length - 1 ? Math.PI * 2 : start + (weights[i] / sum) * Math.PI * 2;
    const slice = { label, start, end, mid: (start + end) / 2 };
    start = end;
    return slice;
  });
}

/** True when the issue was opened on the same local day as now. */
export function openedToday(opened: string | null, now: Date): boolean {
  if (!opened) return false;
  const at = new Date(opened);
  return (
    at.getFullYear() === now.getFullYear() && at.getMonth() === now.getMonth() && at.getDate() === now.getDate()
  );
}

/** A better fit draws a bigger dot: radius 4 at 0%, 10 at 100%. */
export function dotRadius(fit: number | null): number {
  return 4 + (Math.min(Math.max(fit ?? 30, 0), 100) / 100) * 6;
}

export function point(angle: number, radius: number): [number, number] {
  return [CENTER + radius * Math.sin(angle), CENTER - radius * Math.cos(angle)];
}

/**
 * Places every issue. Each one tries up to TRIES spots, all picked from its own seed,
 * and takes the first that does not overlap a dot already placed, or the roomiest one.
 * Issues are placed in a fixed order (by key), so the result does not depend on sort.
 */
export function layout<T extends RadarIssue>(issues: T[], now: Date): { dots: RadarDot<T>[]; slices: RadarSlice[] } {
  const parts = slices(issues);
  const sliceOf = new Map(parts.map((s) => [s.label, s]));
  const other = sliceOf.get("other");
  const order = [...issues].sort((a, b) => {
    const ka = `${a.repo}#${a.number}`;
    const kb = `${b.repo}#${b.number}`;
    return ka < kb ? -1 : ka > kb ? 1 : 0;
  });
  const placed: RadarDot<T>[] = [];
  for (const issue of order) {
    const slice = sliceOf.get(languageOf(issue)) ?? other ?? parts[0];
    const [inner, outer] = BANDS[issue.tier] ?? BANDS.intermediate;
    const r = dotRadius(issue.fit);
    const key = `${issue.repo}#${issue.number}`;
    // The first spot with room, or failing that the one with the most room.
    let best: [number, number, number] = [0, 0, 0];
    let room = -Infinity;
    for (let attempt = 0; attempt < TRIES && room < MIN_GAP; attempt++) {
      // Keep dots off the slice lines and inside their band.
      const angle = slice.start + (slice.end - slice.start) * (0.08 + 0.84 * hash(`${key}:a${attempt}`));
      const radius = inner + r + (outer - inner - 2 * r) * hash(`${key}:r${attempt}`);
      const [x, y] = point(angle, radius);
      let gap = Infinity;
      for (const d of placed) gap = Math.min(gap, Math.hypot(d.x - x, d.y - y) - d.r - r);
      if (gap > room) {
        room = gap;
        best = [x, y, angle];
      }
    }
    placed.push({
      issue,
      x: best[0],
      y: best[1],
      r,
      angle: best[2],
      free: issue.availability === "free" && !issue.held_by_you,
      today: openedToday(issue.opened_at, now),
    });
  }
  // Tab goes round the circle the way the beam does.
  placed.sort((a, b) => a.angle - b.angle);
  return { dots: placed, slices: parts };
}

/** The CSS delay that makes a dot glow when the beam passes it. Negative, so it is in step from the start. */
export function glowDelay(angle: number): number {
  return Number(((angle / (Math.PI * 2)) * SWEEP_SECONDS - SWEEP_SECONDS).toFixed(3));
}
