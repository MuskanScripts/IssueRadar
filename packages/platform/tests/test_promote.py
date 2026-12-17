"""Repos people add: the assessment, and promotion of the good ones to the catalogue."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from firstpr_platform import promote
from firstpr_platform.db import Base, CatalogueRepo, IssueCard, RepoSync, Watch, session_factory

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'p.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with session_factory(engine)() as session:
        yield session
    await engine.dispose()


def cards(repo: str, n: int, health: int, availability: str = "free") -> list[IssueCard]:
    return [
        IssueCard(
            repo_full_name=repo,
            number=i,
            title=f"Issue {i}",
            url=None,
            labels=[],
            language="Python",
            languages=["python"],
            frameworks=[],
            domains=[],
            paths=[],
            stars=10,
            comments=0,
            updated_at=NOW - timedelta(days=1),
            availability=availability,
            availability_reasons=[],
            tier="beginner",
            difficulty_score=10,
            time_bucket="under_an_hour",
            issue_type="docs",
            difficulty_reasons=[],
            discussion_first=False,
            health=health,
            health_reasons=[f"Health reason for {repo}"],
            checklist=[],
            changed_at=NOW,
            refreshed_at=NOW,
        )
        for i in range(1, n + 1)
    ]


async def test_assessment_explains_the_bar(db: AsyncSession) -> None:
    db.add_all(cards("good/repo", 4, health=82))
    db.add_all(cards("sick/repo", 5, health=40))
    db.add_all(cards("small/repo", 2, health=90))
    db.add_all(cards("taken/repo", 5, health=90, availability="has_pr"))
    await db.commit()
    found = await promote.assess(
        db, ["Good/Repo", "sick/repo", "small/repo", "taken/repo", "new/repo"]
    )

    good = found["good/repo"]
    assert good.analysed and good.health == 82 and good.free_issues == 4 and good.passes
    assert good.health_reasons == ["Health reason for good/repo"]
    assert "joins after the next sync" in good.verdict

    assert found["sick/repo"].blockers == ["Health 40 (needs 75)"]
    assert found["small/repo"].blockers == ["2 free issues (needs 3)"]
    assert found["taken/repo"].blockers == ["0 free issues (needs 3)"]
    assert not found["new/repo"].analysed and not found["new/repo"].passes
    assert "Analysing" in found["new/repo"].verdict


async def test_only_good_repos_are_promoted_once(db: AsyncSession) -> None:
    db.add_all(cards("good/repo", 4, health=82))
    db.add_all(cards("sick/repo", 5, health=40))
    await db.commit()

    assert await promote.promote(db, ["good/repo", "sick/repo"]) == ["good/repo"]
    rows = {r.full_name: r.source for r in await db.scalars(select(CatalogueRepo))}
    assert rows == {"good/repo": promote.COMMUNITY}
    assert await promote.promote(db, ["good/repo"]) == []  # already there
    after = await promote.assess(db, ["good/repo"])
    assert after["good/repo"].in_catalogue and "On Trending" in after["good/repo"].verdict


async def test_archived_and_opted_out_repos_stay_out(db: AsyncSession) -> None:
    db.add_all(cards("old/repo", 5, health=90))
    db.add_all(cards("shy/repo", 5, health=90))
    db.add(RepoSync(full_name="old/repo", token_kind="user", status="archived", open_issues=5))
    db.add(CatalogueRepo(full_name="shy/repo", source="admin", opted_out_at=NOW))
    await db.commit()

    found = await promote.assess(db, ["old/repo", "shy/repo"])
    assert "The repo is archived" in found["old/repo"].blockers
    assert found["shy/repo"].opted_out and not found["shy/repo"].in_catalogue
    assert await promote.promote(db, ["old/repo", "shy/repo"]) == []


async def test_weak_repos_are_retired_after_their_trial(db: AsyncSession) -> None:
    old = NOW - promote.TRIAL - timedelta(days=1)
    db.add_all(cards("weak/community", 5, health=40))
    db.add_all(cards("weak/trending", 5, health=40))
    db.add_all(cards("weak/new", 5, health=40))
    db.add_all(cards("weak/pack", 5, health=40))
    db.add_all(cards("good/trending", 5, health=90))
    db.add_all(cards("shy/trending", 5, health=40))
    db.add(CatalogueRepo(full_name="weak/community", source=promote.COMMUNITY, added_at=old))
    db.add(CatalogueRepo(full_name="weak/trending", source=promote.TRENDING, added_at=old))
    db.add(CatalogueRepo(full_name="weak/new", source=promote.TRENDING, added_at=NOW))
    db.add(CatalogueRepo(full_name="weak/pack", source="pack", added_at=old))
    db.add(CatalogueRepo(full_name="good/trending", source=promote.TRENDING, added_at=old))
    db.add(CatalogueRepo(full_name="unsynced/trending", source=promote.TRENDING, added_at=old))
    db.add(
        CatalogueRepo(
            full_name="shy/trending", source=promote.TRENDING, added_at=old, opted_out_at=old
        )
    )
    await db.commit()

    retired = await promote.retire_weak(db, NOW)
    assert sorted(retired) == ["weak/community", "weak/trending"]
    left = {r.full_name for r in await db.scalars(select(CatalogueRepo))}
    # Still on trial, pack repos, healthy repos, repos not synced yet, and opt-outs stay.
    assert left == {"weak/new", "weak/pack", "good/trending", "unsynced/trending", "shy/trending"}
    assert await promote.retire_weak(db, NOW) == []


async def trending_repos(db: AsyncSession, healths: dict[str, int], days_ago: int = 10) -> None:
    for name, health in healths.items():
        db.add(
            CatalogueRepo(
                full_name=name, source="trending", added_at=NOW - timedelta(days=days_ago)
            )
        )
        db.add_all(cards(name, 3, health))
    await db.commit()


async def test_the_catalogue_is_listed_healthiest_first(db: AsyncSession) -> None:
    await trending_repos(db, {"t/low": 40, "t/high": 90})
    db.add(CatalogueRepo(full_name="p/pack", source="pack"))  # not synced yet
    await db.commit()
    names = [e.full_name for e in await promote.overview(db)]
    assert names == ["t/high", "t/low", "p/pack"]


async def test_kept_and_new_repos_never_rotate_out(db: AsyncSession) -> None:
    await trending_repos(db, {"t/low": 40, "t/mid": 60, "t/high": 90, "t/kept": 10})
    await trending_repos(db, {"t/new": 5}, days_ago=1)
    db.add(CatalogueRepo(full_name="p/pack", source="pack", added_at=NOW - timedelta(days=30)))
    db.add_all(cards("p/pack", 3, 1))
    db.add(Watch(user_id=1, repo_full_name="T/Kept"))
    await db.commit()
    order = [e.full_name for e in promote.leaving_order(await promote.overview(db), NOW)]
    assert order == ["t/low", "t/mid", "t/high"]
    # Below the cap nothing is leaving; at the cap the two lowest are.
    assert await promote.leaving_next(db, NOW) == []
    for i in range(promote.TRENDING_CAP):
        db.add(CatalogueRepo(full_name=f"filler/{i}", source="trending", added_at=NOW))
    await db.commit()
    assert await promote.leaving_next(db, NOW) == ["t/low", "t/mid"]
