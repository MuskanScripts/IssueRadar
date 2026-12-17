"""Saved views: Explore filters and sort under a name, kept with the account."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_api.deps import current_user, get_db, require_csrf
from firstpr_platform.db import SavedView, User, utcnow

router = APIRouter()

MAX_VIEWS = 20
# The Explore address parameters a view may keep; anything else is refused.
QUERY_KEYS = {
    "q",
    "level",
    "time",
    "kind",
    "language",
    "skill",
    "fresh",
    "min_health",
    "quiet",
    "no_proposal",
    "sort",
    "order",
    "seed",
    "view",
}


def _clean_name(value: str) -> str:
    name = " ".join(value.split())
    if not name:
        raise ValueError("Give the view a name")
    return name


class ViewIn(BaseModel):
    name: str = Field(max_length=60)
    query: dict[str, list[str]]

    _name = field_validator("name")(_clean_name)

    @field_validator("query")
    @classmethod
    def _known(cls, query: dict[str, list[str]]) -> dict[str, list[str]]:
        unknown = set(query) - QUERY_KEYS
        if unknown:
            raise ValueError(f"Not an Explore filter: {', '.join(sorted(unknown))}")
        for values in query.values():
            if len(values) > 10 or any(len(v) > 200 for v in values):
                raise ValueError("Too many or too long filter values")
        return {key: values for key, values in query.items() if values}


class RenameIn(BaseModel):
    name: str = Field(max_length=60)

    _name = field_validator("name")(_clean_name)


class ViewOut(BaseModel):
    id: int
    name: str
    query: dict[str, list[str]]
    created_at: datetime


def _out(view: SavedView) -> ViewOut:
    return ViewOut(id=view.id, name=view.name, query=view.query, created_at=view.created_at)


async def _name_taken(db: AsyncSession, user: User, name: str, but: int | None = None) -> None:
    query = select(SavedView.id).where(
        SavedView.user_id == user.id, func.lower(SavedView.name) == name.lower()
    )
    if but is not None:
        query = query.where(SavedView.id != but)
    if await db.scalar(query) is not None:
        raise HTTPException(409, f"You already have a view called {name}")


async def _mine(db: AsyncSession, user: User, view_id: int) -> SavedView:
    view = await db.get(SavedView, view_id)
    if view is None or view.user_id != user.id:
        raise HTTPException(404, "No such view")
    return view


@router.get("/me/views", response_model=list[ViewOut])
async def list_views(
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[ViewOut]:
    rows = await db.scalars(
        select(SavedView)
        .where(SavedView.user_id == user.id)
        .order_by(SavedView.created_at, SavedView.id)
    )
    return [_out(view) for view in rows]


@router.post(
    "/me/views", response_model=ViewOut, status_code=201, dependencies=[Depends(require_csrf)]
)
async def save_view(
    body: ViewIn,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ViewOut:
    count = await db.scalar(
        select(func.count()).select_from(SavedView).where(SavedView.user_id == user.id)
    )
    if (count or 0) >= MAX_VIEWS:
        raise HTTPException(409, f"You can keep {MAX_VIEWS} views. Delete one to save another.")
    await _name_taken(db, user, body.name)
    view = SavedView(user_id=user.id, name=body.name, query=body.query, created_at=utcnow())
    db.add(view)
    await db.commit()
    return _out(view)


@router.patch("/me/views/{view_id}", response_model=ViewOut, dependencies=[Depends(require_csrf)])
async def rename_view(
    view_id: int,
    body: RenameIn,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> ViewOut:
    view = await _mine(db, user, view_id)
    await _name_taken(db, user, body.name, but=view.id)
    view.name = body.name
    await db.commit()
    return _out(view)


@router.delete("/me/views/{view_id}", status_code=204, dependencies=[Depends(require_csrf)])
async def delete_view(
    view_id: int,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    await db.delete(await _mine(db, user, view_id))
    await db.commit()
