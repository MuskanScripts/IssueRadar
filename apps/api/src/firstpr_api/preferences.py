"""A user's own weights and filters: how Trending and their issues are ranked."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_api.deps import current_user, get_db, require_csrf
from firstpr_platform import preferences as prefs
from firstpr_platform.db import Profile, User

router = APIRouter()

Weight = Field(ge=0, le=prefs.MAX_WEIGHT)
Kind = Literal["docs", "tests", "bug", "feature", "refactor", "ci"]
Size = Literal["small", "medium", "large"]


class TrendingWeights(BaseModel):
    stars: int = Weight
    forks: int = Weight
    commits: int = Weight
    good_issues: int = Weight


class RankingWeights(BaseModel):
    tier_fit: int = Weight
    repo_health: int = Weight
    stack_fit: int = Weight
    freshness: int = Weight
    low_competition: int = Weight


class Choice(BaseModel):
    key: str
    label: str


class Defaults(BaseModel):
    trending: TrendingWeights
    ranking: RankingWeights


class Options(BaseModel):
    trending: list[Choice]
    ranking: list[Choice]
    kinds: list[str]
    sizes: list[Choice]


class PreferencesIn(BaseModel):
    trending: TrendingWeights
    ranking: RankingWeights
    # Empty means every kind / every size.
    kinds: list[Kind] = Field(default_factory=list, max_length=len(prefs.ISSUE_KINDS))
    min_health: int = Field(default=0, ge=0, le=100)
    sizes: list[Size] = Field(default_factory=list, max_length=len(prefs.SIZES))
    skip_discussion_first: bool = False


class PreferencesOut(PreferencesIn):
    defaults: Defaults
    options: Options


def _out(chosen: prefs.Prefs) -> PreferencesOut:
    return PreferencesOut(
        trending=TrendingWeights(**chosen.trending),
        ranking=RankingWeights(**chosen.ranking),
        kinds=chosen.kinds,
        min_health=chosen.min_health,
        sizes=chosen.sizes,
        skip_discussion_first=chosen.skip_discussion_first,
        defaults=Defaults(
            trending=TrendingWeights(**prefs.TRENDING_DEFAULTS),
            ranking=RankingWeights(**prefs.ranking_defaults()),
        ),
        options=Options(
            trending=[Choice(key=k, label=v) for k, v in prefs.TRENDING_LABELS.items()],
            ranking=[Choice(key=k, label=prefs.RANKING_LABELS[k]) for k in prefs.RANKING_KEYS],
            kinds=list(prefs.ISSUE_KINDS),
            sizes=[Choice(key=k, label=v) for k, v in prefs.SIZE_LABELS.items()],
        ),
    )


@router.get("/me/preferences", response_model=PreferencesOut)
async def get_preferences(
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> PreferencesOut:
    profile = await db.get(Profile, user.id)
    return _out(prefs.from_json(profile.prefs if profile else None))


@router.put("/me/preferences", response_model=PreferencesOut, dependencies=[Depends(require_csrf)])
async def save_preferences(
    body: PreferencesIn,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> PreferencesOut:
    if not any(body.trending.model_dump().values()):
        raise HTTPException(422, "Give at least one Trending weight more than 0.")
    if not any(body.ranking.model_dump().values()):
        raise HTTPException(422, "Give at least one issue ranking weight more than 0.")
    chosen = prefs.from_json(body.model_dump())
    profile = await db.get(Profile, user.id)
    if profile is None:
        profile = Profile(user_id=user.id)
        db.add(profile)
    profile.prefs = chosen.to_json()
    await db.commit()
    return _out(chosen)
