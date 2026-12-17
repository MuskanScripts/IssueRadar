"""The shared catalogue, for the Repositories page: every repo, healthiest first.

It says which repos are new, and which trending repos leave at the next daily swap,
so people can keep the ones they like (adding a repo to My repos keeps it).
Read from the database only: nothing here calls GitHub.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_api.deps import current_user, get_db
from firstpr_platform import promote
from firstpr_platform.db import RepoProfile, User, Watch, utcnow

router = APIRouter()

SOURCE_LABELS = {
    "pack": "Starter pack",
    "admin": "Added by FirstPR",
    promote.COMMUNITY: "Added by the community",
    promote.TRENDING: "Trending",
}


class CatalogueRepoOut(BaseModel):
    full_name: str
    source: str
    source_label: str
    added_at: datetime
    analysed: bool
    health: int | None
    free_issues: int
    language: str | None
    stars: int | None
    description: str | None = None
    # Joined in the last few days.
    new: bool
    # A trending repo that leaves at the next daily swap unless someone keeps it.
    leaving_next: bool
    # Only trending repos rotate; the rest stay.
    rotates: bool
    keepers: int
    kept_by_you: bool


class CatalogueOut(BaseModel):
    repos: list[CatalogueRepoOut]
    trending_count: int
    trending_cap: int
    swaps_per_day: int
    new_days: int


@router.get("/catalogue", response_model=CatalogueOut)
async def catalogue(
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> CatalogueOut:
    now = utcnow()
    entries = await promote.overview(db)
    trending = sum(e.source == promote.TRENDING for e in entries)
    leaving = (
        {e.full_name for e in promote.leaving_order(entries, now)[: promote.ROTATE_PER_DAY]}
        if trending >= promote.TRENDING_CAP
        else set()
    )
    mine = {
        n.lower()
        for n in await db.scalars(
            select(func.lower(Watch.repo_full_name)).where(Watch.user_id == user.id)
        )
    }
    descriptions = {
        n.lower(): d
        for n, d in (await db.execute(select(RepoProfile.full_name, RepoProfile.description))).all()
    }
    return CatalogueOut(
        repos=[
            CatalogueRepoOut(
                full_name=e.full_name,
                source=e.source,
                source_label=SOURCE_LABELS.get(e.source, e.source),
                added_at=e.added_at,
                analysed=e.analysed,
                health=e.health,
                free_issues=e.free_issues,
                language=e.language,
                stars=e.stars,
                description=descriptions.get(e.full_name.lower()),
                new=promote.is_new(e, now),
                leaving_next=e.full_name in leaving,
                rotates=e.source == promote.TRENDING,
                keepers=e.keepers,
                kept_by_you=e.full_name.lower() in mine,
            )
            for e in entries
        ],
        trending_count=trending,
        trending_cap=promote.TRENDING_CAP,
        swaps_per_day=promote.ROTATE_PER_DAY,
        new_days=promote.GRACE.days,
    )
