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

       T = 0.5 N(stars gained) + 0.2 N(forks gained) + 0.2 N(activity) + 0.1 N(good issues)

   activity = commits on the default branch in the last 7 days, good issues =
   open "good first issue" plus "help wanted" issues. N is min-max
   normalisation over that window's candidates, applied to log(1 + x): star
   gains are heavy-tailed, and without the log one viral repo would push every
   other score close to 0. T is between 0 and 1 and shown as 0-100.

Everyone reads the same ranking rows.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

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
# Candidates no search has returned for this long stop being refreshed.
FORGET_AFTER = timedelta(days=30)
HOURLY_KEEP = timedelta(hours=50)
DAILY_KEEP = timedelta(days=35)
# A repo counts for the ranking only with a star count this fresh.
FRESH = timedelta(hours=3)
NODES_PER_QUERY = 100
# How much each part counts in the trending score (they add up to 1).
WEIGHTS = {"stars": 0.5, "forks": 0.2, "activity": 0.2, "good_issues": 0.1}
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
    """Min-max over log(1 + x), so a few huge values don't flatten the rest. All equal: 0."""
    logs = [math.log1p(max(0.0, v)) for v in values]
    low, high = min(logs, default=0.0), max(logs, default=0.0)
    if high == low:
        return [0.0 for _ in logs]
    return [(v - low) / (high - low) for v in logs]


def score(items: list[Gain]) -> list[Gain]:
    """Each repo's trending score T (0 to 1), highest first."""
    parts = {
        "stars": _normalise([g.stars_gained for g in items]),
        "forks": _normalise([g.forks_gained for g in items]),
        "activity": _normalise([g.activity for g in items]),
        "good_issues": _normalise([g.good_issues for g in items]),
    }
    scored = [
        Gain(**{**g.__dict__, "score": sum(WEIGHTS[k] * parts[k][i] for k in WEIGHTS)})
        for i, g in enumerate(items)
    ]
    scored.sort(key=lambda g: (-g.score, -g.stars_gained, g.github_id))
    return scored


async def compute_ranks(db: AsyncSession, now: datetime) -> dict[str, int]:
    """Rebuild every window's ranking, for all languages and each one. Returns rows per window."""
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
        rows += _ranked_rows(window, "", ranked[:TOP_ALL], now)
        by_language: dict[str, list[Gain]] = {}
        for g in ranked:
            if g.language:
                by_language.setdefault(g.language, []).append(g)
        for language, items in by_language.items():
            rows += _ranked_rows(window, language, items[:TOP_PER_LANGUAGE], now)
        await db.execute(delete(TrendingRank).where(TrendingRank.window == window))
        db.add_all(rows)
        written[window] = len(rows)
    await db.flush()
    return written


def _ranked_rows(
    window: str, language: str, items: list[Gain], now: datetime
) -> list[TrendingRank]:
    return [
        TrendingRank(
            window=window,
            language=language,
            rank=i,
            github_id=g.github_id,
            stars_gained=g.stars_gained,
            forks_gained=g.forks_gained,
            score=round(g.score, 4),
            method=g.method,
            since=g.since,
            computed_at=now,
        )
        for i, g in enumerate(items, start=1)
    ]


async def feed_catalogue(
    db: AsyncSession, now: datetime, per_day: int, cap: int, min_good_first: int = 3
) -> list[str]:
    """Add the week's top trending repos that have beginner issues to the shared catalogue.

    Only a few a day and a limited total, so the catalogue sync keeps up. Repos
    already in the catalogue, or opted out, are left alone.
    """
    if per_day <= 0 or cap <= 0:
        return []
    total = await db.scalar(
        select(func.count()).select_from(CatalogueRepo).where(CatalogueRepo.source == "trending")
    )
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    added_today = await db.scalar(
        select(func.count())
        .select_from(CatalogueRepo)
        .where(CatalogueRepo.source == "trending", CatalogueRepo.added_at >= today)
    )
    room = min(per_day - (added_today or 0), cap - (total or 0))
    if room <= 0:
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
        db.add(CatalogueRepo(full_name=name, source="trending", added_at=now))
        known.add(name.lower())
        added.append(name)
    await db.flush()
    return added
