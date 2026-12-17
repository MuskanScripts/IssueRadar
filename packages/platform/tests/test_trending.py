"""Global Trending: one record per repo, gains from snapshots, and the trending score."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from firstpr_platform import trending
from firstpr_platform.db import (
    Base,
    CatalogueRepo,
    IssueCard,
    TrendingDaily,
    TrendingHourly,
    TrendingRank,
    TrendingRepo,
    session_factory,
)
from firstpr_platform.preferences import TRENDING_DEFAULTS

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 't.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with session_factory(engine)() as session:
        yield session
    await engine.dispose()


def found_item(github_id: int, name: str, stars: int = 100, **changes: Any) -> dict[str, Any]:
    """A GET /search/repositories item, parsed the way the job parses it."""
    return trending.from_search(raw_item(github_id, name, stars, **changes))


def raw_item(github_id: int, name: str, stars: int = 100, **changes: Any) -> dict[str, Any]:
    item = {
        "id": github_id,
        "node_id": f"R_{github_id}",
        "full_name": name,
        "description": "A repo",
        "language": "Python",
        "stargazers_count": stars,
        "forks_count": 10,
        "open_issues_count": 5,
        "html_url": f"https://github.com/{name}",
        "owner": {"avatar_url": "https://avatars.githubusercontent.com/u/1"},
        "archived": False,
        "fork": False,
        "created_at": "2020-01-01T00:00:00Z",
        "pushed_at": "2026-12-09T00:00:00Z",
    }
    item.update(changes)
    return item


def node(github_id: int, name: str, stars: int, forks: int = 10, **changes: Any) -> dict[str, Any]:
    out = {
        "databaseId": github_id,
        "id": f"R_{github_id}",
        "nameWithOwner": name,
        "description": "A repo",
        "url": f"https://github.com/{name}",
        "stargazerCount": stars,
        "forkCount": forks,
        "isArchived": False,
        "isFork": False,
        "createdAt": "2020-01-01T00:00:00Z",
        "pushedAt": "2026-12-09T00:00:00Z",
        "primaryLanguage": {"name": "Python"},
        "owner": {"avatarUrl": None},
        "openIssues": {"totalCount": 5},
        "goodFirst": {"totalCount": 4},
        "helpWanted": {"totalCount": 1},
        "defaultBranchRef": {"target": {"history": {"totalCount": 12}}},
    }
    out.update(changes)
    return out


async def test_a_repo_is_stored_once_even_when_renamed(db: AsyncSession) -> None:
    found = [found_item(1, "a/one"), found_item(1, "a/one"), found_item(2, "b/two")]
    assert await trending.upsert_found(db, found, NOW) == 2
    # A day later search returns repo 1 under its new name: same row, new name.
    later = NOW + timedelta(days=1)
    assert await trending.upsert_found(db, [found_item(1, "a/renamed", stars=150)], later) == 0
    await db.commit()
    rows = list(await db.scalars(select(TrendingRepo).order_by(TrendingRepo.github_id)))
    assert [(r.github_id, r.full_name, r.stars) for r in rows] == [
        (1, "a/renamed", 150),
        (2, "b/two", 100),
    ]
    assert rows[0].first_seen_at == NOW and rows[0].last_found_at == later


async def test_repos_no_search_has_found_for_a_month_are_not_refreshed(db: AsyncSession) -> None:
    await trending.upsert_found(db, [found_item(1, "a/old")], NOW - timedelta(days=40))
    await trending.upsert_found(db, [found_item(2, "b/new")], NOW)
    assert await trending.to_refresh(db, NOW) == ["R_2"]


async def test_the_first_count_of_the_day_is_kept(db: AsyncSession) -> None:
    await trending.upsert_found(db, [found_item(1, "a/one")], NOW)
    await trending.apply_refresh(db, [node(1, "a/one", 100)], NOW)
    await trending.apply_refresh(db, [node(1, "a/one", 140)], NOW + timedelta(hours=2))
    await db.commit()
    daily = list(await db.scalars(select(TrendingDaily)))
    assert [(d.day, d.stars) for d in daily] == [("2026-12-10", 100)]
    hourly = await db.scalar(select(func.count()).select_from(TrendingHourly))
    assert hourly == 2
    repo = await db.get(TrendingRepo, 1)
    assert repo is not None
    assert (repo.stars, repo.good_first_issues, repo.help_wanted, repo.commits_week) == (
        140,
        4,
        1,
        12,
    )


def gain(github_id: int, stars: int, forks: int = 0, activity: int = 0, good: int = 0) -> Any:
    return trending.Gain(github_id, "Python", stars, forks, activity, good, "growth", NOW)


def test_one_viral_repo_does_not_flatten_everyone_else() -> None:
    ranked = trending.score([gain(1, 20_000), gain(2, 400), gain(3, 300), gain(4, 10)])
    assert [g.github_id for g in ranked] == [1, 2, 3, 4]
    # Plain min-max would give the second repo 0.5 * 390 / 19990, about 0.01.
    # With the log it keeps a real score: its star part is close to half the top one.
    assert ranked[1].score > 0.2


def test_activity_and_good_issues_lift_a_repo_with_similar_stars() -> None:
    quiet = gain(1, 500, forks=20, activity=0, good=0)
    busy = gain(2, 480, forks=20, activity=40, good=15)
    small = gain(3, 10, forks=0, activity=0, good=0)
    ranked = trending.score([quiet, busy, small])
    assert [g.github_id for g in ranked] == [2, 1, 3]
    assert 0.0 <= ranked[-1].score <= ranked[0].score <= 1.0


def test_the_weights_add_up_to_one() -> None:
    assert abs(sum(trending.WEIGHTS.values()) - 1.0) < 1e-9


async def seed_history(db: AsyncSession) -> None:
    """Three repos with two days of hourly counts and eight days of daily counts."""
    for gid, name in [(1, "a/fast"), (2, "b/slow"), (3, "c/archived")]:
        await trending.upsert_found(db, [found_item(gid, name)], NOW - timedelta(days=8))
    for days_ago in range(8, 0, -1):
        day = (NOW - timedelta(days=days_ago)).date().isoformat()
        db.add(TrendingDaily(github_id=1, day=day, stars=1000 + (8 - days_ago) * 100, forks=50))
        db.add(TrendingDaily(github_id=2, day=day, stars=500 + (8 - days_ago) * 5, forks=20))
        db.add(TrendingDaily(github_id=3, day=day, stars=100, forks=1))
    yesterday = (NOW - timedelta(hours=24)).replace(minute=0)
    db.add(TrendingHourly(github_id=1, taken_at=yesterday, stars=1700, forks=60))
    db.add(TrendingHourly(github_id=2, taken_at=yesterday, stars=530, forks=20))
    await db.flush()
    # Now: fast gained 300 in a day, slow gained 10.
    await trending.apply_refresh(
        db,
        [
            node(1, "a/fast", 2000, forks=70),
            node(2, "b/slow", 540, forks=21),
            node(3, "c/archived", 900, isArchived=True),
        ],
        NOW,
    )


async def test_rankings_are_built_from_snapshots(db: AsyncSession) -> None:
    await seed_history(db)
    written = await trending.compute_ranks(db, NOW)
    await db.commit()
    assert written["day"] > 0 and written["week"] > 0
    day = list(
        await db.scalars(
            select(TrendingRank)
            .where(TrendingRank.window == "day", TrendingRank.language == "")
            .order_by(TrendingRank.rank)
        )
    )
    assert [(r.github_id, r.stars_gained, r.forks_gained) for r in day] == [
        (1, 300, 10),
        (2, 10, 1),
    ]
    assert day[0].score >= day[1].score
    week = list(
        await db.scalars(
            select(TrendingRank)
            .where(TrendingRank.window == "week", TrendingRank.language == "")
            .order_by(TrendingRank.rank)
        )
    )
    # The week starts 7 days ago: fast had 1100 then, slow 505. Archived repos never rank.
    assert [(r.github_id, r.stars_gained) for r in week] == [(1, 900), (2, 35)]
    # A language list is the global list filtered, with the same scores.
    python = list(
        await db.scalars(
            select(TrendingRank).where(
                TrendingRank.window == "week", TrendingRank.language == "Python"
            )
        )
    )
    assert {(r.github_id, r.score) for r in python} == {(r.github_id, r.score) for r in week}


async def test_a_young_history_says_since_when_it_measured(db: AsyncSession) -> None:
    # Tracking started 2 days ago: the month window can only measure 2 days.
    await trending.upsert_found(db, [found_item(1, "a/one")], NOW - timedelta(days=2))
    db.add(
        TrendingDaily(
            github_id=1, day=(NOW - timedelta(days=2)).date().isoformat(), stars=100, forks=1
        )
    )
    await db.flush()
    await trending.apply_refresh(db, [node(1, "a/one", 160)], NOW)
    await trending.compute_ranks(db, NOW)
    row = await db.scalar(
        select(TrendingRank).where(TrendingRank.window == "month", TrendingRank.language == "")
    )
    assert row is not None and row.stars_gained == 60
    assert row.since.date() == (NOW - timedelta(days=2)).date()  # not 30 days ago


async def test_a_repo_created_inside_the_window_counts_all_its_stars(db: AsyncSession) -> None:
    created = "2026-12-07T00:00:00Z"
    await trending.upsert_found(db, [found_item(1, "n/new", created_at=created)], NOW)
    await trending.apply_refresh(db, [node(1, "n/new", 2500, createdAt=created)], NOW)
    await trending.compute_ranks(db, NOW)
    row = await db.scalar(
        select(TrendingRank).where(TrendingRank.window == "week", TrendingRank.language == "")
    )
    assert row is not None
    assert (row.stars_gained, row.method) == (2500, "new")


async def test_trending_repos_with_good_issues_join_the_catalogue_a_few_a_day(
    db: AsyncSession,
) -> None:
    await seed_history(db)
    db.add(CatalogueRepo(full_name="b/slow", source="pack"))
    await trending.compute_ranks(db, NOW)
    added = await trending.feed_catalogue(db, NOW, per_day=5, cap=50)
    assert added == ["a/fast"]  # b/slow was already there; the archived repo never ranks
    # A second run the same day adds nothing new and never duplicates.
    assert await trending.feed_catalogue(db, NOW, per_day=5, cap=50) == []
    sources = dict((await db.execute(select(CatalogueRepo.full_name, CatalogueRepo.source))).all())
    assert sources == {"a/fast": "trending", "b/slow": "pack"}


async def test_a_full_catalogue_swaps_its_weakest_trending_repos_for_new_ones(
    db: AsyncSession,
) -> None:
    from test_promote import cards

    await seed_history(db)
    await trending.compute_ranks(db, NOW)
    old = NOW - timedelta(days=10)
    for name, health in {"t/low": 40, "t/mid": 60, "t/high": 90}.items():
        db.add(CatalogueRepo(full_name=name, source="trending", added_at=old))
        db.add_all(cards(name, 3, health))
    await db.commit()
    added = await trending.feed_catalogue(db, NOW, per_day=5, cap=3, rotate=2)
    await db.commit()
    assert added == ["a/fast", "b/slow"]
    names = set(await db.scalars(select(CatalogueRepo.full_name)))
    assert names == {"a/fast", "b/slow", "t/high"}  # the two lowest left
    # Once a day: a second run the same day changes nothing.
    assert await trending.feed_catalogue(db, NOW, per_day=5, cap=3, rotate=2) == []
    assert set(await db.scalars(select(CatalogueRepo.full_name))) == names
    assert await db.scalar(select(func.count(IssueCard.id))) == 9  # cards go with the next sync


async def test_one_leaves_per_repo_that_joins(db: AsyncSession) -> None:
    from test_promote import cards

    await seed_history(db)
    await trending.compute_ranks(db, NOW)
    db.add(CatalogueRepo(full_name="b/slow", source="pack"))
    for name, health in (("t/low", 30), ("t/mid", 60)):
        db.add(CatalogueRepo(full_name=name, source="trending", added_at=NOW - timedelta(days=9)))
        db.add_all(cards(name, 3, health))
    await db.commit()
    # One candidate (a/fast): only one leaves, the lower of the two.
    assert await trending.feed_catalogue(db, NOW, per_day=5, cap=2, rotate=2) == ["a/fast"]
    await db.commit()
    assert "t/low" not in set(await db.scalars(select(CatalogueRepo.full_name)))
    # Nothing new to add: nobody leaves.
    assert await trending.feed_catalogue(db, NOW + timedelta(days=1), cap=2, rotate=2) == []
    assert "t/mid" in set(await db.scalars(select(CatalogueRepo.full_name)))


def test_the_daily_searches_stay_small() -> None:
    queries = trending.searches(NOW.date())
    assert sum(q.pages for q in queries) <= 40  # search allows 30 a minute; this is once a day
    assert any("created:>2026-11-10" in q.query for q in queries)
    assert any('language:"C++"' in q.query for q in queries)


def test_a_signal_that_is_the_same_for_everyone_gives_the_middle() -> None:
    # Two repos with equal stars and nothing else: neither is "the worst".
    ranked = trending.score([gain(1, 100), gain(2, 100)])
    assert {round(g.score, 2) for g in ranked} == {0.5}
    # A lone repo is not scored 0 either.
    assert round(trending.score([gain(7, 40)])[0].score, 2) == 0.5
    # Losing stars counts as no gain, never below 0.
    assert trending._normalise([-50.0, 0.0, 100.0])[:2] == [0.0, 0.0]


def test_rank_changes_between_two_runs() -> None:
    first = trending.rank_change([], [1, 2, 3])
    assert first.first_run and first.entered == 3 and not first.nothing
    same = trending.rank_change([1, 2, 3], [1, 2, 3])
    assert same.nothing
    change = trending.rank_change([1, 2, 3], [2, 1, 4])
    assert (change.entered, change.left, change.moved) == (1, 1, 2)
    assert not change.nothing
    # Counts before and after, and which repos are new, for the page's note and New tags.
    assert (change.before, change.after, change.entered_ids) == (3, 3, [4])
    assert first.entered_ids == []  # a first ranking tags nothing


async def test_rebuilding_the_ranking_reports_what_changed(db: AsyncSession) -> None:
    await seed_history(db)
    first: dict[str, trending.RankChange] = {}
    await trending.compute_ranks(db, NOW, first)
    await db.commit()
    assert first["week"].first_run
    again: dict[str, trending.RankChange] = {}
    await trending.compute_ranks(db, NOW, again)
    await db.commit()
    assert again["week"].nothing and again["day"].nothing


def test_the_default_weights_come_from_the_one_config_place() -> None:
    assert trending.WEIGHTS == {"stars": 0.40, "forks": 0.15, "commits": 0.25, "good_issues": 0.20}


def test_each_score_keeps_its_parts_and_they_add_up_to_it() -> None:
    ranked = trending.score([gain(1, 500, forks=20, activity=5, good=1), gain(2, 50)])
    for g in ranked:
        parts = dict(g.parts)
        assert set(parts) == {"stars", "forks", "commits", "good_issues"}
        assert all(0.0 <= v <= 1.0 for v in parts.values())
        assert abs(sum(trending.WEIGHTS[k] * parts[k] for k in parts) - g.score) < 1e-9


def rank_row(github_id: int, stars: float, commits: float, gained: int = 10) -> TrendingRank:
    return TrendingRank(
        window="week",
        language="",
        rank=github_id,
        github_id=github_id,
        stars_gained=gained,
        forks_gained=0,
        score=0.0,
        stars_part=stars,
        forks_part=0.0,
        commits_part=commits,
        good_issues_part=0.0,
        method="growth",
        since=NOW,
        computed_at=NOW,
    )


def test_own_weights_reorder_the_stored_list() -> None:
    starry, busy = rank_row(1, stars=1.0, commits=0.0), rank_row(2, stars=0.2, commits=1.0)
    by_default = trending.rescore([starry, busy], {**TRENDING_DEFAULTS})
    assert [row.github_id for row, _ in by_default] == [1, 2]
    commits_only = {"stars": 0, "forks": 0, "commits": 1, "good_issues": 0}
    by_commits = trending.rescore([starry, busy], commits_only)
    assert [(row.github_id, score) for row, score in by_commits] == [(2, 1.0), (1, 0.0)]


async def test_the_stored_list_is_longer_than_the_shown_one(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(trending, "TOP_ALL", 1)
    monkeypatch.setattr(trending, "POOL_ALL", 2)
    await seed_history(db)
    changes: dict[str, trending.RankChange] = {}
    await trending.compute_ranks(db, NOW, changes)
    rows = list(
        await db.scalars(
            select(TrendingRank).where(TrendingRank.window == "week", TrendingRank.language == "")
        )
    )
    assert len(rows) == 2
    assert all(r.stars_part or r.commits_part or r.forks_part for r in rows[:1])
    # What changed is counted over the shown list only.
    assert changes["week"].entered == 1
