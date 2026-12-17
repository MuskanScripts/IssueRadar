"""The daily job fills three picks a day: best match, quick win and stretch."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession
from test_jobs import add_user

from conftest import make_card
from firstpr_platform import picks
from firstpr_platform.crypto import TokenBox
from firstpr_platform.db import (
    CatalogueRepo,
    HiddenIssue,
    IssueCard,
    Profile,
    Reservation,
    User,
    UserSkill,
    utcnow,
)
from firstpr_worker import jobs


async def catalogue(ctx: dict[str, Any], sync_db: OrmSession, cards: dict[str, list[Any]]) -> None:
    for repo in cards:
        sync_db.add(CatalogueRepo(full_name=repo, source="pack"))
    sync_db.commit()
    ctx["catalogue"].issues.update(cards)
    await jobs.sync_catalogue(ctx)


def person(sync_db: OrmSession, box: TokenBox, login: str, level: str = "beginner") -> User:
    user = add_user(sync_db, box, login)
    sync_db.add(
        Profile(user_id=user.id, level=level, packs=[], timezone="UTC", onboarded_at=utcnow())
    )
    sync_db.add(UserSkill(user_id=user.id, kind="languages", name="python", level="strong"))
    sync_db.commit()
    return user


def held(sync_db: OrmSession, user: User) -> dict[str, Reservation]:
    sync_db.expire_all()
    rows = sync_db.scalars(
        select(Reservation).where(Reservation.user_id == user.id, Reservation.status == "active")
    )
    return {hold.slot: hold for hold in rows}


async def test_each_slot_gets_the_kind_of_issue_it_is_for(
    ctx: dict[str, Any], sync_db: OrmSession, box: TokenBox
) -> None:
    await catalogue(
        ctx,
        sync_db,
        {
            "a/bugs": [make_card("a/bugs", 1, issue_type="bug", time_bucket="half_a_day")],
            "b/docs": [make_card("b/docs", 1)],
            "c/docs": [make_card("c/docs", 1, issue_type="tests")],
            "d/harder": [make_card("d/harder", 1, tier="intermediate", time_bucket="a_weekend")],
            "e/sick": [make_card("e/sick", 1, health=20)],
        },
    )
    user = person(sync_db, box, "ana")
    assert await jobs.make_daily_picks(ctx) == 1
    picks_now = held(sync_db, user)
    assert set(picks_now) == set(picks.SLOTS)
    assert picks_now["best"].card.tier == "beginner"
    quick = picks_now["quick"].card
    assert quick.time_bucket == "under_an_hour" and (quick.health or 0) >= picks.PICK_MIN_HEALTH
    assert picks_now["stretch"].card.repo_full_name == "d/harder"
    assert len({h.card.repo_full_name for h in picks_now.values()}) == 3

    # Running again keeps the same three.
    before = {slot: h.id for slot, h in picks_now.items()}
    await jobs.make_daily_picks(ctx)
    assert {slot: h.id for slot, h in held(sync_db, user).items()} == before


async def test_a_tie_goes_to_one_slot_and_the_other_repo_to_the_next(
    ctx: dict[str, Any], sync_db: OrmSession, box: TokenBox
) -> None:
    # Two issues exactly as good as each other, in two repos. Both fit best and quick.
    await catalogue(
        ctx,
        sync_db,
        {"x/one": [make_card("x/one", 7)], "y/two": [make_card("y/two", 7)]},
    )
    user = person(sync_db, box, "ben")
    await jobs.make_daily_picks(ctx)
    picks_now = held(sync_db, user)
    assert set(picks_now) == {"best", "quick"}
    assert {h.card.repo_full_name for h in picks_now.values()} == {"x/one", "y/two"}
    first = {slot: h.card.repo_full_name for slot, h in picks_now.items()}

    # The tie breaks the same way every time for the same person and day.
    for hold in picks_now.values():
        sync_db.delete(hold)
    sync_db.commit()
    await jobs.make_daily_picks(ctx)
    assert {slot: h.card.repo_full_name for slot, h in held(sync_db, user).items()} == first


async def test_a_slot_with_no_good_candidate_stays_empty(
    ctx: dict[str, Any], sync_db: OrmSession, box: TokenBox
) -> None:
    # Only long beginner bugs: a best match, but no quick win and no stretch.
    await catalogue(
        ctx,
        sync_db,
        {
            "a/one": [make_card("a/one", 1, issue_type="bug", time_bucket="a_weekend")],
            "b/two": [make_card("b/two", 1, issue_type="bug", time_bucket="a_weekend")],
        },
    )
    user = person(sync_db, box, "cam")
    assert await jobs.make_daily_picks(ctx) == 1
    assert set(held(sync_db, user)) == {"best"}


async def test_one_repo_is_never_picked_twice_in_a_day(
    ctx: dict[str, Any], sync_db: OrmSession, box: TokenBox
) -> None:
    # Every issue fits every slot's rules, but they are all in one repo.
    cards = [make_card("a/only", n, tier="intermediate", issue_type="docs") for n in (1, 2, 3)]
    await catalogue(ctx, sync_db, {"a/only": cards})
    user = person(sync_db, box, "dee")
    await jobs.make_daily_picks(ctx)
    assert len(held(sync_db, user)) == 1


async def test_an_issue_held_for_someone_else_is_not_picked(
    ctx: dict[str, Any], sync_db: OrmSession, box: TokenBox
) -> None:
    await catalogue(ctx, sync_db, {"a/one": [make_card("a/one", 1)]})
    first = person(sync_db, box, "eve")
    second = person(sync_db, box, "fay")
    assert await jobs.make_daily_picks(ctx) == 1
    assert (len(held(sync_db, first)), len(held(sync_db, second))) in {(1, 0), (0, 1)}


async def test_a_dismissed_issue_is_never_picked(
    ctx: dict[str, Any], sync_db: OrmSession, box: TokenBox
) -> None:
    await catalogue(ctx, sync_db, {"a/one": [make_card("a/one", 1)]})
    user = person(sync_db, box, "gus")
    card = sync_db.scalars(select(IssueCard)).one()
    sync_db.add(HiddenIssue(user_id=user.id, card_id=card.id, until=None, created_at=utcnow()))
    sync_db.commit()
    assert await jobs.make_daily_picks(ctx) == 0
    assert held(sync_db, user) == {}
