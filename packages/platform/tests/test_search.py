"""Search: issues, repos and people from stored data, limited to what each user may see.

Runs on SQLite, and on PostgreSQL's full-text search too when FIRSTPR_TEST_DATABASE_URL
is set (CI sets it).
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from firstpr_platform import search
from firstpr_platform.db import (
    Base,
    CatalogueRepo,
    IssueCard,
    Profile,
    User,
    Watch,
    database_url,
    session_factory,
)

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
BACKENDS = ["sqlite"]
if os.environ.get("FIRSTPR_TEST_DATABASE_URL"):
    BACKENDS.append("postgres")


@pytest.fixture(params=BACKENDS)
async def db(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[AsyncSession]:
    if request.param == "postgres":
        url = database_url(os.environ["FIRSTPR_TEST_DATABASE_URL"])
    else:
        url = f"sqlite+aiosqlite:///{tmp_path / 's.db'}"
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with session_factory(engine)() as session:
        yield session
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


def card(repo: str, number: int, title: str, **values: object) -> IssueCard:
    fields: dict[str, object] = {
        "repo_full_name": repo,
        "number": number,
        "title": title,
        "url": None,
        "labels": [],
        "repo_description": None,
        "language": "Python",
        "languages": ["python"],
        "frameworks": [],
        "domains": [],
        "paths": [],
        "stars": 100,
        "comments": 0,
        "updated_at": NOW,
        "availability": "free",
        "availability_reasons": [],
        "tier": "beginner",
        "difficulty_score": 10,
        "time_bucket": "under_an_hour",
        "issue_type": "docs",
        "difficulty_reasons": [],
        "discussion_first": False,
        "health": 80,
        "health_reasons": [],
        "checklist": [],
        "changed_at": NOW,
        "refreshed_at": NOW,
    }
    fields.update(values)
    return IssueCard(**fields)


PEOPLE = [(1, "ada", "Ada Lovelace", True), (2, "grace-h", "Grace Hopper", False)]


@pytest.fixture
async def stocked(db: AsyncSession) -> AsyncSession:
    # Users first: their profiles point at them.
    db.add_all([User(id=uid, handle=handle, name=name) for uid, handle, name, _ in PEOPLE])
    await db.flush()
    db.add_all([Profile(user_id=uid, public=public) for uid, _, _, public in PEOPLE])
    db.add_all(
        [
            CatalogueRepo(full_name="pallets/flask", source="pack"),
            CatalogueRepo(full_name="astral-sh/ruff", source="pack"),
            CatalogueRepo(full_name="gone/away", source="pack", opted_out_at=NOW),
            card(
                "pallets/flask", 1, "Document the config loader", repo_description="A web framework"
            ),
            card(
                "pallets/flask", 2, "Fix typo in the tutorial", repo_description="A web framework"
            ),
            card("astral-sh/ruff", 7, "Add a rule for unused imports", language="Rust"),
            card("gone/away", 3, "Document everything"),
            # Only user 2 watches this one, so only they may find it.
            card("someone/private-notes", 4, "Document the notes format"),
            Watch(user_id=2, repo_full_name="someone/private-notes"),
        ]
    )
    await db.commit()
    return db


def test_words_keep_letters_and_digits_only() -> None:
    assert search.words("  Flask/ROUTING   v2 ") == ["flask", "routing", "v2"]
    assert search.words("a&b|c:*!(d)") == ["a", "b", "c", "d"]
    assert search.words("snake_case-name") == ["snake", "case", "name"]
    assert search.words("%%% ___") == []
    assert len(search.words("one two three four five six seven eight")) == search.MAX_WORDS


async def test_finds_issues_by_title_and_repo_with_partial_words(stocked: AsyncSession) -> None:
    found = await search.search(stocked, 1, "docum")
    assert [(i.repo, i.number) for i in found.issues] == [("pallets/flask", 1)]

    by_repo = await search.search(stocked, 1, "flas")
    assert {(i.repo, i.number) for i in by_repo.issues} == {
        ("pallets/flask", 1),
        ("pallets/flask", 2),
    }
    # Every word has to match.
    both = await search.search(stocked, 1, "flask typo")
    assert [i.number for i in both.issues] == [2]


async def test_repos_come_once_with_their_issue_count(stocked: AsyncSession) -> None:
    found = await search.search(stocked, 1, "framework")
    assert found.repos == [
        search.RepoHit(
            full_name="pallets/flask",
            description="A web framework",
            language="Python",
            open_issues=2,
        )
    ]
    assert [r.full_name for r in (await search.search(stocked, 1, "ruff")).repos] == [
        "astral-sh/ruff"
    ]


async def test_opted_out_and_other_peoples_repos_stay_hidden(stocked: AsyncSession) -> None:
    mine = await search.search(stocked, 1, "document")
    assert {i.repo for i in mine.issues} == {"pallets/flask"}
    theirs = await search.search(stocked, 2, "document")
    assert {i.repo for i in theirs.issues} == {"pallets/flask", "someone/private-notes"}


async def test_only_public_profiles_are_found(stocked: AsyncSession) -> None:
    assert [p.handle for p in (await search.search(stocked, 1, "lovelace")).people] == ["ada"]
    assert (await search.search(stocked, 1, "grace")).people == []


async def test_limits_kinds_and_short_queries(stocked: AsyncSession) -> None:
    assert len((await search.search(stocked, 1, "flask", limit=1)).issues) == 1
    only = await search.search(stocked, 1, "flask", only="repos")
    assert only.issues == [] and only.people == [] and len(only.repos) == 1
    for short in ("", "a", "  ", "!!"):
        empty = await search.search(stocked, 1, short)
        assert empty == search.Results(issues=[], repos=[], people=[])
    nothing = await search.search(stocked, 1, "zebra")
    assert nothing == search.Results(issues=[], repos=[], people=[])


@pytest.mark.skipif("postgres" not in BACKENDS, reason="needs Postgres")
async def test_postgres_uses_the_search_index(db: AsyncSession) -> None:
    if db.get_bind().dialect.name != "postgresql":
        pytest.skip("SQLite run")
    await db.execute(text("SET enable_seqscan = off"))
    plan = await db.execute(
        text(
            "EXPLAIN SELECT id FROM issue_cards WHERE to_tsvector('simple', (title || ' ') "
            "|| translate(repo_full_name, '/-_.', '    ')) @@ to_tsquery('simple', 'flask:*')"
        )
    )
    assert "ix_issue_cards_search" in "\n".join(row[0] for row in plan)
