import { cookies } from "next/headers";
import Link from "next/link";
import { SignInLink, TrackView } from "@/components/track";
import { signInUrl } from "@/lib/api";
import { levelLabel, publicGet, type Trending, type TrendingRepos } from "@/lib/public";
import { TrendingRepoList, WINDOWS } from "./repos-list";
import { weightQuery } from "./weights";

// Always read the API, which caches for a few minutes in Redis. A second cache here
// kept an empty first ranking for well over its 5 minutes (seen 2026-12-10), so the
// page said "Updated not yet" while the ranking existed.
export const dynamic = "force-dynamic";
export const metadata = {
  title: "Trending",
  description:
    "The public GitHub repos gaining stars fastest today, this week and this month, plus fresh open-source issues nobody has claimed.",
};

const TABS: [string, string][] = [
  ["fresh", "Fresh issues"],
  ["beginner", "Good first issues"],
  ["repos", "Repos on FirstPR"],
  ["merged", "Merged this week"],
];

export default async function TrendingPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | undefined>>;
}) {
  const params = await searchParams;
  const { tab: asked, window: askedWindow, language: askedLanguage } = params;
  // Repositories by default; the issue lists keep their old ?tab= links.
  const showIssues = TABS.some(([key]) => key === asked);
  const tab = showIssues ? (asked as string) : "fresh";
  const window = WINDOWS.some(([key]) => key === askedWindow) ? (askedWindow as string) : "week";
  const language = (askedLanguage ?? "").slice(0, 100);
  // Own weights (?stars=&forks=&commits=&issues=) re-order the same stored list.
  const weights = weightQuery(params);
  const keep = new URLSearchParams(weights);
  if (params.weights === "default") keep.set("weights", "default");
  const query = [new URLSearchParams({ window, language }).toString(), weights].filter(Boolean).join("&");
  // Signed in, the API sends the whole list; a visitor gets the top 10.
  const session = (await cookies()).get("firstpr_session");
  const headers = session ? { Cookie: `firstpr_session=${session.value}` } : undefined;
  const [data, repos] = await Promise.all([
    showIssues ? publicGet<Trending>(`/trending?tab=${tab}`, 0, headers) : Promise.resolve(null),
    showIssues ? Promise.resolve(null) : publicGet<TrendingRepos>(`/trending/repos?${query}`, 0, headers),
  ]);
  const here = `/trending${showIssues ? `?tab=${tab}` : window !== "week" ? `?window=${window}` : ""}`;
  const preview = (showIssues ? data?.preview : repos?.preview) ?? false;
  const total = (showIssues ? data?.total : repos?.total) ?? 0;
  return (
    <main className="flex flex-col gap-5 py-6">
      <TrackView event="trending_viewed" />
      <div>
        <h1 className="text-3xl font-bold">Trending</h1>
        <p className="text-ink-2">
          {showIssues
            ? "Open issues nobody has claimed yet, updated every few minutes."
            : `Public GitHub repos gaining stars fastest, updated every hour.${
                preview ? "" : " Change the weights below to rank them your own way."
              }`}
        </p>
      </div>
      <nav aria-label="Trending views" className="flex flex-wrap gap-4 border-b border-line text-sm font-semibold">
        <Link
          href="/trending"
          aria-current={!showIssues ? "page" : undefined}
          className={`-mb-px border-b-2 pb-2 ${!showIssues ? "border-accent" : "border-transparent text-ink-2"}`}
        >
          Repositories
        </Link>
        <Link
          href="/trending?tab=fresh"
          aria-current={showIssues ? "page" : undefined}
          className={`-mb-px border-b-2 pb-2 ${showIssues ? "border-accent" : "border-transparent text-ink-2"}`}
        >
          Issues
        </Link>
      </nav>
      {!showIssues ? <TrendingRepoList data={repos} keep={keep.toString()} /> : null}
      {showIssues ? (
      <nav aria-label="Trending lists" className="flex flex-wrap gap-2">
        {TABS.map(([key, label]) => (
          <Link
            key={key}
            href={`/trending?tab=${key}`}
            aria-current={tab === key ? "page" : undefined}
            className={`rounded-full border px-3 py-1 text-sm font-semibold ${
              tab === key ? "border-accent bg-accent text-accent-ink" : "border-line bg-surface"
            }`}
          >
            {label}
          </Link>
        ))}
      </nav>
      ) : null}
      {showIssues && data === null ? <p className="text-warn">This list is not available right now.</p> : null}
      {data && (tab === "fresh" || tab === "beginner") ? (
        <ul className="flex flex-col gap-3">
          {data.issues.map((i) => (
            <li key={`${i.repo}#${i.number}`} className="flex flex-col gap-1 rounded-lg border border-line bg-surface p-4">
              <span className="font-mono text-xs text-ink-2">
                {i.repo} #{i.number}
              </span>
              <Link href={`/i/${i.repo}/${i.number}`} className="text-lg font-semibold hover:underline">
                {i.title}
              </Link>
              <span className="text-sm text-ink-2">
                {levelLabel[i.tier]} · {i.time_label}
                {i.language ? ` · ${i.language}` : ""}
                {i.health !== null ? ` · repo health ${i.health}` : ""}
              </span>
            </li>
          ))}
          {data.issues.length === 0 ? <li className="text-ink-2">Nothing here right now.</li> : null}
        </ul>
      ) : null}
      {data && tab === "repos" ? (
        <ul className="grid gap-3 md:grid-cols-2">
          {data.repos.map((r) => (
            <li key={r.repo} className="rounded-lg border border-line bg-surface p-4">
              <p className="font-mono font-semibold">{r.repo}</p>
              {r.description ? <p className="text-sm text-ink-2">{r.description}</p> : null}
              <p className="mt-1 text-sm">
                {r.free_issues} free issue{r.free_issues === 1 ? "" : "s"}
                {r.language ? ` · ${r.language}` : ""}
                {r.health !== null ? ` · health ${r.health}` : ""}
              </p>
            </li>
          ))}
        </ul>
      ) : null}
      {data && tab === "merged" ? (
        <ul className="flex flex-col gap-2">
          {data.merged.map((m) => (
            <li key={`${m.repo}#${m.number}`} className="flex flex-wrap justify-between gap-2 rounded-lg border border-line bg-surface p-3">
              <a href={m.url ?? "#"} className="hover:underline">
                <span className="font-mono text-sm text-ink-2">{m.repo}</span> {m.title}
              </a>
              <span className="text-sm text-ink-2">
                {m.handle ? <Link href={`/u/${m.handle}`} className="underline">@{m.handle}</Link> : "a FirstPR user"}
              </span>
            </li>
          ))}
          {data.merged.length === 0 ? <li className="text-ink-2">Nothing merged through FirstPR this week yet.</li> : null}
        </ul>
      ) : null}
      {preview && total > 0 ? (
        <section className="flex flex-col items-start gap-3 rounded-lg border border-accent bg-surface p-5">
          <h2 className="text-xl font-bold">
            {showIssues ? "See every list in full" : `See all ${total} trending repos`}
          </h2>
          <p className="text-ink-2">
            {showIssues
              ? "You are seeing the first 10. Sign in with GitHub to see every list in full."
              : "You are seeing the top 10. Sign in with GitHub to see the whole list, and rank it your own way: choose how much stars, forks, commits and good first issues count, and save it."}
          </p>
          <SignInLink
            href={signInUrl(here)}
            from="trending"
            className="rounded-md bg-accent px-5 py-3 font-semibold text-accent-ink hover:opacity-90"
          >
            Sign in with GitHub to see more
          </SignInLink>
        </section>
      ) : null}
    </main>
  );
}
