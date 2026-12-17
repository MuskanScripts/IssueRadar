"""One repo's page: header, health with its parts, commits per week, and issues by fit.

From the database only (the worker's repo profile and issue cards): no GitHub calls.
Following a repo uses the watches API (POST /me/watches).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_api.catalogue import SOURCE_LABELS
from firstpr_api.deps import current_user, get_db
from firstpr_api.issues import IssueOut, issue_out
from firstpr_platform import picks
from firstpr_platform.db import (
    ACTIVE,
    CatalogueRepo,
    IssueCard,
    RepoProfile,
    RepoSync,
    Reservation,
    User,
    Watch,
    utcnow,
)

router = APIRouter()

PARTS = {
    "first_response": "First reply time",
    "outside_merge_rate": "Outside pull requests accepted",
    "recent_commit": "Recent commits",
    "pr_backlog": "Open pull request backlog",
    "contributor_docs": "Contributing guide and templates",
}
MAX_ISSUES = 50


class Part(BaseModel):
    key: str
    label: str
    # 0-100; None when there is not enough data to say.
    value: int | None
    detail: str


class Tests(BaseModel):
    found: bool
    commands: list[str]
    source: str | None


class RepoPage(BaseModel):
    full_name: str
    description: str | None
    html_url: str
    language: str | None
    stars: int | None
    forks: int | None
    archived: bool
    in_catalogue: bool
    source_label: str | None
    followed_by_you: bool
    health: int | None
    parts: list[Part]
    # False when no part has data yet (first sync not done, or too little activity).
    enough_data: bool
    health_reasons: list[str]
    tests: Tests
    contributing_url: str | None
    # Oldest first; None until GitHub has counted them.
    weekly_commits: list[int] | None
    synced_at: datetime | None
    issues: list[IssueOut]
    open_issues: int


def _detail(key: str, facts: dict[str, Any], tooling: dict[str, Any]) -> str:
    if key == "first_response" and facts.get("reply_median_days") is not None:
        samples = facts.get("reply_samples") or 0
        return f"Median {facts['reply_median_days']} days to a first reply ({samples} issues)"
    if key == "outside_merge_rate" and facts.get("outside_prs_decided"):
        return f"{facts.get('outside_prs_accepted', 0)} of {facts['outside_prs_decided']} accepted"
    if key == "recent_commit" and facts.get("pushed_at"):
        return f"Last push {str(facts['pushed_at'])[:10]}"
    if key == "contributor_docs" and tooling.get("contributing_url"):
        return "Has a CONTRIBUTING guide"
    return ""


def _reasons(profile: RepoProfile | None, first: IssueCard | None) -> list[str]:
    if profile is not None:
        return list(profile.health_reasons)
    return list(first.health_reasons) if first is not None else []


@router.get("/repos/{owner}/{name}", response_model=RepoPage)
async def repo_page(
    owner: str,
    name: str,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> RepoPage:
    full = f"{owner}/{name}"
    key = full.lower()
    profile = await db.scalar(select(RepoProfile).where(func.lower(RepoProfile.full_name) == key))
    entry = await db.scalar(select(CatalogueRepo).where(func.lower(CatalogueRepo.full_name) == key))
    cards = list(
        await db.scalars(select(IssueCard).where(func.lower(IssueCard.repo_full_name) == key))
    )
    if profile is None and entry is None and not cards:
        raise HTTPException(404, f"FirstPR has not synced {full} yet. Add it in My Repositories.")
    first = cards[0] if cards else None
    if profile is not None:
        full = profile.full_name
    elif entry is not None:
        full = entry.full_name
    elif first is not None:
        full = first.repo_full_name

    raw_parts: dict[str, Any] = dict(profile.health_parts) if profile else {}
    facts: dict[str, Any] = dict(profile.facts) if profile else {}
    tooling: dict[str, Any] = dict(profile.tooling) if profile else {}
    parts = [
        Part(
            key=k,
            label=label,
            value=round(float(raw_parts[k]) * 100) if raw_parts.get(k) is not None else None,
            detail=_detail(k, facts, tooling),
        )
        for k, label in PARTS.items()
    ]
    tests = list(tooling.get("test") or [])

    taste = await picks.load_taste(db, user.id)
    now = utcnow()
    mine = set(
        await db.scalars(
            select(Reservation.card_id).where(
                Reservation.user_id == user.id, Reservation.status == ACTIVE
            )
        )
    )
    scored = [(card, picks.fit(card, taste, now)) for card in cards]
    open_ = [(c, r) for c, r in scored if r is not None]
    open_.sort(key=lambda pair: (-(pair[1].score if pair[1] else 0), pair[0].number))
    followed = await db.scalar(
        select(Watch.id).where(Watch.user_id == user.id, func.lower(Watch.repo_full_name) == key)
    )
    sync = await db.scalar(select(RepoSync).where(func.lower(RepoSync.full_name) == key))
    return RepoPage(
        full_name=full,
        description=profile.description if profile else first.repo_description if first else None,
        html_url=(profile.html_url if profile else None) or f"https://github.com/{full}",
        language=profile.language if profile else first.language if first else None,
        stars=profile.stars if profile else first.stars if first else None,
        forks=profile.forks if profile else None,
        archived=profile.archived if profile else False,
        in_catalogue=entry is not None and entry.opted_out_at is None,
        source_label=SOURCE_LABELS.get(entry.source) if entry else None,
        followed_by_you=followed is not None,
        health=profile.health if profile else first.health if first else None,
        parts=parts,
        enough_data=any(p.value is not None for p in parts),
        health_reasons=_reasons(profile, first),
        tests=Tests(found=bool(tests), commands=tests, source=tooling.get("test_from")),
        contributing_url=tooling.get("contributing_url"),
        weekly_commits=list(profile.weekly_commits) if profile and profile.weekly_commits else None,
        synced_at=sync.synced_at if sync else None,
        issues=[issue_out(c, r, c.id in mine) for c, r in open_[:MAX_ISSUES]],
        open_issues=len(open_),
    )
