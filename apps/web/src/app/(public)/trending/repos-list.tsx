import Link from "next/link";
import type { TrendingRepo, TrendingRepos } from "@/lib/public";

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

function href(window: string, language: string) {
  const params = new URLSearchParams();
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

export function TrendingRepoList({ data }: { data: TrendingRepos | null }) {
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
              href={href(key, language)}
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
              href={href(window, "")}
              aria-current={language === "" ? "page" : undefined}
              className={`rounded-md px-2 py-1 ${language === "" ? "bg-surface font-semibold" : "text-ink-2"}`}
            >
              All languages
            </Link>
            {data.languages.map((name) => (
              <Link
                key={name}
                href={href(window, name)}
                aria-current={language === name ? "page" : undefined}
                className={`rounded-md px-2 py-1 ${language === name ? "bg-surface font-semibold" : "text-ink-2"}`}
              >
                {name}
              </Link>
            ))}
          </nav>
        ) : null}
      </div>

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
                    <a href={r.url ?? `https://github.com/${r.repo}`} className="font-mono font-semibold hover:underline">
                      {r.repo}
                    </a>
                    <span className="text-sm">
                      <span className="font-semibold text-good">+{number.format(r.stars_gained)} stars</span>
                      <span className="text-ink-2"> · score {r.score}</span>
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
          {data.tracking_since ? ` since ${shortDate(data.tracking_since)}` : ""}. Updated {ago(data.computed_at)}.
          Score: stars gained 50%, forks gained 20%, commits this week 20%, good first issues and help wanted
          10%.
        </p>
      ) : null}
    </section>
  );
}
