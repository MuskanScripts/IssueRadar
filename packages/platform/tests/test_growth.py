"""The skill radar from real pull requests, and where to grow next."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from test_promote import cards

from firstpr_platform import growth
from firstpr_platform.db import (
    Base,
    RepoProfile,
    TrackedPull,
    User,
    UserSkill,
    session_factory,
)

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def ago(days: int) -> datetime:
    return NOW - timedelta(days=days)


def item(
    language: str, kind: str, merged: bool, opened: int, closed: int | None
) -> growth.PullSkill:
    return growth.PullSkill(
        repo="a/b",
        language=language,
        kind=kind,
        merged=merged,
        state="closed" if closed is not None else "open",
        opened_at=ago(opened),
        closed_at=ago(closed) if closed is not None else None,
    )


def test_scores_count_merged_and_open_work_now_and_three_months_ago() -> None:
    items = [
        item("Python", "docs", True, 200, 190),  # merged long ago
        item("Python", "bug", True, 30, 20),  # merged recently
        item("Python", "tests", False, 10, None),  # open now
        item("Go", "feature", False, 120, 60),  # closed without merging since
    ]
    langs = {a.name: a for a in growth.axes(items, NOW, "language")}
    assert (langs["Python"].score, langs["Python"].then) == (45, 20)
    assert (langs["Python"].pulls, langs["Python"].merged) == (3, 1 + 1)
    # Go was open 3 months ago (5 points) and is closed unmerged now.
    assert (langs["Go"].score, langs["Go"].then) == (0, 5)
    kinds = [a.name for a in growth.axes(items, NOW, "kind")]
    assert set(kinds) == {"Docs", "Bug fixes", "Tests", "Features"}
    assert growth.score(9, 9) == 100


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'g.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with session_factory(engine)() as session:
        session.add(User(id=1, handle="muskan", name="Muskan"))
        await session.commit()
        yield session
    await engine.dispose()


def pull(repo: str, number: int, title: str, merged: bool) -> TrackedPull:
    return TrackedPull(
        user_id=1,
        repo_full_name=repo,
        number=number,
        title=title,
        url=None,
        state="closed" if merged else "open",
        merged=merged,
        status="merged" if merged else "waiting_for_review",
        needs_you="",
        opened_at=ago(20),
        closed_at=ago(10) if merged else None,
    )


async def test_pulls_get_a_language_and_a_kind(db: AsyncSession) -> None:
    db.add(RepoProfile(full_name="py/app", language="Python", stars=1, forks=0, archived=False))
    db.add_all(cards("go/tool", 1, 80))  # no profile yet: language from its cards
    db.add(pull("py/app", 5, "Fix typo in README", True))
    db.add(pull("go/tool", 9, "Add support for YAML", False))
    db.add(pull("x/unknown", 2, "Refactor the loader", False))
    await db.commit()
    found = {p.repo: p for p in await growth.pull_skills(db, 1)}
    assert (found["py/app"].language, found["py/app"].kind) == ("Python", "docs")
    assert (found["go/tool"].language, found["go/tool"].kind) == ("Python", "feature")
    assert found["x/unknown"].language == growth.OTHER


async def test_grow_next_picks_issues_from_the_weakest_skills(db: AsyncSession) -> None:
    db.add(UserSkill(user_id=1, kind="languages", name="Rust", level="learning"))
    rust = cards("rs/one", 2, 90)
    for card in rust:
        card.language, card.languages = "Rust", ["rust"]
    db.add_all(rust)
    db.add_all(cards("py/two", 2, 90))
    await db.commit()
    langs = [growth.Axis("Python", 60, 20, 4, 3)]
    found = await growth.grow_next(db, 1, langs, [], NOW)
    assert len(found) == 2  # one per repo
    assert found[0].skill == "Rust" and found[0].card.repo_full_name == "rs/one"
    assert "none of your pull requests" in found[0].why
    assert found[1].skill == "Python" and "3 merged of 4" in found[1].why
