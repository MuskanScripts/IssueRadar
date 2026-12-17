"""Global Trending: which public GitHub repos are gaining stars fastest.

GitHub has no Trending API, so FirstPR builds its own from official APIs:

1. Once a day, GitHub search finds candidates: repos created in the last 30 days
   with the most stars, and, for each common language, active established repos
   and young repos. Each is stored once, by GitHub's own repo id.
2. Every hour, one GraphQL query per 100 candidates reads their current star
   counts, and a snapshot is saved (hourly for two days, daily for 35 days).
3. For a window (day, week, month), the stars and forks each repo gained since
   the window started are measured against those snapshots. A repo created
   inside the window counts all of them. Until a window's history exists, the
   gain is measured from the first snapshot and marked with its "since" time,
   so the page never claims more than it measured.
4. Repos that gained stars are ranked by a trending score:

       T = 0.40 N(stars gained) + 0.15 N(forks gained) + 0.25 N(commits) + 0.20 N(good issues)

   commits = commits on the default branch in the last 7 days, good issues =
   open "good first issue" plus "help wanted" issues. N is min-max
   normalisation over that window's candidates, applied to log(1 + x): star
   gains are heavy-tailed, and without the log one viral repo would push every
   other score close to 0. T is between 0 and 1 and shown as 0-100. The
   default weights live in firstpr_platform.preferences.

Everyone reads the same ranking rows. Each row also keeps the four N values, so
a visitor's own weights re-order the stored list without recomputing anything.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_platform import changes, preferences, promote
from firstpr_platform.db import (
    CatalogueRepo,
    TrendingDaily,
    TrendingHourly,
    TrendingRank,
    TrendingRepo,
)

# The languages searched one by one, as GitHub names them. Matches the engine's
# skill rules (packages/core defaults.yaml).
LANGUAGES = (
    "Python",
    "JavaScript",
    "TypeScript",
    "Java",
    "Go",
    "Rust",
    "C++",
    "C#",
    "C",
    "PHP",
    "Ruby",
    "Kotlin",
    "Swift",
)
WINDOWS = {"day": timedelta(days=1), "week": timedelta(days=7), "month": timedelta(days=30)}
TOP_ALL = 100
TOP_PER_LANGUAGE = 50
# Rows stored per list: more than are shown, so other weights can lift a repo into view.
POOL_ALL = 300
POOL_PER_LANGUAGE = 100
# Candidates no search has returned for this long stop being refreshed.
FORGET_AFTER = timedelta(days=30)
HOURLY_KEEP = timedelta(hours=50)
DAILY_KEEP = timedelta(days=35)
# A repo counts for the ranking only with a star count this fresh.
FRESH = timedelta(hours=3)
# Repos per GraphQL query. Each node also counts its last week of commits, so 100
# overruns GitHub's time limit (a 502 gateway page, measured 2026-12-10: 100 nodes
# 11 s and 502; 50 nodes 6 s; 25 nodes 2 s). 25 keeps a wide margin; about 134
# small queries an hour for 3,300 repos, a few points each.
NODES_PER_QUERY = 25
# How much each part counts in the default trending score (they add up to 1).
WEIGHTS = preferences.shares(preferences.TRENDING_DEFAULTS)
ACTIVITY_DAYS = 7

REFRESH_QUERY = """
query($ids: [ID!]!, $since: GitTimestamp!) {
  nodes(ids: $ids) {
    ... on Repository {
      databaseId
      id
      nameWithOwner
      description
      url
      stargazerCount
      forkCount
      isArchived
      isFork
      createdAt
      pushedAt
      primaryLanguage { name }
      owner { avatarUrl }
      openIssues: issues(states: OPEN) { totalCount }
      goodFirst: issues(states: OPEN, labels: ["good first issue"]) { totalCount }
      helpWanted: issues(states: OPEN, labels: ["help wanted"]) { totalCount }
      defaultBranchRef { target { ... on Commit { history(since: $since) { totalCount } } } }
    }
  }
  rateLimit { cost remaining }
}
"""


@dataclass(frozen=True)
class Search:
    query: str
    pages: int


def searches(today: date) -> list[Search]:
    """The GitHub searches that find candidates, about 36 requests a day."""
    month = (today - timedelta(days=30)).isoformat()
    quarter = (today - timedelta(days=90)).isoformat()
    week = (today - timedelta(days=7)).isoformat()
    out = [Search(f"created:>{month} stars:>50 archived:false", pages=10)]
    for language in LANGUAGES:
        lang = f'language:"{language}"'
        out.append(Search(f"{lang} stars:>1000 pushed:>{week} archived:false", pages=1))
        out.append(Search(f"{lang} created:>{quarter} stars:>20 archived:false", pages=1))
    return out


def _time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def from_search(item: dict[str, Any]) -> dict[str, Any]:
    """A repository from GET /search/repositories, as TrendingRepo fields."""
    return {
        "github_id": int(item["id"]),
        "node_id": item["node_id"],
        "full_name": item["full_name"],
        "description": item.get("description"),
        "language": item.get("language"),
        "stars": int(item.get("stargazers_count") or 0),
        "forks": int(item.get("forks_count") or 0),
        "open_issues": int(item.get("open_issues_count") or 0),
        "html_url": item.get("html_url"),
        "avatar_url": (item.get("owner") or {}).get("avatar_url"),
        "archived": bool(item.get("archived")),
        "fork": bool(item.get("fork")),
        "repo_created_at": _time(item.get("created_at")),
        "pushed_at": _time(item.get("pushed_at")),
    }


def from_node(node: dict[str, Any]) -> dict[str, Any] | None:
    """A repository from the GraphQL refresh, as TrendingRepo fields. None when gone."""
    if not node or node.get("databaseId") is None:
        return None
    target = ((node.get("defaultBranchRef") or {}).get("target")) or {}
    return {
        "github_id": int(node["databaseId"]),
        "node_id": node["id"],
        "full_name": node["nameWithOwner"],
        "description": node.get("description"),
        "language": (node.get("primaryLanguage") or {}).get("name"),
        "stars": int(node.get("stargazerCount") or 0),
        "forks": int(node.get("forkCount") or 0),
        "open_issues": int((node.get("openIssues") or {}).get("totalCount") or 0),
        "good_first_issues": int((node.get("goodFirst") or {}).get("totalCount") or 0),
        "help_wanted": int((node.get("helpWanted") or {}).get("totalCount") or 0),
        "commits_week": int((target.get("history") or {}).get("totalCount") or 0),
        "html_url": node.get("url"),
        "avatar_url": (node.get("owner") or {}).get("avatarUrl"),
        "archived": bool(node.get("isArchived")),
        "fork": bool(node.get("isFork")),
        "repo_created_at": _time(node.get("createdAt")),
        "pushed_at": _time(node.get("pushedAt")),
    }


def _insert(db: AsyncSession) -> Any:
    return pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert


async def upsert_found(db: AsyncSession, found: list[dict[str, Any]], now: datetime) -> int:
    """Store repos a search returned. Known ones are updated, never duplicated. Returns new."""
    new = 0
    seen: set[int] = set()
    for fields in found:
        if fields["github_id"] in seen:
            continue
        seen.add(fields["github_id"])
        row = await db.get(TrendingRepo, fields["github_id"])
        if row is None:
            db.add(TrendingRepo(**fields, first_seen_at=now, last_found_at=now))
            new += 1
        else:
            for key, value in fields.items():
                setattr(row, key, value)
            row.last_found_at = now
    await db.flush()
    return new


async def to_refresh(db: AsyncSession, now: datetime) -> list[str]:
    """Node ids of the candidates to refresh this hour."""
    rows = await db.scalars(
        select(TrendingRepo.node_id).where(TrendingRepo.last_found_at >= now - FORGET_AFTER)
    )
    return list(rows)


async def apply_refresh(db: AsyncSession, nodes: list[dict[str, Any]], now: datetime) -> int:
    """Save fresh counts and today's snapshots. Returns how many repos were refreshed."""
    hour = now.replace(minute=0, second=0, microsecond=0)
    day = now.date().isoformat()
    insert = _insert(db)
    done = 0
    for node in nodes:
        fields = from_node(node)
        if fields is None:
            continue
        row = await db.get(TrendingRepo, fields["github_id"])
        if row is None:
            continue
        for key, value in fields.items():
            setattr(row, key, value)
        row.refreshed_at = now
        stars, forks = fields["stars"], fields["forks"]
        await db.execute(
            insert(TrendingHourly)
            .values(github_id=row.github_id, taken_at=hour, stars=stars, forks=forks)
            .on_conflict_do_nothing(index_elements=["github_id", "taken_at"])
        )
        # The first count of the day is that day's baseline.
        await db.execute(
            insert(TrendingDaily)
            .values(github_id=row.github_id, day=day, stars=stars, forks=forks)
            .on_conflict_do_nothing(index_elements=["github_id", "day"])
        )
        done += 1
    await db.flush()
    return done


async def prune(db: AsyncSession, now: datetime) -> None:
    await db.execute(delete(TrendingHourly).where(TrendingHourly.taken_at < now - HOURLY_KEEP))
    oldest = (now - DAILY_KEEP).date().isoformat()
    await db.execute(delete(TrendingDaily).where(TrendingDaily.day < oldest))


@dataclass(frozen=True)
class Baseline:
    stars: int
    forks: int
    at: datetime


async def _hourly_baselines(db: AsyncSession, cutoff: datetime) -> dict[int, Baseline]:
    """The last hourly count at or before the cutoff, else the first one there is."""
    out: dict[int, Baseline] = {}
    for pick, cond in (
        (func.max(TrendingHourly.taken_at), TrendingHourly.taken_at <= cutoff),
        (func.min(TrendingHourly.taken_at), TrendingHourly.taken_at > cutoff),
    ):
        when = (
            select(TrendingHourly.github_id, pick.label("at"))
            .where(cond)
            .group_by(TrendingHourly.github_id)
            .subquery()
        )
        rows = await db.execute(
            select(
                TrendingHourly.github_id,
                TrendingHourly.stars,
                TrendingHourly.forks,
                TrendingHourly.taken_at,
            ).join(
                when,
                and_(
                    TrendingHourly.github_id == when.c.github_id,
                    TrendingHourly.taken_at == when.c.at,
                ),
            )
        )
        for github_id, stars, forks, at in rows.all():
            out.setdefault(github_id, Baseline(stars, forks, at))
    return out


async def _daily_baselines(db: AsyncSession, start_day: str) -> dict[int, Baseline]:
    """The count on the window's first day or the last before it, else the first one there is."""
    out: dict[int, Baseline] = {}
    for pick, cond in (
        (func.max(TrendingDaily.day), TrendingDaily.day <= start_day),
        (func.min(TrendingDaily.day), TrendingDaily.day > start_day),
    ):
        when = (
            select(TrendingDaily.github_id, pick.label("day"))
            .where(cond)
            .group_by(TrendingDaily.github_id)
            .subquery()
        )
        rows = await db.execute(
            select(
                TrendingDaily.github_id, TrendingDaily.stars, TrendingDaily.forks, TrendingDaily.day
            ).join(
                when,
                and_(
                    TrendingDaily.github_id == when.c.github_id,
                    TrendingDaily.day == when.c.day,
                ),
            )
        )
        for github_id, stars, forks, day in rows.all():
            at = datetime.fromisoformat(day).replace(tzinfo=UTC)
            out.setdefault(github_id, Baseline(stars, forks, at))
    return out


@dataclass(frozen=True)
class Gain:
    github_id: int
    language: str | None
    stars_gained: int
    forks_gained: int
    activity: int
    good_issues: int
    method: str
    since: datetime
    score: float = 0.0
    # Each part of the score, 0 to 1, by name (stars, forks, commits, good_issues).
    parts: tuple[tuple[str, float], ...] = ()


def gains(
    repos: list[TrendingRepo], baselines: dict[int, Baseline], start: datetime, now: datetime
) -> list[Gain]:
    """What each repo with a fresh count gained since `start`. Only repos that gained stars."""
    out: list[Gain] = []
    for repo in repos:
        if repo.archived or repo.fork or repo.refreshed_at is None:
            continue
        if repo.refreshed_at < now - FRESH:
            continue
        created = repo.repo_created_at
        if created is not None and created >= start:
            stars, forks, method, since = repo.stars, repo.forks, "new", created
        elif (base := baselines.get(repo.github_id)) is not None and base.at < now:
            stars, forks = repo.stars - base.stars, max(0, repo.forks - base.forks)
            method, since = "growth", max(base.at, start)
        else:
            continue
        if stars > 0:
            good = (repo.good_first_issues or 0) + (repo.help_wanted or 0)
            out.append(
                Gain(
                    repo.github_id,
                    repo.language,
                    stars,
                    forks,
                    repo.commits_week or 0,
                    good,
                    method,
                    since,
                )
            )
    return out


def _normalise(values: list[float]) -> list[float]:
    """Min-max over log(1 + x), so a few huge values don't flatten the rest.

    Negative values (a repo can lose stars) count as 0. When every repo has the
    same value, that signal tells them apart by nothing, so each gets the middle
    (0.5) rather than 0: a lone repo, or a list where all tie, is not "the worst".
    """
    logs = [math.log1p(max(0.0, v)) for v in values]
    low, high = min(logs, default=0.0), max(logs, default=0.0)
    if high == low:
        return [0.5 for _ in logs]
    return [(v - low) / (high - low) for v in logs]


def score(items: list[Gain], weights: dict[str, float] | None = None) -> list[Gain]:
    """Each repo's trending score T (0 to 1), highest first."""
    weights = weights or WEIGHTS
    parts = {
        "stars": _normalise([g.stars_gained for g in items]),
        "forks": _normalise([g.forks_gained for g in items]),
        "commits": _normalise([g.activity for g in items]),
        "good_issues": _normalise([g.good_issues for g in items]),
    }
    scored = []
    for i, g in enumerate(items):
        mine = {k: parts[k][i] for k in parts}
        total = sum(weights[k] * mine[k] for k in weights)
        scored.append(Gain(**{**g.__dict__, "score": total, "parts": tuple(mine.items())}))
    scored.sort(key=lambda g: (-g.score, -g.stars_gained, g.github_id))
    return scored


def rescore(rows: list[TrendingRank], weights: dict[str, int]) -> list[tuple[TrendingRank, float]]:
    """Stored ranking rows re-ordered by other weights, with each row's new score (0 to 1)."""
    share = preferences.shares(weights)
    scored = [
        (
            row,
            share["stars"] * row.stars_part
            + share["forks"] * row.forks_part
            + share["commits"] * row.commits_part
            + share["good_issues"] * row.good_issues_part,
        )
        for row in rows
    ]
    scored.sort(key=lambda pair: (-pair[1], -pair[0].stars_gained, pair[0].github_id))
    return scored


@dataclass
class RankChange:
    """How the global ranking of one window changed since the last hourly run."""

    entered: int = 0
    left: int = 0
    moved: int = 0
    first_run: bool = False
    # How many repos the list had before and after, and which ones are new (GitHub ids).
    before: int = 0
    after: int = 0
    entered_ids: list[int] = field(default_factory=list)

    @property
    def nothing(self) -> bool:
        return not self.first_run and not (self.entered or self.left or self.moved)


def rank_change(before: list[int], after: list[int]) -> RankChange:
    """Compare two rankings (GitHub ids, best first). A repo that changed place moved."""
    diff = changes.compare(
        {str(gid): str(i) for i, gid in enumerate(before)},
        {str(gid): str(i) for i, gid in enumerate(after)},
    )
    return RankChange(
        entered=diff.added_count,
        left=diff.removed_count,
        moved=0 if not before else diff.changed_count,
        first_run=not before,
        before=diff.before,
        after=diff.after,
        # A first ranking is all new; tagging every row would say nothing.
        entered_ids=[] if not before else sorted(int(k) for k in diff.added),
    )


async def compute_ranks(
    db: AsyncSession, now: datetime, changes: dict[str, RankChange] | None = None
) -> dict[str, int]:
    """Rebuild every window's ranking, for all languages and each one. Returns rows per window.

    When `changes` is given, it is filled with how each window's global list changed.
    """
    repos = list(await db.scalars(select(TrendingRepo)))
    written: dict[str, int] = {}
    for window, length in WINDOWS.items():
        start = now - length
        if window == "day":
            baselines = await _hourly_baselines(db, start)
        else:
            baselines = await _daily_baselines(db, start.date().isoformat())
        # One score per repo for the window, so a language list is the global list filtered.
        ranked = score(gains(repos, baselines, start, now))
        rows: list[TrendingRank] = []
        rows += _ranked_rows(window, "", ranked[:POOL_ALL], now)
        by_language: dict[str, list[Gain]] = {}
        for g in ranked:
            if g.language:
                by_language.setdefault(g.language, []).append(g)
        for language, items in by_language.items():
            rows += _ranked_rows(window, language, items[:POOL_PER_LANGUAGE], now)
        if changes is not None:
            before = list(
                await db.scalars(
                    select(TrendingRank.github_id)
                    .where(
                        TrendingRank.window == window,
                        TrendingRank.language == "",
                        TrendingRank.rank <= TOP_ALL,
                    )
                    .order_by(TrendingRank.rank)
                )
            )
            changes[window] = rank_change(before, [g.github_id for g in ranked[:TOP_ALL]])
        await db.execute(delete(TrendingRank).where(TrendingRank.window == window))
        db.add_all(rows)
        written[window] = len(rows)
    await db.flush()
    return written


def _ranked_rows(
    window: str, language: str, items: list[Gain], now: datetime
) -> list[TrendingRank]:
    rows = []
    for i, g in enumerate(items, start=1):
        parts = dict(g.parts)
        rows.append(
            TrendingRank(
                window=window,
                language=language,
                rank=i,
                github_id=g.github_id,
                stars_gained=g.stars_gained,
                forks_gained=g.forks_gained,
                score=round(g.score, 4),
                stars_part=round(parts.get("stars", 0.0), 4),
                forks_part=round(parts.get("forks", 0.0), 4),
                commits_part=round(parts.get("commits", 0.0), 4),
                good_issues_part=round(parts.get("good_issues", 0.0), 4),
                method=g.method,
                since=g.since,
                computed_at=now,
            )
        )
    return rows


async def feed_catalogue(
    db: AsyncSession,
    now: datetime,
    per_day: int = promote.TRENDING_PER_DAY,
    cap: int = promote.TRENDING_CAP,
    min_good_first: int = promote.MIN_FREE_ISSUES,
    rotate: int = promote.ROTATE_PER_DAY,
) -> list[str]:
    """Add the week's top trending repos that have beginner issues to the shared catalogue.

    Only a few a day and a limited total, so the catalogue sync keeps up. Repos
    already in the catalogue, or opted out, are left alone. They join on trial:
    the catalogue's one rule (firstpr_platform.promote) retires those that still
    fail the bar a week later.

    Once `cap` is reached, up to `rotate` a day are swapped: the trending repos
    with the lowest health leave (promote.leaving_order), one for each repo that joins.
    """
    if per_day <= 0 or cap <= 0:
        return []
    total = await db.scalar(
        select(func.count())
        .select_from(CatalogueRepo)
        .where(CatalogueRepo.source == promote.TRENDING)
    )
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    added_today = await db.scalar(
        select(func.count())
        .select_from(CatalogueRepo)
        .where(CatalogueRepo.source == promote.TRENDING, CatalogueRepo.added_at >= today)
    )
    full = (total or 0) >= cap
    room = (
        rotate - (added_today or 0)
        if full
        else min(per_day - (added_today or 0), cap - (total or 0))
    )
    if room <= 0:
        return []
    leaving: list[str] = []
    if full:
        entries = await promote.overview(db)
        leaving = [e.full_name for e in promote.leaving_order(entries, now)[:room]]
        room = len(leaving)
        if room == 0:
            return []
    known = {n.lower() for n in await db.scalars(select(CatalogueRepo.full_name))}
    rows = await db.execute(
        select(TrendingRepo.full_name)
        .join(TrendingRank, TrendingRank.github_id == TrendingRepo.github_id)
        .where(
            TrendingRank.window == "week",
            TrendingRank.language == "",
            TrendingRepo.good_first_issues >= min_good_first,
            TrendingRepo.archived.is_(False),
        )
        .order_by(TrendingRank.rank)
    )
    added: list[str] = []
    for (name,) in rows.all():
        if len(added) >= room:
            break
        if name.lower() in known:
            continue
        db.add(CatalogueRepo(full_name=name, source=promote.TRENDING, added_at=now))
        known.add(name.lower())
        added.append(name)
    # One leaves for each one that joined, so a day with nothing new removes nothing.
    for name in leaving[: len(added)]:
        row = await db.get(CatalogueRepo, name)
        if row is not None:
            await db.delete(row)
    await db.flush()
    return added
