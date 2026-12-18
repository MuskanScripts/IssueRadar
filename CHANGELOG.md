# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[semantic versioning](https://semver.org/).

## [Unreleased]

### Changed

- The engine moved from `src/issueradar` to `packages/core/src/issueradar`. The `firstpr` package on PyPI, the GitHub Action and the Docker image are built from it exactly as before; the wheel has the same files.

### Added

- Radar and Insights pages. `/radar` charts the skills your tracked pull requests show, by language or by kind of change: 20 points per merged pull request and 5 per open one, up to 100, now against 3 months ago (dashed), with a breakdown of score and pull request count. "Where to grow next" suggests up to three free issues from your weakest skills, each from a different repo, and says why. `/insights` shows pull requests opened per month for 12 months, median time to merge, the repos you worked in by language and how fast they reply, with "Not enough data" where there is none. Every chart has a text summary and a table view. Both read stored data only, never GitHub. `GET /me/radar`, `GET /me/insights`.
- Repository pages. `/repos` browses the catalogue with search (name, language or description), language, minimum health and sort by health, stars or open good issues. `/repos/[owner]/[name]` shows the name, description, stars, forks and language with Follow and Open on GitHub; health 0-100 with each part as a bar (first reply time, outside pull requests accepted, recent commits, pull request backlog, contributing guide) and "Not enough data" where a part has none, plus how to run the tests; commits per week for 12 weeks as a bar chart with a text summary for screen readers, hover values and a table view; and the issues you could take, best fit first. `/my-repos` (was `/repos`) lists followed repos and the repos you contributed to, from your tracked pull requests. `/repositories` now redirects to `/repos`. The worker saves a profile per repo after each sync (migration 0018), and the engine reads 12 weeks of commits from GitHub's participation stats during its health refresh. `GET /repos/{owner}/{name}`.
- "Work on my computer" commands built from your setup: go to your projects folder, clone your fork (HTTPS, SSH or GitHub CLI), check out the branch, add the upstream remote and set your commit name and email for that repo; then install, run the tests, open your editor, and commit with the template `Fix #N: <what you changed>` (with `-s` when the repo asks for sign-off) and push. PowerShell on Windows, bash elsewhere. Install and test commands come from the repo's own files (CONTRIBUTING first, then pyproject.toml, requirements.txt, package.json with its lockfile, Cargo.toml, go.mod); when they are unclear the page says "Check CONTRIBUTING" instead of guessing, and Windows users are warned when a command needs make. Tabs switch the system and clone method (arrow keys work), and each block has a Copy button that says Copied. The workspace page also shows "Before you code" (rules from CONTRIBUTING, or the issue's checklist), time on this issue and commits pushed. The sync stores the commands with each issue card (migration 0017). `GET /workspaces/{id}/local`.
- Trending repos now rotate, so there is always something new. Once the 50 trending slots are full, each day 2 new trending repos join and the 2 trending repos with the lowest health leave. A repo someone keeps (adds to My Repositories) never leaves this way, nor does one that joined in the last 3 days. The swap count is a setting (`FIRSTPR_TRENDING_CATALOGUE_ROTATE_PER_DAY`). The Repositories page is no longer "coming soon": it lists every catalogue repo healthiest first, marks new repos with a "New repo" tag and the 2 that leave at the next swap with "Leaving next", and has Keep and Stop keeping on every repo, plus views (All, New, Leaving next, Trending, Kept by you) and search. Explore issues from a new repo carry the same "New repo" tag. `GET /catalogue`.
- `/setup`, "Get ready to contribute": a one-time form shown before the first Start working and linked from Settings. It never asks for a password or a token. 1) GitHub access: on click, reads the app's installation and says whether FirstPR may fork, create branches and open a pull request, with a link to the app's settings (or the install page) and Check again. 2) Commit identity: name, and the GitHub no-reply address (recommended), the public email, or another. 3) Computer: system, clone method (HTTPS, SSH, GitHub CLI), projects folder and editor. 4) Start working default (ask, Codespace, my computer) and the branch name pattern (default `firstpr/{number}-{title}`, with `{title}` and `{login}`), which the worker now uses for new branches. Stored per user (migration 0016). Every field is checked and its message shows next to it; Save says what changed in the result note. `GET`/`PUT /me/setup`, `POST /me/setup/access`.
- Issue page upgrades. "Why it suits you" is now two clearly labelled panels: Facts (labels, maintainer reply time, outside pull requests accepted, last push, and your own level and merged work in the language) and Estimates (time, likely files, fit score with its parts). The engine keeps the numbers behind repo health, and the worker stores them on each issue card (migration 0015); repos not enriched yet say "Not measured yet". The page shows "Checked N minutes ago on GitHub" with a Check now button (`POST /issues/{owner}/{name}/{number}/check`) that reads the issue with your own token and says what changed in the result note; a check from the last minute is reused. Up to three similar issues you could take sit beside the page (`GET .../similar`), loaded on their own. "Why we think it is free", "How hard it looks" and "What to do first" are unchanged.
- A rebuilt Home dashboard. Under the greeting, one line says what is new since your last visit (issues with new activity, updates for you, XP earned). Four cards show merged PRs, open PRs, the streak, and your level with an XP bar; `GET /me/progress` now returns `level` from named levels by total XP (Newcomer to Maintainer-ready). The three picks are compact cards with the slot name, repo, title, labels, time, one reason and a button. Below them: the top 5 trending repos this week, a mini skill chart linking to Radar, your three most recent pull requests, and a preview of today's digest. Every card loads on its own with its own error and Try again, and each has an empty state that says what to do next.
- Three daily picks instead of one: a best match (highest fit at your level and stack), a quick win (under an hour, beginner or docs/tests, healthy repo) and a stretch (one level up, or a language next to one you know). One day's picks never share a repo, never include an issue you dismissed, and still hold each issue for 48 hours so nobody else gets it. The three are chosen together so one slot does not take the only repo another could use. A slot with no good candidate says so instead of showing a poor fit. Each pick keeps its "why we picked this" reasons, led by why it is in its slot, and each slot has its own three swaps a day. Holds store their slot (migration 0014); an issue held because you started working on it outside the picks is not counted as one. `GET /me/today` returns `picks`, and `POST /me/today/another` takes `{"slot": ...}`. The home page shows the three as cards.
- Explore has a Radar view next to List and Table, kept in the page address. Each issue is a dot placed by language (slices) and level (rings, Beginner inside), amber when free and dark with an amber ring when taken, bigger for a better fit. Dots keep their place between visits. A beam sweeps round every 6 seconds and lights each dot as it passes, and issues opened today pulse; all of it is CSS and stops for people who ask for less motion. Every dot is a labelled button reachable by Tab; choosing one shows its card beside the radar, or below it on a phone. The radar uses the same filters as the list and draws up to 300 issues, so `GET /issues` now takes `limit` up to 300 and returns `opened_at`.
- The start of the hosted platform in `apps/`: a FastAPI app with a health check, an Arq worker, a Next.js web app, a Caddy proxy and a Compose file that runs them together.
- Import rules (`.importlinter`) checked in CI.
- Platform sign-in with GitHub: a GitHub App user-authorization flow with state and PKCE, encrypted GitHub tokens, server-side sessions behind an HTTP-only cookie, CSRF checks on writes, token refresh, and a reconnect banner when GitHub access stops working. The web app has a sign-in button, a signed-in area and a profile page with Sign out.
- Platform sync: the worker syncs the shared catalogue (seeded from the starter packs) with the GitHub App's installation token, and repos only one person watches with that person's own token. GitHub webhooks are checked, stored once and handled by the worker. People can watch public repos through `/api/v1/me/watches`; admins get a sync overview at `/admin`. Shared platform code moved to `packages/platform`.
- The engine's GitHub client takes an optional `cache_identity`, so ETags keep working when a token rotates.
- Platform daily pick: three-step onboarding (level, skills, starter packs), a fit score per user and issue built from the engine's scores, and one issue a day held for 48 hours with "Show me another" (3 a day). Two people never hold the same issue. Explore has filters, best fit / recently active / shuffled order, cursor paging and a Refresh button; the issue page explains why an issue is free and checks GitHub live when the data is old. Every recommendation and what the user did with it is logged. Later features show as "Coming soon" with an "I want this" button.
- Platform workspaces: Start working on an issue forks the repo to the user's account, brings the fork up to date, creates a branch and starts a Codespace (15-minute idle timeout, deleted by GitHub after 7 days), with the steps shown live. A Codespace that cannot start falls back to clone instructions. "I finished" shows the pushed commits and files, and Create pull request opens it with a prefilled title and body, only on the user's click, or hands over GitHub's own filled-in form when the app cannot open it. At most 3 open pull requests, and an optional practice repo for the first one.
- Platform PR tracker and notifications: the worker works out the status of each user's pull requests with the engine's tracker (every 2 hours, a few seconds after a webhook, or on Check now) and turns changes into notifications. My PRs puts what needs you first and drafts a nudge for quiet ones. A bell shows unread notifications live. Email through Resend: merged, changes requested and workspace problems straight away, the rest in a daily digest only when something changed, with one-click unsubscribe and a master switch in Settings. The engine's PR discovery can search public repos only.
- Platform progress: XP for accepted work only (merged, approved, practice), paid once per event even when webhooks repeat; six badges; active minutes from site heartbeats (visible tab, used in the last 2 minutes), Codespace running time minus the idle timeout, and pushed commits, all on the user's own calendar days; streaks with one free freeze a week; an activity calendar on Home (17 weeks), Progress and Profile (a year); a fuller profile with a public/private switch. Leaderboard and Paths moved under a More menu.
- Platform public pages: an intro page with live numbers, a stack picker with three real issues and a locked fourth, merged this week and questions; Trending with four tabs; issue previews and public profiles with link-preview images; a sitemap and robots.txt. Public API answers are cached and rate-limited per IP. An optional PostHog funnel from the intro page to the first merged pull request.
- Platform launch: maintainers can opt a repo out with `.github/firstpr.yml`; invite-only sign-in for testers; Delete my account; Sentry error reports from the API, worker and browser; Prometheus metrics behind a token, with alert rules; security headers and a CSP; a feedback link and a page for maintainers. Deploy with a Render Blueprint (`render.yaml`) or on one server with `compose.prod.yaml` and automatic HTTPS; `scripts/backup.sh` dumps both databases. Guide in `docs/deploy.md`.
- Global Trending: the Trending page now ranks public GitHub repos by how fast they are gaining stars today, this week and this month, overall or per language, the same for everyone. Candidates come from GitHub search once a day; their stars, forks, good first issues and recent commits are read every hour and saved as snapshots. The score weighs stars gained 50%, forks gained 20%, recent commits 20% and good first issues 10%, normalised on a log scale. Trending repos with beginner issues join the catalogue a few a day, so Explore and the daily picks grow beyond the starter packs.
- One rule for the shared catalogue (`firstpr_platform/promote.py`): starter packs and admin repos stay; repos people add on My repos join when they clear the bar (health 75+, 3 or more free issues, not archived, not opted out); trending repos join on a 7-day trial and are retired with weak community repos if they still fail the bar. My repos shows each repo's health, reasons and whether it is on Trending.
- Trending says what each hourly update changed ("3 new, 2 left, 5 moved", or "Nothing changed"), shows the score as a bar labelled a rank score, and wraps long repo names on phones. The page reads the API directly instead of keeping its own copy, which had shown an empty first ranking for too long.
- The Radar dashboard has a Refresh button that syncs the watched repos in the background and says how many issues are new, updated and closed.
- Platform layout: signed-in pages sit in a new frame with a left sidebar (Home, Explore Issues, Repositories, Trending, My Repositories, Radar, Progress, Daily Digest, My PRs, My Work, Leaderboard, Learning Paths; 240px on desktop, above the page on phones) and a top bar with search ("/" focuses it), the notifications bell with an unread dot, a light/dark switch remembered in the browser, and an avatar menu with Profile, Settings and Sign out. Pages not built yet (Repositories, Radar, Daily Digest, Search) open a "Coming soon" page whose "I want this" is counted on the admin page. A "Skip to content" link and a visible focus ring on every theme.
- Platform theme: a violet palette (the #7C6CF0 family), dark first, with a light theme on the top-bar switch. The choice is saved to the account (`PUT /api/v1/me/theme`, migration `0010_theme`) and follows the person to every device; Settings can set it back to the device's own setting. Colours live once as CSS variables behind Tailwind tokens, and link-preview images take theirs from `lib/brand.ts`. `npm test` in `apps/web` checks every text colour at 4.5:1 or better in both themes.
- Platform search: the top-bar box finds issues, repos and people as you type (results after a 200 ms pause, grouped by kind; arrow keys move, Enter opens, Escape closes, "/" focuses it). "See all results" opens `/search` with Issues, Repos and People tabs. `GET /api/v1/search` reads stored data only, never GitHub: issues and repos from the issue cards of the repos the user may see (catalogue and their own watched repos, minus opt-outs), and people with a public profile. On PostgreSQL every word is a prefix match in a full-text index (migration `0011_search`); empty results say what to try next.
- Every refresh and save says what changed, the same way everywhere: a note with a title ("Checked GitHub at 10:42 · 3 changes" or "nothing changed"), a before/after line ("Before: 12 issues → After: 13") and up to three lines for what was added, removed and changed, read out to screen readers. Explore's Refresh and My PRs' Check now save a snapshot when pressed and compare against it once the background sync lands (`GET /api/v1/issues/changes` now returns a `diff`; new `GET /api/v1/me/pulls/changes`). Trending's hourly update reports the list size before and after. Items that came in get a "New" tag until the next refresh. Settings Save uses the same note. One comparison for all of them: `firstpr_platform.changes`. CI now runs `npm test` for the website.
- Explore filters rebuilt to match the single-user dashboard: a search box over titles, repos and labels (press / to jump to it), Level chips, and "More filters" (open on wide screens, closed on phones) with Time and Kind chips, Language, Skill, Updated, a minimum repo health slider, "Less competition" (3 comments or fewer) and "Hide issues that need a proposal first". Chips of one group match any of them; different filters all apply. Every filter lives in the URL, so a link reproduces the view. The server does the filtering (`GET /api/v1/issues` takes repeated `level`, `time` and `kind`, plus `q`, `min_health`, `quiet` and `no_proposal`), and the count of matches updates as you click. Cards show their kind and "Proposal first".
- Explore table view (List / Table, kept in the URL) with Issue, Repository, Level, Time, Health and Fit columns. A header click sorts by that column and a second click flips it; the arrow and `aria-sort` mark the sorted column (`GET /api/v1/issues` takes `sort` = `title`, `repo`, `level`, `time` or `health` and `order` = `asc` or `desc`). Keys in both views: j and k move, o opens, x dismisses, s snoozes for a week, / searches; they do nothing while typing in a field and are listed under the list. Dismiss and snooze are stored per user (table `hidden_issues`, migration `0012_hidden_issues`; `POST /api/v1/me/hidden`, undo with `DELETE /api/v1/me/hidden/{owner}/{name}/{number}`) and hide the issue from Explore and daily picks; each shows a note with Undo.
- Saved views: save the current Explore filters, sort and layout under a name; they are kept with the account (table `saved_views`, migration `0013_saved_views`; `GET`/`POST /api/v1/me/views`, `PATCH` and `DELETE /api/v1/me/views/{id}`), so they survive signing out. Chips under the filters open a view and mark the one showing; each has Edit to rename or delete it. Saving, renaming and deleting show the what-changed note, and a delete can be undone. Names are unique per person, up to 20 views.
- Refresh and Shuffle sit together above the Explore list (one `ListActions` component, ready for the repo pages). Refresh no longer refuses a second press: a check from the last 2 minutes, or a shared catalogue check that is not due yet, is reused (`POST /api/v1/me/refresh` returns `reused`), so pressing it twice in a row says "nothing changed" the second time without asking GitHub again. The note gives new issues, issues closed or taken by someone, issues with new activity, and the before and after totals with the unchanged count. Shuffle keeps the same issues in a random order and says how many of those on screen moved; picking an order or clicking a column sorts again.

### Fixed

- Trending's hourly refresh asked GitHub for 100 repos per GraphQL query, which overran GitHub's time limit and crashed the run on the gateway's HTML answer. It now asks for 25, splits a batch GitHub gives up on, skips a repo that keeps failing, and the engine's GraphQL client retries a non-JSON answer before reporting it. The job now has a 50-minute limit and one try, so a slow run is never doubled.
- A tied or lone trending repo scored 0; it now gets the middle of each tied signal.
- The website catches up a stale or never-synced catalogue when the worker starts, checks pull requests every `FIRSTPR_TRACK_EVERY_MINUTES` (30 locally, where webhooks cannot arrive), and asks before an admin removes a catalogue repo.
- The half-hourly catalogue sync was stopped after 5 minutes every time (scheduled jobs did not get the 30-minute limit) and then started over from the first repo, so a first sync with many repos never finished and Explore stayed empty. A sync now stops by itself after 20 minutes between two repos, saves what it finished, and the next run carries on from there; a run that was killed is carried on too. Two catalogue syncs can no longer run at the same time.
- A GitHub issue with a NUL character in its text (vitejs/vite#21157 has one) failed the whole catalogue sync on PostgreSQL, which cannot store NUL in text columns. Every text column in both databases now drops NUL characters before writing.

## [0.2.0] - 2026-10-03

### Added

- `firstpr pack verify --repo owner/name` checks any repo before it goes into a pack, and the table shows the share of outside PRs accepted.
- A 40-second demo of the dashboard at the top of the README (`docs/media/`), and `web/scripts/record-demo.mjs` to record it again.

### Changed

- All four starter packs are verified with `pack verify` (numbers in RESULTS.md). java-spring drops spring-petclinic; web-react swaps TanStack/query and shadcn-ui for vitest, storybook, react-router, react-hook-form, material-ui and astro; ai-agents-and-mcp swaps google/adk-python for the MCP TypeScript SDK, the MCP inspector, pydantic-ai and openai-agents-python.
- GitHub Actions moved to their Node 24 versions everywhere, including `action.yml` and the template workflow, so runs no longer show the Node 20 deprecation warning.
- Dev tools: pytest up to 9, pytest-cov up to 7, mypy up to 2, rich up to 15; jsdom 30 and the newest `@types/node` 22 for the dashboard.

### Fixed

- The first digest with pull requests lists only open ones, not everything merged or closed in the last day.
- `firstpr pack verify` counts PRs a repo accepted by importing them with a bot (per repo rules), the same way repo health does.
- Re-running the release workflow for a tag that's already released no longer fails.

## [0.1.0] - 2026-10-03

First release: milestones M0 to M6 and M8.

### Added (M8)

- MCP server, `firstpr mcp` over stdio, with read-only `find_issues`, `explain_issue` and `my_prs` tools that return structured results. Optional extra: `firstpr[mcp]`.
- docs/mcp.md and ADR 0020.

### Added (M6)

- GitHub Action (`action.yml`) and the template repo files in `template/`: a daily scheduled digest with the database kept in the Actions cache.
- `firstpr daily` (sync, your pull requests, digest), `watch add --file` and `--exact`, and the digest on the Actions run summary.
- Docker image (non-root, `/data` volume, health check) and `docker-compose.yml` with the dashboard and a daily job; `GET /api/health`.
- The wheel bundles the built dashboard. Release workflow: PyPI with trusted publishing, GHCR image, GitHub release.
- Landing page in `site/` for GitHub Pages, brand assets in `docs/brand/`.
- Docs: `docs/github-action.md`, `docs/self-hosting.md`, `ROADMAP.md`, ADR 0019.

### Changed (M6)

- Network errors are retried and then reported in one line instead of a traceback.

### Added (M5)

- Local API (FastAPI, OpenAPI at /api/docs) and `firstpr serve`, bound to 127.0.0.1 by default.
- Dashboard: Radar with a one-time sweep, keyboard-friendly virtualised list, issue drawer with every reason, Repos, My PRs board with nudge drafts, Profile editor, Digest preview, Insights, Settings.
- Command palette (Ctrl+K), shortcuts (j, k, o, x, s, /), saved views, density toggle, light and dark themes.
- Demo mode in the browser with no token or server.
- Playwright smoke test with axe checks on every screen, in CI.

### Added (M4)

- PR tracker: finds your PRs (search, or one repo's list) and derives a status from the PR, its reviews, checks and timeline.
- `firstpr prs` (most urgent first) and `firstpr prs --show` (timeline and nudge draft).
- Nudge drafts after 7 quiet days, shown for you to copy and never posted.
- The digest's "Your pull requests" section, and a coach warning when 3 or more of your PRs await a first review.
- PRs closed with a repo's bot-import label count as accepted.
- Recorded fixtures of 5 real PRs; `scripts/record_fixtures.py --pr`.

### Added (M3)

- Daily digest with free issues, your pull requests, new since yesterday, watchlist alerts and a quiet-day note.
- Sent items are remembered: a second `digest --send` sends nothing new. `dismiss` and `snooze`.
- Markdown, plain-text and HTML rendering; RSS, Markdown, email (SMTP), Telegram, Discord and Slack channels.
- `firstpr init`, `firstpr export`, and a contribution checklist in `explain`.
- `scripts/bench_digest.py`; ranking about five times faster (RESULTS.md).

### Added (M2)

- Availability engine with six states and a reason for every decision; maintainer invitations are never claims.
- Difficulty engine (score, tier, time estimate, issue type), repo health engine with CLA, DCO, AI-policy and issue-first flags, stack matching against `skills.yaml`, and ranking.
- Enrichment during sync: one `linked:pr` search per repo, comments and timelines for finalists, repo health inputs cached for 24 hours.
- `firstpr explain`, `firstpr find`, `firstpr eval sample/run`, `firstpr pack list/add/verify`.
- Per-repo rules and four starter packs (not verified yet).
- `docs/scoring.md`, ADRs 0014 and 0015, migration 0002.

### Fixed (M2)

- Upgrading a SQLite database no longer deletes child rows: foreign keys are off while tables are rebuilt.
- Repos that use YAML issue forms now get credit for an issue template.

### Added (M1)

- Read-only GitHub client: REST `GET` only and GraphQL queries only, enforced by tests.
- API budgeter that tracks core, search and GraphQL budgets from response headers and stops at a safety margin.
- Retry rules from GitHub's docs: `retry-after`, at least a minute for secondary limits, exponential backoff, fixed retry count.
- ETag cache in the database; a second sync of an unchanged repo uses no budget (RESULTS.md).
- SQLite storage with Alembic migrations for every table in the brief.
- `firstpr watch add/remove/list`, `firstpr sync`, and `firstpr doctor --measure-etag`.
- Sync resumes after a quota hit, and one failing repo no longer stops the run.
- Fixture recorder script and recorded real responses; tests block the network.

### Changed (M1)

- PR references are split into closing (strong) and mentioned (weak); bot PR bodies are skipped, after real data showed heavy noise.
- Dependabot no longer proposes React major upgrades.

### Added (M0)

- M0 scaffold: Python package with `firstpr --version`, `doctor` and `demo`.
- Config schema with every GitHub limit and scoring weight, validated with friendly errors.
- Demo dataset, labelled "Demo data", shared by the CLI and the web app.
- Web shell (React, Vite, Tailwind CSS v4) with light and dark design tokens and contrast tests.
- CI (lint, type-check, tests, build, package build, secret scan) and Dependabot.
- PLAN.md, ADRs 0001 to 0011, GitHub API notes, contributor and security docs.

[Unreleased]: https://github.com/MuskanScripts/IssueRadar/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/MuskanScripts/IssueRadar/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/MuskanScripts/IssueRadar/releases/tag/v0.1.0
