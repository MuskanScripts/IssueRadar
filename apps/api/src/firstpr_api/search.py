"""The top-bar search: issues, repos and people, from stored data only (never GitHub)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_api.deps import current_user, get_db
from firstpr_platform import search as finder
from firstpr_platform.db import User
from issueradar.models import Availability

router = APIRouter()


class IssueResult(BaseModel):
    repo: str
    number: int
    title: str
    language: str | None
    tier: str
    availability_label: str


class RepoResult(BaseModel):
    full_name: str
    description: str | None
    language: str | None
    open_issues: int


class PersonResult(BaseModel):
    handle: str
    name: str | None
    avatar_url: str | None


class SearchResults(BaseModel):
    query: str
    # False when the query was too short to search; the lists are empty then.
    searched: bool
    issues: list[IssueResult]
    repos: list[RepoResult]
    people: list[PersonResult]


def _label(availability: str) -> str:
    try:
        return Availability(availability).label
    except ValueError:
        return availability


@router.get("/search", response_model=SearchResults)
async def search(
    q: str = Query(default="", max_length=200),
    kind: Literal["issues", "repos", "people"] | None = None,
    limit: int = Query(default=5, ge=1, le=50),
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> SearchResults:
    words = finder.words(q)
    searched = len("".join(words)) >= finder.MIN_LENGTH
    found = await finder.search(db, user.id, q, limit=limit, only=kind)
    return SearchResults(
        query=q.strip(),
        searched=searched,
        issues=[
            IssueResult(
                repo=i.repo,
                number=i.number,
                title=i.title,
                language=i.language,
                tier=i.tier,
                availability_label=_label(i.availability),
            )
            for i in found.issues
        ],
        repos=[
            RepoResult(
                full_name=r.full_name,
                description=r.description,
                language=r.language,
                open_issues=r.open_issues,
            )
            for r in found.repos
        ],
        people=[
            PersonResult(handle=p.handle, name=p.name, avatar_url=p.avatar_url)
            for p in found.people
        ],
    )
