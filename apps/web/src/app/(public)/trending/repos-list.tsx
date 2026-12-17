import Link from "next/link";
import { Suspense } from "react";
import { NewTag, ResultNote } from "@/components/result-note";
import { plural, type NoteContent } from "@/lib/notes";
import type { RankChange, TrendingRepo, TrendingRepos } from "@/lib/public";
import { sharesText } from "@/lib/weights";
import { WeightsPanel } from "./weights-panel";
import { WEIGHT_ITEMS } from "./weights";

export const WINDOWS: [TrendingRepos["window"], string, number][] = [
  ["day", "Today", 1],
  ["week", "This week", 7],
  ["month", "This month", 30],
];

const number = new Intl.NumberFormat("en");

function ago(iso: string | null) {
  if (!iso) return "not yet";
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  return hours < 48 ? `${hours} h ago` : `${Math.round(hours / 24)} days ago`;
}

function shortDate(iso: string) {
  return new Date(iso).toLocaleDateString("en", { month: "short", day: "numeric", timeZone: "UTC" });
}

/** A window and language link that keeps the visitor's own weights (`keep`). */
function href(window: string, language: string, keep = "") {
  const params = new URLSearchParams(keep);
  if (window !== "week") params.set("window", window);
  if (language) params.set("language", language);
  const query = params.toString();
  return query ? `/trending?${query}` : "/trending";
}

/** What the gain was measured over, said plainly when history is still short. */
function measured(repo: TrendingRepo, days: number) {
  if (repo.method === "new") return `new repo, created ${shortDate(repo.since)}`;
  const windowStart = Date.now() - days * 86_400_000;
  // Allow an hour of slack: snapshots are taken on the hour.
  if (new Date(repo.since).getTime() > windowStart + 3_600_000) {
    return `measured since ${shortDate(repo.since)}`;
  }
  return null;
}

/** What the last hourly update changed: "Updated 12 min ago · 8 changes", counts and details. */
export function changeNote(updated: string | null, change: RankChange | null): NoteContent {
  const when = `Updated ${ago(updated)}`;
  if (!change) return { title: when };
  if (change.first_run) return { title: `${when} · first ranking of ${plural(change.entered, "repo", "repos")}` };
  const total = change.entered + change.left + change.moved;
  return {
    title: `${when} · ${change.nothing ? "nothing changed" : plural(total, "change", "changes")}`,
    // Runs from before the counts were kept have none.
    counts:
      change.before || change.after
        ? `Before: ${plural(change.before, "repo", "repos")} → After: ${change.after}`
        : undefined,
    details: [
      change.entered ? `${change.entered} new in the list` : null,
      change.left ? `${change.left} left the list` : null,
      change.moved ? `${change.moved} moved up or down` : null,
    ].filter((line): line is string => line !== null),
  };
}

/** The score as a bar: it compares repos within this list, so it is a rank, not a grade. */
function ScoreBar({ score }: { score: number }) {
  const value = Math.max(0, Math.min(100, score));
  return (
    <span className="flex items-center gap-2 text-xs text-ink-2" title="Rank score: compares repos within this list">
      <span
        role="meter"
        aria-label="Rank score"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={value}
        className="block h-1.5 w-20 overflow-hidden rounded-full bg-line"
      >
        <span className="block h-full rounded-full bg-accent" style={{ width: `${value}%` }} />
      </span>
      <span className="tabular-nums">{value}</span>
    </span>
  );
}

export function TrendingRepoList({ data, keep = "" }: { data: TrendingRepos | null; keep?: string }) {
  const current = WINDOWS.find(([key]) => key === data?.window) ?? WINDOWS[1];
  const [window, , days] = current;
  const language = data?.language ?? "";
  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <nav aria-label="Time window" className="flex gap-2">
          {WINDOWS.map(([key, label]) => (
            <Link
              key={key}
              href={href(key, language, keep)}
              aria-current={window === key ? "page" : undefined}
              className={`rounded-full border px-3 py-1 text-sm font-semibold ${
                window === key ? "border-accent bg-accent text-accent-ink" : "border-line bg-surface"
              }`}
            >
              {label}
            </Link>
          ))}
        </nav>
        {data && data.languages.length ? (
          <nav aria-label="Language" className="flex flex-wrap gap-1 text-sm">
            <Link
              href={href(window, "", keep)}
              aria-current={language === "" ? "page" : undefined}
              className={`rounded-md px-2 py-1 ${language === "" ? "bg-surface font-semibold" : "text-ink-2"}`}
            >
              All languages
            </Link>
            {data.languages.map((name) => (
              <Link
                key={name}
                href={href(window, name, keep)}
                aria-current={language === name ? "page" : undefined}
                className={`rounded-md px-2 py-1 ${language === name ? "bg-surface font-semibold" : "text-ink-2"}`}
              >
                {name}
              </Link>
            ))}
          </nav>
        ) : null}
      </div>

      {data && data.tracked && !data.preview ? (
        <Suspense fallback={null}>
          <WeightsPanel key={JSON.stringify(data.weights)} data={data} />
        </Suspense>
      ) : null}

      {data && data.tracked ? <ResultNote note={changeNote(data.computed_at, data.change)} /> : null}

      {data === null ? <p className="text-warn">Trending is not available right now.</p> : null}
      {data && data.repos.length === 0 ? (
        <p className="text-ink-2">
          {data.tracked === 0
            ? "Trending is collecting its first data from GitHub. Check back in an hour."
            : "Nothing has gained stars in this window yet. Try another window or language."}
        </p>
      ) : null}

      {data && data.repos.length ? (
        <ol className="flex flex-col gap-3">
          {data.repos.map((r) => {
            const note = measured(r, days);
            const good = (r.good_first_issues ?? 0) + (r.help_wanted ?? 0);
            return (
              <li key={r.repo} className="flex gap-3 rounded-lg border border-line bg-surface p-4">
                <span className="w-8 shrink-0 pt-1 text-right font-mono text-lg font-bold text-ink-2">{r.rank}</span>
                {r.avatar_url ? (
                  // eslint-disable-next-line @next/next/no-img-element -- small GitHub avatar
                  <img src={r.avatar_url} alt="" width={36} height={36} className="h-9 w-9 shrink-0 rounded-md" />
                ) : null}
                <div className="flex min-w-0 flex-1 flex-col gap-1">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="flex min-w-0 flex-wrap items-center gap-2">
                      <a href={r.url ?? `https://github.com/${r.repo}`} className="min-w-0 break-all font-mono font-semibold hover:underline">
                        {r.repo}
                      </a>
                      {r.new ? <NewTag /> : null}
                    </span>
                    <span className="flex items-center gap-3 text-sm">
                      <span className="font-semibold text-good">+{number.format(r.stars_gained)} stars</span>
                      <ScoreBar score={r.score} />
                    </span>
                  </div>
                  {r.description ? <p className="text-sm text-ink-2">{r.description}</p> : null}
                  <p className="flex flex-wrap gap-x-3 text-sm text-ink-2">
                    {r.language ? <span>{r.language}</span> : null}
                    <span>{number.format(r.stars)} stars</span>
                    {r.forks_gained ? <span>+{number.format(r.forks_gained)} forks</span> : null}
                    {r.commits_week ? <span>{r.commits_week} commits this week</span> : null}
                    {note ? <span>{note}</span> : null}
                  </p>
                  <p className="flex flex-wrap gap-2 text-sm">
                    {good ? (
                      <a
                        href={`https://github.com/${r.repo}/issues?q=${encodeURIComponent(
                          'is:issue is:open label:"good first issue","help wanted"',
                        )}`}
                        className="rounded-full border border-line px-2 py-0.5 hover:underline"
                      >
                        {good} good issue{good === 1 ? "" : "s"} to start with
                      </a>
                    ) : null}
                    {r.in_catalogue ? (
                      <Link href="/explore" className="rounded-full border border-accent px-2 py-0.5 text-accent hover:underline">
                        Its issues are on FirstPR
                      </Link>
                    ) : null}
                  </p>
                </div>
              </li>
            );
          })}
        </ol>
      ) : null}

      {data && data.tracked ? (
        <p className="text-xs text-ink-2">
          Ranked from {number.format(data.tracked)} public repos FirstPR follows on GitHub
          {data.tracking_since ? ` since ${shortDate(data.tracking_since)}` : ""}.{" "}
          {data.custom && data.weights_applied ? "Rank score with your weights: " : "Rank score: "}
          {sharesText(WEIGHT_ITEMS, data.custom && data.weights_applied ? data.weights : data.default_weights)}. It
          compares repos within this list, so the same repo can score differently tomorrow.
        </p>
      ) : null}
    </section>
  );
}
