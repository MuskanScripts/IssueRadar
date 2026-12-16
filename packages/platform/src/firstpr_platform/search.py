"""Search across FirstPR: issues, repos and people, from stored data only.

Nothing here talks to GitHub. Issues and repos come from the issue cards the worker
writes, limited to the repos this user may see (the catalogue and their own watched
repos, minus opt-outs). People are only those who made their profile public.

On PostgreSQL every word is a prefix match in a full-text index ("flas" finds flask);
on SQLite, used in tests, each word has to appear somewhere in the same text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import and_, desc, func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_platform import picks
from firstpr_platform.db import (
    ISSUE_DOCUMENT,
    PERSON_DOCUMENT,
    REPO_DOCUMENT,
    IssueCard,
    Profile,
    User,
)

Kind = Literal["issues", "repos", "people"]
KINDS: tuple[Kind, ...] = ("issues", "repos", "people")

MIN_LENGTH = 2  # shorter queries match too much to be useful
MAX_WORDS = 6
MAX_WORD = 40


@dataclass(frozen=True)
class IssueHit:
    repo: str
    number: int
    title: str
    language: str | None
    tier: str
    availability: str


@dataclass(frozen=True)
class RepoHit:
    full_name: str
    description: str | None
    language: str | None
    open_issues: int


@dataclass(frozen=True)
class PersonHit:
    handle: str
    name: str | None
    avatar_url: str | None


@dataclass
class Results:
    issues: list[IssueHit]
    repos: list[RepoHit]
    people: list[PersonHit]


def words(query: str) -> list[str]:
    """The words to look for: letters and digits only, lower case.

    Punctuation splits words, the same way the index splits "pallets/flask", and no
    character that means something to tsquery or LIKE can get through.
    """
    found = re.findall(r"[^\W_]+", query.lower())
    return [w[:MAX_WORD] for w in found][:MAX_WORDS]


def _postgres(db: AsyncSession) -> bool:
    return db.get_bind().dialect.name == "postgresql"


def _matches(db: AsyncSession, document: Any, plain: list[Any], found: list[str]) -> Any:
    if _postgres(db):
        query = " & ".join(f"{w}:*" for w in found)
        return document.op("@@")(func.to_tsquery(literal_column("'simple'"), query))
    text: Any = func.lower(plain[0])
    for part in plain[1:]:
        text = text.op("||")(" ").op("||")(func.lower(func.coalesce(part, "")))
    return and_(*(text.like(f"%{w}%") for w in found))


def _best_first(
    db: AsyncSession, document: Any, found: list[str], *, grouped: bool = False
) -> list[Any]:
    """Best match first on PostgreSQL. SQLite has no ranking, so the caller's own order decides."""
    if not _postgres(db):
        return []
    query = " & ".join(f"{w}:*" for w in found)
    rank = func.ts_rank(document, func.to_tsquery(literal_column("'simple'"), query))
    return [desc(func.max(rank) if grouped else rank)]


async def _issues(
    db: AsyncSession, names: set[str], found: list[str], limit: int
) -> list[IssueHit]:
    match = _matches(db, ISSUE_DOCUMENT, [IssueCard.title, IssueCard.repo_full_name], found)
    rows = await db.scalars(
        select(IssueCard)
        .where(func.lower(IssueCard.repo_full_name).in_(names), match)
        .order_by(*_best_first(db, ISSUE_DOCUMENT, found), desc(IssueCard.stars), IssueCard.id)
        .limit(limit)
    )
    return [
        IssueHit(
            repo=card.repo_full_name,
            number=card.number,
            title=card.title,
            language=card.language,
            tier=card.tier,
            availability=card.availability,
        )
        for card in rows
    ]


async def _repos(db: AsyncSession, names: set[str], found: list[str], limit: int) -> list[RepoHit]:
    match = _matches(
        db, REPO_DOCUMENT, [IssueCard.repo_full_name, IssueCard.repo_description], found
    )
    rows = await db.execute(
        select(
            IssueCard.repo_full_name,
            func.max(IssueCard.repo_description),
            func.max(IssueCard.language),
            func.count(),
        )
        .where(func.lower(IssueCard.repo_full_name).in_(names), match)
        .group_by(IssueCard.repo_full_name)
        .order_by(
            *_best_first(db, REPO_DOCUMENT, found, grouped=True),
            desc(func.max(IssueCard.stars)),
            IssueCard.repo_full_name,
        )
        .limit(limit)
    )
    return [
        RepoHit(full_name=name, description=description, language=language, open_issues=count)
        for name, description, language, count in rows
    ]


async def _people(db: AsyncSession, found: list[str], limit: int) -> list[PersonHit]:
    match = _matches(db, PERSON_DOCUMENT, [User.handle, User.name], found)
    rows = await db.execute(
        select(User.handle, User.name, User.avatar_url)
        .join(Profile, Profile.user_id == User.id)
        .where(Profile.public.is_(True), match)
        .order_by(*_best_first(db, PERSON_DOCUMENT, found), desc(User.xp), User.handle)
        .limit(limit)
    )
    return [PersonHit(handle=h, name=n, avatar_url=a) for h, n, a in rows]


async def search(
    db: AsyncSession, user_id: int, query: str, *, limit: int = 5, only: Kind | None = None
) -> Results:
    """Up to `limit` of each kind (or of `only`). Empty when the query is too short."""
    results = Results(issues=[], repos=[], people=[])
    found = words(query)
    if not found or len("".join(found)) < MIN_LENGTH:
        return results
    if only in (None, "issues", "repos"):
        names = await picks.pool(db, user_id, picks.Taste())
        if names:
            if only in (None, "issues"):
                results.issues = await _issues(db, names, found, limit)
            if only in (None, "repos"):
                results.repos = await _repos(db, names, found, limit)
    if only in (None, "people"):
        results.people = await _people(db, found, limit)
    return results
