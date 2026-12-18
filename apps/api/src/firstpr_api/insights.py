"""/radar and /insights: the user's skills and work, from what FirstPR already stored.

No GitHub calls: tracked pull requests, workspaces, repo profiles and issue cards.
"""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_api.deps import current_user, get_db
from firstpr_api.issues import IssueOut, issue_out
from firstpr_platform import growth
from firstpr_platform.db import IssueCard, RepoProfile, TrackedPull, User, Workspace, utcnow

router = APIRouter()
MONTHS = 12


class AxisOut(BaseModel):
    name: str
    score: int
    then: int
    pulls: int
    merged: int


class GrowOut(BaseModel):
    skill: str
    why: str
    issue: IssueOut


class RadarOut(BaseModel):
    by_language: list[AxisOut]
    by_kind: list[AxisOut]
    pulls: int
    then_days: int
    merged_points: int
    open_points: int
    grow: list[GrowOut]


def _axes(items: list[growth.Axis]) -> list[AxisOut]:
    return [AxisOut(**vars(a)) for a in items]


@router.get("/me/radar", response_model=RadarOut)
async def radar(
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> RadarOut:
    now = utcnow()
    items = await growth.pull_skills(db, user.id)
    languages = growth.axes(items, now, "language")
    kinds = growth.axes(items, now, "kind")
    grow = await growth.grow_next(db, user.id, languages, kinds, now)
    return RadarOut(
        by_language=_axes(languages),
        by_kind=_axes(kinds),
        pulls=len(items),
        then_days=growth.THEN_DAYS,
        merged_points=growth.MERGED_POINTS,
        open_points=growth.OPEN_POINTS,
        grow=[GrowOut(skill=g.skill, why=g.why, issue=issue_out(g.card, g.fit)) for g in grow],
    )


class Month(BaseModel):
    month: str  # YYYY-MM
    opened: int
    merged: int


class LanguageCount(BaseModel):
    language: str
    repos: int


class ReplyTime(BaseModel):
    repo: str
    # Median days to a maintainer's first reply; None when there is not enough data.
    median_days: float | None
    samples: int


class InsightsOut(BaseModel):
    months: list[Month]
    pulls: int
    merged: int
    # Median days from opening to merging, over merged pull requests.
    merge_days_median: float | None
    languages: list[LanguageCount]
    replies: list[ReplyTime]


def month_keys(now: datetime, count: int = MONTHS) -> list[str]:
    """The last `count` months, oldest first, as YYYY-MM."""
    year, month = now.year, now.month
    out = []
    for _ in range(count):
        out.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return out[::-1]


@router.get("/me/insights", response_model=InsightsOut)
async def insights(
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> InsightsOut:
    now = utcnow()
    pulls = list(await db.scalars(select(TrackedPull).where(TrackedPull.user_id == user.id)))
    keys = month_keys(now)
    opened: Counter[str] = Counter()
    merged: Counter[str] = Counter()
    merge_days: list[float] = []
    for p in pulls:
        if p.opened_at:
            opened[p.opened_at.strftime("%Y-%m")] += 1
        if p.merged and p.closed_at:
            merged[p.closed_at.strftime("%Y-%m")] += 1
            if p.opened_at:
                merge_days.append((p.closed_at - p.opened_at).total_seconds() / 86400)

    # Repos the user worked in: their pull requests and their workspaces.
    names = {p.repo_full_name for p in pulls} | set(
        await db.scalars(select(Workspace.repo_full_name).where(Workspace.user_id == user.id))
    )
    keys_lower = {n.lower(): n for n in names}
    profiles = {
        p.full_name.lower(): p
        for p in await db.scalars(
            select(RepoProfile).where(func.lower(RepoProfile.full_name).in_(keys_lower))
        )
    }
    cards: dict[str, IssueCard] = {}
    for card in await db.scalars(
        select(IssueCard).where(func.lower(IssueCard.repo_full_name).in_(keys_lower))
    ):
        cards.setdefault(card.repo_full_name.lower(), card)
    languages: Counter[str] = Counter()
    replies: list[ReplyTime] = []
    for key, name in sorted(keys_lower.items()):
        profile, first = profiles.get(key), cards.get(key)
        language = (profile.language if profile else None) or (first.language if first else None)
        languages[language or growth.OTHER] += 1
        facts = (profile.facts if profile else None) or (first.repo_facts if first else None) or {}
        days = facts.get("reply_median_days")
        replies.append(
            ReplyTime(
                repo=name,
                median_days=float(days) if days is not None else None,
                samples=int(facts.get("reply_samples") or 0),
            )
        )
    replies.sort(key=lambda r: (r.median_days is None, r.median_days or 0, r.repo.lower()))
    return InsightsOut(
        months=[Month(month=k, opened=opened[k], merged=merged[k]) for k in keys],
        pulls=len(pulls),
        merged=sum(1 for p in pulls if p.merged),
        merge_days_median=round(statistics.median(merge_days), 1) if merge_days else None,
        languages=[
            LanguageCount(language=lang, repos=count)
            for lang, count in sorted(languages.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        replies=replies,
    )
