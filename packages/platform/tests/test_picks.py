"""Fit and the daily pick: levels and skills, a new day, holds running out."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from firstpr_platform import picks
from firstpr_platform.db import (
    Base,
    CatalogueRepo,
    IssueCard,
    Profile,
    Reservation,
    User,
    UserSkill,
    session_factory,
)
from issueradar.engine.stack import SkillProfile
from issueradar.models import Tier

NOW = datetime(2026, 10, 5, 12, 0, tzinfo=UTC)


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'p.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with session_factory(engine)() as session:
        yield session
    await engine.dispose()


async def best(db: AsyncSession, user_id: int, now: datetime) -> Reservation | None:
    """Today's best-match pick."""
    return (await picks.todays_picks(db, user_id, now))[picks.BEST]


def card(number: int, **values: object) -> IssueCard:
    defaults: dict[str, object] = {
        "repo_full_name": "pallets/flask",
        "number": number,
        "title": f"Issue {number}",
        "url": None,
        "labels": [],
        "language": "Python",
        "languages": ["python"],
        "frameworks": [],
        "domains": [],
        "paths": [],
        "stars": 10,
        "comments": 0,
        "updated_at": NOW - timedelta(days=2),
        "availability": "free",
        "availability_reasons": ["Free"],
        "tier": "beginner",
        "difficulty_score": 10,
        "time_bucket": "under_an_hour",
        "issue_type": "docs",
        "difficulty_reasons": [],
        "discussion_first": False,
        "health": 75,
        "health_reasons": [],
        "checklist": [],
        "changed_at": NOW,
        "refreshed_at": NOW,
    }
    return IssueCard(**{**defaults, **values})


async def setup(db: AsyncSession, users: int = 1, cards: int = 3, tz: str = "UTC") -> None:
    db.add(CatalogueRepo(full_name="pallets/flask", source="pack"))
    for user_id in range(1, users + 1):
        db.add(User(id=user_id, handle=f"u{user_id}"))
        db.add(Profile(user_id=user_id, level="beginner", packs=[], timezone=tz, onboarded_at=NOW))
    db.add_all(card(n) for n in range(1, cards + 1))
    await db.commit()


def test_level_and_skills_change_the_fit() -> None:
    issue = card(1, tier="intermediate")
    beginner = picks.fit(issue, picks.Taste(level=Tier.BEGINNER), NOW)
    intermediate = picks.fit(issue, picks.Taste(level=Tier.INTERMEDIATE), NOW)
    assert beginner and intermediate and intermediate.score > beginner.score
    assert "one step above" in " ".join(beginner.why)

    strong = picks.Taste(skills=SkillProfile(languages={"python": "strong"}))
    other = picks.Taste(skills=SkillProfile(languages={"go": "strong"}))
    knows = picks.fit(card(2), strong, NOW)
    does_not = picks.fit(card(2), other, NOW)
    assert knows and does_not and knows.score > does_not.score
    assert "Uses what you know: python (strong)" in knows.why
    assert picks.fit(card(3, availability="has_pr"), strong, NOW) is None


async def test_one_pick_a_day_and_a_new_one_tomorrow(db: AsyncSession) -> None:
    await setup(db)
    first = await best(db, 1, NOW)
    assert first is not None and first.day == "2026-10-05"
    same = await best(db, 1, NOW + timedelta(hours=3))
    assert same is not None and same.id == first.id

    tomorrow = await best(db, 1, NOW + timedelta(days=1))
    assert tomorrow is not None and tomorrow.card_id != first.card_id
    old = await db.get(Reservation, first.id)
    assert old is not None and old.status == picks.EXPIRED


async def test_the_day_follows_the_users_time_zone(db: AsyncSession) -> None:
    await setup(db, tz="Asia/Kolkata")
    late = datetime(2026, 10, 5, 19, 0, tzinfo=UTC)  # 00:30 on the 6th in India
    pick = await best(db, 1, late)
    assert pick is not None and pick.day == "2026-10-06"


async def test_holds_run_out_after_48_hours(db: AsyncSession) -> None:
    await setup(db, users=2, cards=1)
    mine = await best(db, 1, NOW)
    assert mine is not None
    # The only issue is held, so the second person gets nothing for now.
    assert await best(db, 2, NOW + timedelta(hours=1)) is None
    theirs = await best(db, 2, NOW + timedelta(hours=49))
    assert theirs is not None and theirs.card_id == mine.card_id
    active = await db.scalars(select(Reservation).where(Reservation.status == "active"))
    assert [r.user_id for r in active] == [2]


async def test_swaps_are_limited(db: AsyncSession) -> None:
    await setup(db, cards=6)
    await best(db, 1, NOW)
    for _ in range(picks.SWAPS_PER_DAY):
        assert await picks.show_another(db, 1, picks.BEST, NOW) is not None
    with pytest.raises(picks.SwapLimitReached):
        await picks.show_another(db, 1, picks.BEST, NOW)
    # The limit is per day.
    assert await picks.show_another(db, 1, picks.BEST, NOW + timedelta(days=1)) is not None


async def test_skills_are_read_from_the_database(db: AsyncSession) -> None:
    await setup(db)
    db.add(UserSkill(user_id=1, kind="languages", name="python", level="medium"))
    await db.commit()
    taste = await picks.load_taste(db, 1)
    assert taste.skills is not None and taste.skills.level("languages", "python") == "medium"


async def test_a_pick_that_got_claimed_is_replaced_for_free(db: AsyncSession) -> None:
    await setup(db, cards=3)
    first = await best(db, 1, NOW)
    assert first is not None
    first.card.availability = "claimed"  # the next sync saw a claim
    await db.commit()
    second = await best(db, 1, NOW + timedelta(hours=1))
    assert second is not None and second.card_id != first.card_id
    assert await picks.swaps_today(db, 1, second.day) == 0


async def test_a_hold_past_48_hours_no_longer_hides_the_issue(db: AsyncSession) -> None:
    await setup(db, users=2, cards=1)
    assert await best(db, 1, NOW) is not None
    taste = await picks.load_taste(db, 2)
    assert await picks.ranked(db, 2, taste, NOW + timedelta(hours=47)) == []
    later = await picks.ranked(db, 2, taste, NOW + timedelta(hours=49))
    assert [card.number for card, _ in later] == [1]


def _fit(score: float) -> picks.Fit:
    return picks.Fit(score, {}, [])


def test_pick_order_prefers_healthy_repos() -> None:
    sick = card(1, repo_full_name="a/sick", health=30)
    healthy = card(2, repo_full_name="b/healthy", health=80)
    unknown = card(3, repo_full_name="c/unknown", health=None)
    ordered = picks.pick_order(
        [(sick, _fit(0.9)), (unknown, _fit(0.8)), (healthy, _fit(0.5))], set(), "s"
    )
    assert ordered[0][0] is healthy


def test_pick_order_moves_away_from_recent_repos() -> None:
    again = card(1, repo_full_name="a/again")
    new = card(2, repo_full_name="b/new")
    ordered = picks.pick_order([(again, _fit(0.9)), (new, _fit(0.5))], {"a/again"}, "s")
    assert ordered[0][0] is new


def test_pick_order_spreads_over_repos_and_varies_with_the_seed() -> None:
    busy = [(card(n, repo_full_name="busy/repo"), _fit(1 - n / 100)) for n in range(1, 8)]
    others = [(card(10 + n, repo_full_name=f"other/r{n}"), _fit(0.98)) for n in range(4)]
    seen_first = set()
    for seed in range(30):
        ordered = picks.pick_order(busy + others, set(), str(seed))
        top_repos = [c.repo_full_name for c, _ in ordered[: picks.PICK_SHORTLIST]]
        assert len(set(top_repos)) == len(top_repos)  # one issue per repo in the shortlist
        seen_first.add(ordered[0][0].repo_full_name)
    assert len(seen_first) > 1  # not the same repo every time
    assert len(picks.pick_order(busy + others, set(), "x")) == len(busy + others)


async def test_tomorrows_pick_comes_from_another_repo(db: AsyncSession) -> None:
    db.add(CatalogueRepo(full_name="pallets/flask", source="pack"))
    db.add(CatalogueRepo(full_name="psf/requests", source="pack"))
    db.add(User(id=1, handle="u1"))
    db.add(Profile(user_id=1, level="beginner", packs=[], timezone="UTC", onboarded_at=NOW))
    db.add_all(card(n) for n in range(1, 4))
    db.add_all(card(n, repo_full_name="psf/requests") for n in range(1, 4))
    await db.commit()
    first = await best(db, 1, NOW)
    assert first is not None
    first_repo = first.card.repo_full_name
    second = await best(db, 1, NOW + timedelta(days=1))
    assert second is not None and second.card.repo_full_name != first_repo


# ------------------------------------------------------------ the three slots


def test_each_slot_takes_the_issues_it_is_for() -> None:
    beginner = picks.Taste(level=Tier.BEGINNER, skills=SkillProfile(languages={"python": "strong"}))
    quick_docs = card(1, tier="intermediate", issue_type="docs", health=80)
    long_bug = card(2, time_bucket="a_weekend", issue_type="bug")
    sick_docs = card(3, health=40)
    one_up = card(4, tier="intermediate", time_bucket="half_a_day")
    two_up = card(5, tier="pro")
    go_issue = card(6, language="Go", languages=["go"])

    assert picks.fits_slot(picks.BEST, long_bug, beginner)
    assert not picks.fits_slot(picks.BEST, one_up, beginner)

    assert picks.fits_slot(picks.QUICK, quick_docs, beginner)  # docs, though not beginner
    assert not picks.fits_slot(picks.QUICK, long_bug, beginner)  # too long
    assert not picks.fits_slot(picks.QUICK, sick_docs, beginner)  # repo not healthy

    assert picks.fits_slot(picks.STRETCH, one_up, beginner)
    assert not picks.fits_slot(picks.STRETCH, two_up, beginner)  # two steps is too far
    assert picks.fits_slot(picks.STRETCH, go_issue, beginner)  # Go is next to Python
    assert picks.slot_reason(picks.STRETCH, go_issue, beginner) == (
        "Stretch: Go is next to python, which you know"
    )
    assert not picks.fits_slot(picks.STRETCH, long_bug, beginner)  # own level, own language


async def test_three_picks_from_three_repos_and_swaps_per_slot(db: AsyncSession) -> None:
    db.add(User(id=1, handle="u1"))
    db.add(Profile(user_id=1, level="beginner", packs=[], timezone="UTC", onboarded_at=NOW))
    for n, repo in enumerate(("a/one", "b/two", "c/three", "d/four"), start=1):
        db.add(CatalogueRepo(full_name=repo, source="pack"))
        db.add(card(n, repo_full_name=repo))
        db.add(card(10 + n, repo_full_name=repo, tier="intermediate", time_bucket="half_a_day"))
    await db.commit()
    today = await picks.todays_picks(db, 1, NOW)
    held = [h for h in today.values() if h is not None]
    assert [h.slot for h in held] == list(picks.SLOTS)
    assert len({h.card.repo_full_name for h in held}) == 3
    stretch = today[picks.STRETCH]
    assert stretch is not None and stretch.card.tier == "intermediate"

    # Swapping one slot leaves the others alone and uses only that slot's swaps.
    swapped = await picks.show_another(db, 1, picks.QUICK, NOW)
    assert swapped is not None and swapped.slot == picks.QUICK
    assert swapped.card.repo_full_name not in {
        h.card.repo_full_name for s, h in today.items() if h and s != picks.QUICK
    }
    assert await picks.swaps_today(db, 1, "2026-10-05", picks.QUICK) == 1
    assert await picks.swaps_today(db, 1, "2026-10-05", picks.BEST) == 0
    again = await picks.todays_picks(db, 1, NOW + timedelta(hours=1))
    assert again[picks.BEST] is not None and again[picks.BEST].id == today[picks.BEST].id


async def test_starting_work_elsewhere_is_not_a_daily_pick(db: AsyncSession) -> None:
    await setup(db, cards=3)
    other = await db.scalar(select(IssueCard).where(IssueCard.number == 3))
    assert other is not None
    hold = await picks.hold_for_work(db, 1, other, NOW)
    assert hold.slot == picks.WORK_SLOT
    today = await picks.todays_picks(db, 1, NOW)
    assert today[picks.BEST] is not None and today[picks.BEST].card_id != other.id


def test_slots_are_chosen_together_so_one_does_not_starve_another() -> None:
    def c(card_id: int, repo: str) -> picks._Candidate:
        return picks._Candidate(card_id, repo, card_id, _fit(0.5))

    # The best match's top issue is in the only repo with a quick win.
    lists = {
        picks.BEST: [c(1, "click"), c(2, "flask")],
        picks.QUICK: [c(3, "click")],
        picks.STRETCH: [],
    }
    chosen = picks.assign_slots(list(picks.SLOTS), lists, set())
    assert {slot: x.repo for slot, x in chosen.items()} == {"best": "flask", "quick": "click"}
    # With room for both, the best match keeps its top issue.
    lists[picks.QUICK] = [c(3, "click"), c(4, "django")]
    chosen = picks.assign_slots(list(picks.SLOTS), lists, set())
    assert (chosen["best"].card_id, chosen["quick"].card_id) == (1, 4)
    # A repo already in today's picks, or an issue someone just took, is skipped.
    assert picks.assign_slots([picks.QUICK], lists, {"django"}, {3}) == {}
