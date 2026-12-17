"""How well an issue fits one user, and the daily picks held for them.

Fit reuses the engine's own pieces (packages/core): stack matching against the
user's skills, the tier fit against the level they chose, and the ranking
weights. The issue's side of it was computed by the worker and stored on the
issue card, so working out fit is cheap enough to do on every request.

Each day a user gets up to three picks, one per slot: the best match, a quick
win and a stretch. A pick is a hold on one issue for 48 hours. At most one
active hold exists per issue (a unique index), so two people are never sent to
the same issue at the same time.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_platform import plan, preferences
from firstpr_platform.db import (
    ACTIVE,
    CatalogueRepo,
    HiddenIssue,
    IssueCard,
    Profile,
    RecommendationEvent,
    Reservation,
    UserSkill,
    Watch,
    utcnow,
)
from issueradar.config.settings import Settings, load_settings
from issueradar.engine import ranking, stack
from issueradar.engine.rules import load_packs
from issueradar.models import Availability, Tier, TimeBucket

HOLD = timedelta(hours=48)
# Once someone started working on an issue, it stays theirs this long.
WORK_HOLD = timedelta(days=30)
# Swaps a day, for each slot.
SWAPS_PER_DAY = 3
# Daily picks prefer repos at least this healthy (maintainers reply and merge).
PICK_MIN_HEALTH = 60
# ...and repos the user was not picked from this recently, so picks vary.
RECENT_REPOS = timedelta(days=7)
# The pick is drawn from this many of the best candidates, not always the top one.
PICK_SHORTLIST = 5
# ...but only among ones about as good as the best (fit within this of it, 0 to 1).
PICK_CLOSE = 0.08
# The daily slots, filled in this order.
BEST = "best"
QUICK = "quick"
STRETCH = "stretch"
SLOTS = (BEST, QUICK, STRETCH)
SLOT_LABELS = {BEST: "Best match", QUICK: "Quick win", STRETCH: "Stretch"}
# A hold made by Start working outside the daily picks.
WORK_SLOT = "work"
# Why a slot is empty, when nothing good enough fits it.
EMPTY_SLOT = {
    BEST: "Nothing at your level fits you today. Try Explore, or come back tomorrow.",
    QUICK: "No quick win today: nothing under an hour in a healthy repo is free.",
    STRETCH: "No stretch today: nothing one level up or in a language next to yours is free.",
}
QUICK_KINDS = ("docs", "tests")
# Languages close enough that knowing one makes the other a fair stretch (lower case).
NEARBY_LANGUAGES: dict[str, tuple[str, ...]] = {
    "python": ("go", "ruby", "julia"),
    "javascript": ("typescript",),
    "typescript": ("javascript", "rust", "go"),
    "go": ("rust", "python"),
    "rust": ("go", "c++", "c"),
    "java": ("kotlin", "scala", "c#"),
    "kotlin": ("java", "swift"),
    "scala": ("java", "kotlin"),
    "c#": ("java", "f#"),
    "c": ("c++", "rust"),
    "c++": ("c", "rust"),
    "ruby": ("python", "elixir"),
    "elixir": ("erlang", "ruby"),
    "swift": ("kotlin", "objective-c"),
    "php": ("javascript", "ruby"),
    "shell": ("python",),
}
# How deep into each slot's own order the day's picks are chosen from.
SLOT_DEPTH = 10
SWAPPED = "swapped"
EXPIRED = "expired"
OPEN_STATES = (Availability.FREE.value, Availability.LIKELY_FREE.value)
SKILL_KINDS = ("languages", "frameworks", "domains")
SKILL_LEVELS = ("learning", "medium", "strong")
WORK = {
    TimeBucket.UNDER_AN_HOUR: "Less than an hour of work",
    TimeBucket.HALF_A_DAY: "About half a day of work",
    TimeBucket.A_WEEKEND: "About a weekend of work",
    TimeBucket.A_WEEK_OR_MORE: "A week or more of work",
}


@lru_cache(maxsize=1)
def engine_settings() -> Settings:
    return load_settings()


@dataclass
class Taste:
    """Everything about one user that fit depends on."""

    level: Tier = Tier.BEGINNER
    skills: stack.SkillProfile | None = None
    packs: list[str] = field(default_factory=list)
    timezone: str = "UTC"
    # The user's own ranking weights and filters.
    prefs: preferences.Prefs = field(default_factory=preferences.Prefs)


@dataclass
class Fit:
    score: float  # 0 to 1
    parts: dict[str, float]
    why: list[str]

    @property
    def percent(self) -> int:
        return round(self.score * 100)


async def load_taste(db: AsyncSession, user_id: int) -> Taste:
    profile = await db.get(Profile, user_id)
    rows = list(await db.scalars(select(UserSkill).where(UserSkill.user_id == user_id)))
    skills = None
    if rows:
        data: dict[str, dict[str, str]] = {kind: {} for kind in SKILL_KINDS}
        for row in rows:
            data.setdefault(row.kind, {})[row.name] = row.level
        skills = stack.SkillProfile.model_validate(data)
    if profile is None:
        return Taste(skills=skills)
    return Taste(
        level=Tier(profile.level),
        skills=skills,
        packs=list(profile.packs or []),
        timezone=profile.timezone,
        prefs=preferences.from_json(profile.prefs),
    )


def zone(taste: Taste) -> ZoneInfo:
    try:
        return ZoneInfo(taste.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def local_day(taste: Taste, now: datetime) -> date:
    return now.astimezone(zone(taste)).date()


def _skill_level(skills: stack.SkillProfile, name: str) -> str | None:
    for kind in SKILL_KINDS:
        level = skills.level(kind, name)
        if level is not None:
            return level
    return None


def fit(card: IssueCard, taste: Taste, now: datetime) -> Fit | None:
    """None when the issue is not open to start (claimed, has a PR, not ready)."""
    settings = engine_settings()
    availability = Availability(card.availability)
    tier = Tier(card.tier)
    repo = stack.RepoStack(
        languages=list(card.languages), frameworks=list(card.frameworks), domains=list(card.domains)
    )
    match = stack.match(repo, list(card.paths), taste.skills, settings.stack)
    tier_fit = stack.tier_fit(tier, taste.level)
    weights = settings.ranking
    if taste.prefs.custom_ranking:
        weights = weights.model_copy(
            update={"weights": preferences.engine_weights(taste.prefs.ranking)}
        )
    result = ranking.score(
        ranking.RankInputs(
            availability=availability,
            tier=tier,
            tier_fit=tier_fit,
            health=card.health if card.health is not None else 50,
            stack_fit=match.fit,
            updated_at=card.updated_at,
            comments=card.comments,
        ),
        weights,
        now,
    )
    if result is None:
        return None
    return Fit(result.score, result.parts, _why(card, taste, tier, tier_fit, match, result.parts))


def _why(
    card: IssueCard,
    taste: Taste,
    tier: Tier,
    tier_fit: float,
    match: stack.StackResult,
    parts: dict[str, float],
) -> list[str]:
    why: list[str] = []
    if card.availability_reasons:
        why.append(card.availability_reasons[0])
    if tier_fit >= 1:
        why.append(f"{tier.label} level, the level you chose")
    elif tier_fit > 0:
        direction = "above" if _order(tier) > _order(taste.level) else "below"
        why.append(f"{tier.label} level, one step {direction} the level you chose")
    if taste.skills is not None and match.matched:
        known = [f"{name} ({_skill_level(taste.skills, name)})" for name in match.matched[:3]]
        why.append("Uses what you know: " + ", ".join(known))
    if card.health is not None and card.health >= 70:
        why.append(f"Healthy repo: maintainers reply and merge (health {card.health})")
    if parts["freshness"] >= 0.8:
        why.append("Active in the last week")
    if card.comments == 0:
        why.append("Nobody has commented yet")
    why.append(WORK[TimeBucket(card.time_bucket)])
    return why


def _order(tier: Tier) -> int:
    return [Tier.BEGINNER, Tier.INTERMEDIATE, Tier.PRO].index(tier)


def pack_repos(keys: list[str]) -> set[str]:
    packs = load_packs()
    return {repo.lower() for key in keys if key in packs for repo in packs[key].repos}


async def pool(db: AsyncSession, user_id: int, taste: Taste) -> set[str]:
    """Lower-case names of the repos this user's picks come from."""
    catalogue = {n.lower() for n in await db.scalars(select(CatalogueRepo.full_name))}
    chosen = pack_repos(taste.packs) & catalogue if taste.packs else catalogue
    watched = {
        n.lower()
        for n in await db.scalars(select(Watch.repo_full_name).where(Watch.user_id == user_id))
    }
    # Maintainers who opted out never get FirstPR users sent their way.
    return ((chosen or catalogue) | watched) - await plan.opted_out(db)


def shuffle_key(seed: str, card_id: int) -> str:
    return hashlib.sha256(f"{seed}:{card_id}".encode()).hexdigest()


async def expire_old_holds(db: AsyncSession, now: datetime) -> None:
    await db.execute(
        update(Reservation)
        .where(Reservation.status == ACTIVE, Reservation.expires_at <= now)
        .values(status=EXPIRED, ended_at=now)
    )


async def active_holds(db: AsyncSession, user_id: int, day: str) -> dict[str, Reservation]:
    """The user's daily picks for one local day, by slot."""
    rows = await db.scalars(
        select(Reservation)
        .where(
            Reservation.user_id == user_id,
            Reservation.status == ACTIVE,
            Reservation.day == day,
            Reservation.slot.in_(SLOTS),
        )
        .order_by(Reservation.id)
    )
    return {hold.slot: hold for hold in rows}


async def swaps_today(db: AsyncSession, user_id: int, day: str, slot: str = BEST) -> int:
    count = await db.scalar(
        select(func.count(Reservation.id)).where(
            Reservation.user_id == user_id,
            Reservation.day == day,
            Reservation.status == SWAPPED,
            Reservation.slot == slot,
        )
    )
    return count or 0


async def ranked(
    db: AsyncSession, user_id: int, taste: Taste, now: datetime, *, fresh_only: bool = False
) -> list[tuple[IssueCard, Fit]]:
    """Open issues in the user's pool that nobody else holds and they did not hide, best first.

    fresh_only also leaves out issues this user was picked before, so a swapped
    or expired pick does not come back.
    """
    names = await pool(db, user_id, taste)
    if not names:
        return []
    held_by_other = exists().where(
        Reservation.card_id == IssueCard.id,
        Reservation.status == ACTIVE,
        Reservation.expires_at > now,  # a hold past its 48 hours no longer counts
        Reservation.user_id != user_id,
    )
    # Dismissed for good, or snoozed and not back yet.
    hidden = exists().where(
        HiddenIssue.card_id == IssueCard.id,
        HiddenIssue.user_id == user_id,
        or_(HiddenIssue.until.is_(None), HiddenIssue.until > now),
    )
    query = select(IssueCard).where(
        func.lower(IssueCard.repo_full_name).in_(names),
        IssueCard.availability.in_(OPEN_STATES),
        ~held_by_other,
        ~hidden,
    )
    if fresh_only:
        query = query.where(
            ~exists().where(Reservation.card_id == IssueCard.id, Reservation.user_id == user_id)
        )
    out = []
    for card in await db.scalars(query):
        if not taste.prefs.allows(
            issue_type=card.issue_type,
            health=card.health,
            stars=card.stars,
            discussion=card.discussion_first,
        ):
            continue
        result = fit(card, taste, now)
        if result is not None:
            out.append((card, result))
    out.sort(key=lambda pair: (-pair[1].score, pair[0].id))
    return out


SNOOZE = timedelta(days=7)


async def hide(
    db: AsyncSession, user_id: int, card: IssueCard, now: datetime, *, snooze: bool
) -> datetime | None:
    """Dismiss an issue for good, or snooze it for a week. Returns when it comes back.

    Doing it again replaces the earlier choice, so a snoozed issue can be dismissed.
    """
    until = now + SNOOZE if snooze else None
    row = await db.scalar(
        select(HiddenIssue).where(HiddenIssue.user_id == user_id, HiddenIssue.card_id == card.id)
    )
    if row is None:
        db.add(HiddenIssue(user_id=user_id, card_id=card.id, until=until, created_at=now))
    else:
        row.until, row.created_at = until, now
    await db.flush()
    return until


async def unhide(db: AsyncSession, user_id: int, card: IssueCard) -> None:
    """Undo a dismiss or snooze."""
    await db.execute(
        delete(HiddenIssue).where(HiddenIssue.user_id == user_id, HiddenIssue.card_id == card.id)
    )


async def log(
    db: AsyncSession,
    user_id: int,
    card: IssueCard,
    surface: str,
    action: str,
    result: Fit | None = None,
) -> None:
    db.add(
        RecommendationEvent(
            user_id=user_id,
            repo_full_name=card.repo_full_name,
            number=card.number,
            surface=surface,
            action=action,
            fit=result.score if result else None,
            parts=result.parts if result else {},
        )
    )


async def recent_pick_repos(db: AsyncSession, user_id: int, now: datetime) -> set[str]:
    """Lower-case names of the repos this user was picked from lately."""
    names = await db.scalars(
        select(IssueCard.repo_full_name)
        .join(Reservation, Reservation.card_id == IssueCard.id)
        .where(Reservation.user_id == user_id, Reservation.reserved_at >= now - RECENT_REPOS)
    )
    return {name.lower() for name in names}


def pick_order(
    candidates: list[tuple[IssueCard, Fit]], recent: set[str], seed: str
) -> list[tuple[IssueCard, Fit]]:
    """The order to try daily-pick candidates in (they arrive best fit first).

    Healthy repos come before unhealthy ones, and repos not picked lately before
    ones that were. Each repo's best issue comes before its second best, so one
    busy repo cannot fill the list. The first PICK_SHORTLIST are shuffled with a
    seed, so the pick is one of the best few rather than always the same one.
    """

    def group(card: IssueCard) -> int:
        healthy = card.health is not None and card.health >= PICK_MIN_HEALTH
        repeat = card.repo_full_name.lower() in recent
        return (0 if healthy else 2) + (1 if repeat else 0)

    seen: dict[str, int] = {}
    keyed = []
    for position, (card, result) in enumerate(candidates):
        repo = card.repo_full_name.lower()
        nth_in_repo = seen.get(repo, 0)
        seen[repo] = nth_in_repo + 1
        keyed.append(((group(card), nth_in_repo, position), (card, result)))
    keyed.sort(key=lambda item: item[0])
    ordered = [pair for _, pair in keyed]
    if not ordered:
        return ordered
    best_group = keyed[0][0][:2]
    best_score = ordered[0][1].score
    top = [
        pair
        for key, pair in keyed[:PICK_SHORTLIST]
        if key[:2] == best_group and pair[1].score >= best_score - PICK_CLOSE
    ]
    random.Random(seed).shuffle(top)  # noqa: S311 - variety, not security
    return top + ordered[len(top) :]


def known_languages(taste: Taste) -> set[str]:
    if taste.skills is None:
        return set()
    return {name.lower() for name in taste.skills.languages}


def _next_door(language: str | None, known: set[str]) -> str | None:
    """The language the user knows that this one is next to, if it is new to them."""
    lang = (language or "").lower()
    if not lang or lang in known:
        return None
    return next((k for k in sorted(known) if lang in NEARBY_LANGUAGES.get(k, ())), None)


def fits_slot(slot: str, card: IssueCard, taste: Taste) -> bool:
    """Whether an issue is a good candidate for a slot at all."""
    step = _order(Tier(card.tier)) - _order(taste.level)
    if slot == BEST:
        return step == 0
    if slot == QUICK:
        return (
            card.time_bucket == TimeBucket.UNDER_AN_HOUR.value
            and (card.tier == Tier.BEGINNER.value or card.issue_type in QUICK_KINDS)
            and card.health is not None
            and card.health >= PICK_MIN_HEALTH
        )
    if slot == STRETCH:
        new_language = _next_door(card.language, known_languages(taste)) is not None
        return step == 1 or (new_language and step in (0, 1))
    return False


def slot_reason(slot: str, card: IssueCard, taste: Taste) -> str:
    """The first line of "why we picked this": why it is in this slot."""
    if slot == QUICK:
        kind = card.issue_type if card.issue_type in QUICK_KINDS else "beginner"
        return f"Quick win: under an hour, a {kind} issue in a healthy repo"
    if slot == STRETCH:
        near = _next_door(card.language, known_languages(taste))
        if near is not None:
            return f"Stretch: {card.language} is next to {near}, which you know"
        return f"Stretch: {Tier(card.tier).label} level, one step up from yours"
    if slot == BEST:
        return "Best match for your level and what you know"
    return "You started working on this"


@dataclass
class _Candidate:
    # Plain values: a rollback while holding expires the loaded rows.
    card_id: int
    repo: str  # lower case
    number: int
    result: Fit


async def _hold_slots(
    db: AsyncSession,
    user_id: int,
    taste: Taste,
    day: str,
    now: datetime,
    slots: list[str],
    taken_repos: set[str],
) -> None:
    """Hold an issue for each slot that has a good candidate; leave the rest empty.

    One day's picks never come from the same repo twice, so the slots are chosen
    together (assign_slots): as many filled as possible, then each slot's best candidate.
    """
    recent = await recent_pick_repos(db, user_id, now)
    candidates = await ranked(db, user_id, taste, now, fresh_only=True)
    lists: dict[str, list[_Candidate]] = {}
    for slot in slots:
        seed = f"{user_id}:{day}:{slot}:{await swaps_today(db, user_id, day, slot)}"
        eligible = [pair for pair in candidates if fits_slot(slot, pair[0], taste)][:50]
        lists[slot] = [
            _Candidate(card.id, card.repo_full_name.lower(), card.number, result)
            for card, result in pick_order(eligible, recent, seed)[:SLOT_DEPTH]
        ]
    repos = {card.id: card.repo_full_name for card, _ in candidates}
    left = list(slots)
    lost: set[int] = set()  # taken by someone else while we were choosing
    while left:
        chosen = assign_slots(left, lists, taken_repos, lost)
        if not chosen:
            return
        for slot, candidate in chosen.items():
            db.add(
                Reservation(
                    user_id=user_id,
                    card_id=candidate.card_id,
                    status=ACTIVE,
                    day=day,
                    slot=slot,
                    fit=candidate.result.score,
                    reserved_at=now,
                    expires_at=now + HOLD,
                )
            )
            db.add(
                RecommendationEvent(
                    user_id=user_id,
                    repo_full_name=repos[candidate.card_id],
                    number=candidate.number,
                    surface="daily",
                    action="shown",
                    fit=candidate.result.score,
                    parts=candidate.result.parts,
                )
            )
            try:
                await db.commit()
            except IntegrityError:
                # Someone else took this issue a moment ago: choose again without it.
                await db.rollback()
                lost.add(candidate.card_id)
                break
            taken_repos.add(candidate.repo)
            left.remove(slot)
        else:
            return


def assign_slots(
    slots: list[str],
    lists: dict[str, list[_Candidate]],
    taken_repos: set[str],
    lost: set[int] | None = None,
) -> dict[str, _Candidate]:
    """The candidate for each slot, from the first SLOT_DEPTH of each slot's order.

    No two from one repo. Fills as many slots as possible; among those, the earliest
    slot gets its best candidate first (the best match before the quick win).
    """
    options = {
        slot: [
            (rank, c)
            for rank, c in enumerate(lists.get(slot, [])[:SLOT_DEPTH])
            if c.repo not in taken_repos and c.card_id not in (lost or set())
        ]
        for slot in slots
    }
    best: tuple[tuple[int, ...], dict[str, _Candidate]] = ((0,), {})

    def walk(
        i: int, repos: set[str], ids: set[int], ranks: list[int], got: dict[str, _Candidate]
    ) -> None:
        nonlocal best
        if i == len(slots):
            key = (len(got), *(-r for r in ranks))
            if key > best[0]:
                best = (key, dict(got))
            return
        slot = slots[i]
        for rank, c in options[slot]:
            if c.repo in repos or c.card_id in ids:
                continue
            got[slot] = c
            walk(i + 1, repos | {c.repo}, ids | {c.card_id}, [*ranks, rank], got)
            del got[slot]
        walk(i + 1, repos, ids, [*ranks, SLOT_DEPTH], got)

    walk(0, set(), set(), [], {})
    return best[1]


async def todays_picks(
    db: AsyncSession, user_id: int, now: datetime | None = None
) -> dict[str, Reservation | None]:
    """The user's picks for their local today, by slot, filling any empty slot.

    A slot with no good candidate stays None rather than getting a poor fit.
    """
    now = now or utcnow()
    taste = await load_taste(db, user_id)
    day = local_day(taste, now).isoformat()
    await expire_old_holds(db, now)
    holds = await active_holds(db, user_id, day)
    # A started pick stays, even when the sync now sees the user's own claim on it.
    keep = [h for h in holds.values() if h.started_at or h.card.availability in OPEN_STATES]
    # Yesterday's picks, and today's that were claimed or got a PR since, are released.
    # That does not count as one of the user's swaps. Issues the user started stay held.
    await db.execute(
        update(Reservation)
        .where(
            Reservation.user_id == user_id,
            Reservation.status == ACTIVE,
            Reservation.started_at.is_(None),
            Reservation.id.not_in([h.id for h in keep]),
        )
        .values(status=EXPIRED, ended_at=now)
    )
    await db.commit()
    missing = [slot for slot in SLOTS if slot not in {h.slot for h in keep}]
    if missing:
        taken = {h.card.repo_full_name.lower() for h in keep}
        await _hold_slots(db, user_id, taste, day, now, missing, taken)
    held = await active_holds(db, user_id, day)
    return {slot: held.get(slot) for slot in SLOTS}


class SwapLimitReached(Exception):
    pass


class AlreadyStarted(Exception):
    pass


class HeldByOther(Exception):
    pass


async def hold_for_work(
    db: AsyncSession, user_id: int, card: IssueCard, now: datetime | None = None
) -> Reservation:
    """Keep this issue for the user who clicked Start working (WORK_HOLD long)."""
    now = now or utcnow()
    await expire_old_holds(db, now)
    hold = await db.scalar(
        select(Reservation).where(Reservation.card_id == card.id, Reservation.status == ACTIVE)
    )
    if hold is not None and hold.user_id != user_id:
        raise HeldByOther
    if hold is None:
        taste = await load_taste(db, user_id)
        result = fit(card, taste, now)
        hold = Reservation(
            user_id=user_id,
            card_id=card.id,
            status=ACTIVE,
            day=local_day(taste, now).isoformat(),
            slot=WORK_SLOT,
            fit=result.score if result else 0.0,
            reserved_at=now,
            expires_at=now + WORK_HOLD,
        )
        db.add(hold)
    hold.started_at = hold.started_at or now
    hold.expires_at = max(hold.expires_at, now + WORK_HOLD)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HeldByOther from None
    return hold


async def release_work(
    db: AsyncSession, user_id: int, card_id: int, now: datetime | None = None
) -> None:
    now = now or utcnow()
    await db.execute(
        update(Reservation)
        .where(
            Reservation.user_id == user_id,
            Reservation.card_id == card_id,
            Reservation.status == ACTIVE,
        )
        .values(status=EXPIRED, ended_at=now)
    )
    await db.commit()


async def show_another(
    db: AsyncSession, user_id: int, slot: str = BEST, now: datetime | None = None
) -> Reservation | None:
    """Release one slot's pick and hold the next best for it. SWAPS_PER_DAY a day per slot."""
    now = now or utcnow()
    taste = await load_taste(db, user_id)
    day = local_day(taste, now).isoformat()
    if await swaps_today(db, user_id, day, slot) >= SWAPS_PER_DAY:
        raise SwapLimitReached
    holds = await active_holds(db, user_id, day)
    held = holds.get(slot)
    if held is not None and held.started_at is not None:
        raise AlreadyStarted
    if held is not None:
        held.status = SWAPPED
        held.ended_at = now
        await log(db, user_id, held.card, "daily", "swapped")
        await db.commit()
    taken = {h.card.repo_full_name.lower() for s, h in holds.items() if s != slot}
    await _hold_slots(db, user_id, taste, day, now, [slot], taken)
    return (await active_holds(db, user_id, day)).get(slot)
