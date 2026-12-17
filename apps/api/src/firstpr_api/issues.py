"""Today's pick, Explore, the issue page, Refresh, dismiss and snooze, and logging what people do.

Everything here reads the issue cards the worker writes after each sync, and
works out fit for the signed-in user on top of them (firstpr_platform.picks).
"""

from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_api import snapshots
from firstpr_api.deps import (
    Jobs,
    current_user,
    get_db,
    get_jobs,
    get_redis,
    get_settings,
    require_csrf,
)
from firstpr_api.settings import Settings
from firstpr_platform import accounts, picks, plan, promote
from firstpr_platform import changes as diffs
from firstpr_platform.db import (
    ACTIVE,
    CatalogueRepo,
    IssueCard,
    Reservation,
    TrackedPull,
    User,
    utcnow,
)
from firstpr_platform.github_oauth import GitHubAuthError
from issueradar.models import Availability, TimeBucket

router = APIRouter()

REFRESH_PREFIX = "firstpr:refresh:"
LIVE_PREFIX = "firstpr:live:"
PAGE_SIZE = 20
# The radar draws the whole filtered list in one go.
RADAR_LIMIT = 300
# A Refresh this soon after the last check reuses it instead of asking GitHub again.
REUSE_SECONDS = 120
# Check now on an issue reuses a GitHub answer this fresh.
CHECK_REUSE_SECONDS = 60
SIMILAR = 3
# "Less competition": issues with at most this many comments.
QUIET_COMMENTS = 3

Level = Literal["beginner", "intermediate", "pro"]
Time = Literal["under_an_hour", "half_a_day", "a_weekend", "a_week_or_more"]
Kind = Literal["docs", "tests", "bug", "feature", "refactor", "ci"]
# Fit, recently active and shuffle, plus a sort for each table column.
Sort = Literal["fit", "newest", "shuffle", "title", "repo", "level", "time", "health"]
# These start with the highest first; the rest start A to Z, or easiest and shortest first.
HIGH_FIRST = {"fit", "newest", "health"}
LEVEL_ORDER = {"beginner": 0, "intermediate": 1, "pro": 2}
TIME_ORDER = {"under_an_hour": 0, "half_a_day": 1, "a_weekend": 2, "a_week_or_more": 3}


class IssueOut(BaseModel):
    repo: str
    number: int
    title: str
    url: str | None
    labels: list[str]
    language: str | None
    tier: str
    time_bucket: str
    time_label: str
    issue_type: str
    availability: str
    availability_label: str
    comments: int
    stars: int
    health: int | None
    # The maintainers want a proposal agreed before any code.
    discussion_first: bool
    opened_at: datetime | None
    updated_at: datetime | None
    changed_at: datetime
    fit: int | None
    why: list[str]
    held_by_you: bool
    # Its repo joined the catalogue in the last few days (promote.GRACE).
    repo_new: bool = False


class Live(BaseModel):
    checked_at: datetime
    open: bool
    assignees: list[str]
    comments: int
    note: str | None


class Facts(BaseModel):
    """What is known for sure, from GitHub and from the user's own history."""

    labels: list[str]
    # Median days to a maintainer's first reply, over reply_samples issues.
    reply_median_days: float | None
    reply_samples: int
    # Outside (non-maintainer) pull requests accepted, of those decided lately. None: not measured.
    outside_prs_accepted: int | None
    outside_prs_decided: int | None
    pushed_at: datetime | None
    language: str | None
    # The user's own level in this language, as they told us; None if not listed.
    your_level: str | None
    # The user's merged pull requests in repos of this language.
    your_merged: int


class Estimates(BaseModel):
    """What FirstPR works out and could be wrong about."""

    time_label: str
    # Files the issue names, which are likely the ones to change.
    likely_files: list[str]
    fit: int | None
    # Each part of the fit, 0 to 100: tier_fit, repo_health, stack_fit, freshness, ...
    fit_parts: dict[str, int]


class IssueDetail(IssueOut):
    repo_description: str | None
    availability_reasons: list[str]
    difficulty_reasons: list[str]
    health_reasons: list[str]
    checklist: list[str]
    repo_notes: str | None
    refreshed_at: datetime
    held_until: datetime | None
    live: Live | None
    facts: Facts
    estimates: Estimates


Slot = Literal["best", "quick", "stretch"]


class PickOut(BaseModel):
    slot: Slot
    slot_label: str
    # None when the slot has no good candidate today.
    pick: IssueOut | None
    held_until: datetime | None
    # Swaps left today for this slot.
    swaps_left: int
    # True once the user clicked Start working on it.
    started: bool
    # Why there is no pick, in words people understand.
    empty_reason: str | None


class Today(BaseModel):
    day: str
    # Best match, quick win and stretch, always in that order.
    picks: list[PickOut]


class AnotherIn(BaseModel):
    slot: Slot = "best"


class Page(BaseModel):
    items: list[IssueOut]
    next_cursor: str | None
    total: int
    seed: str


class RefreshState(BaseModel):
    # The check the page waits for: compare against it with /issues/changes?since=.
    requested_at: datetime | None
    next_allowed_at: datetime | None
    data_updated_at: datetime | None
    # True when no new check was started because one ran in the last REUSE_SECONDS
    # (or the shared one is not due yet): what changed is already known, so ask now.
    reused: bool = False


class Changes(BaseModel):
    since: datetime
    new_activity: int
    now_taken: int
    data_updated_at: datetime | None
    # Against what the user could see when they pressed Refresh; None without a snapshot.
    diff: snapshots.DiffOut | None = None


class HideIn(BaseModel):
    repo: str = Field(max_length=200)
    number: int = Field(ge=1)
    # dismiss: for good. snooze: for a week.
    action: Literal["dismiss", "snooze"]


class Hidden(BaseModel):
    repo: str
    number: int
    action: Literal["dismiss", "snooze"]
    # When a snoozed issue comes back; None when dismissed.
    until: datetime | None


class EventIn(BaseModel):
    repo: str
    number: int
    surface: Literal["daily", "explore", "issue"]
    action: Literal["opened", "github"]


def _out(card: IssueCard, result: picks.Fit | None, held: bool) -> dict[str, Any]:
    return {
        "repo": card.repo_full_name,
        "number": card.number,
        "title": card.title,
        "url": card.url,
        "labels": list(card.labels),
        "language": card.language,
        "tier": card.tier,
        "time_bucket": card.time_bucket,
        "time_label": TimeBucket(card.time_bucket).label,
        "issue_type": card.issue_type,
        "availability": card.availability,
        "availability_label": Availability(card.availability).label,
        "comments": card.comments,
        "stars": card.stars,
        "health": card.health,
        "discussion_first": card.discussion_first,
        "opened_at": card.opened_at,
        "updated_at": card.updated_at,
        "changed_at": card.changed_at,
        "fit": result.percent if result else None,
        "why": result.why if result else list(card.availability_reasons[:1]),
        "held_by_you": held,
    }


def issue_out(card: IssueCard, result: picks.Fit | None, held: bool = False) -> IssueOut:
    return IssueOut(**_out(card, result, held))


# ------------------------------------------------------------------ today


async def _today(db: AsyncSession, user: User, holds: dict[str, Reservation | None]) -> Today:
    now = utcnow()
    taste = await picks.load_taste(db, user.id)
    day = picks.local_day(taste, now).isoformat()
    any_cards: int | None = None
    out = []
    for slot in picks.SLOTS:
        swaps_left = max(0, picks.SWAPS_PER_DAY - await picks.swaps_today(db, user.id, day, slot))
        hold = holds.get(slot)
        pick = None
        reason = None
        if hold is None:
            if any_cards is None:
                any_cards = await db.scalar(select(func.count()).select_from(IssueCard))
            reason = (
                picks.EMPTY_SLOT[slot]
                if any_cards
                else "The first sync has not finished yet. Your picks appear once issues are in."
            )
        else:
            result = picks.fit(hold.card, taste, now)
            pick = issue_out(hold.card, result, held=True)
            # The slot's own reason first, then why it fits the user.
            pick.why = [picks.slot_reason(slot, hold.card, taste), *pick.why]
        out.append(
            PickOut(
                slot=slot,
                slot_label=picks.SLOT_LABELS[slot],
                pick=pick,
                held_until=hold.expires_at if hold else None,
                swaps_left=swaps_left,
                started=bool(hold and hold.started_at),
                empty_reason=reason,
            )
        )
    return Today(day=day, picks=out)


@router.get("/me/today", response_model=Today)
async def today(
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> Today:
    return await _today(db, user, await picks.todays_picks(db, user.id))


@router.post("/me/today/another", response_model=Today, dependencies=[Depends(require_csrf)])
async def another(
    body: AnotherIn | None = None,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> Today:
    """Swap one slot's pick. Each slot has its own SWAPS_PER_DAY."""
    slot = (body or AnotherIn()).slot
    label = picks.SLOT_LABELS[slot].lower()
    try:
        await picks.show_another(db, user.id, slot)
    except picks.SwapLimitReached:
        raise HTTPException(
            429, f"You can ask for another {label} {picks.SWAPS_PER_DAY} times a day."
        ) from None
    except picks.AlreadyStarted:
        raise HTTPException(
            409, f"You already started working on today's {label}. Close it first to swap."
        ) from None
    return await _today(db, user, await picks.todays_picks(db, user.id))


# ---------------------------------------------------------------- explore


def _encode(key: list[Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(key).encode()).decode()


def _decode(cursor: str) -> list[Any]:
    try:
        value = json.loads(base64.urlsafe_b64decode(cursor.encode()))
    except ValueError:
        raise HTTPException(422, "Bad cursor") from None
    if not isinstance(value, list) or len(value) != 2:
        raise HTTPException(422, "Bad cursor")
    return value


def _text_match(card: IssueCard, words: list[str]) -> bool:
    """Every word appears in the title, the repo name or a label."""
    haystack = " ".join([card.title, card.repo_full_name, *card.labels]).lower()
    return all(word in haystack for word in words)


def _skill_match(card: IssueCard, skill: str) -> bool:
    skill = skill.lower()
    names = {*card.languages, *card.frameworks, *card.domains}
    return skill in {n.lower() for n in names} or (card.language or "").lower() == skill


@router.get("/issues", response_model=Page)
async def explore(
    # Chips: several values of one filter match any of them (OR); different filters all apply (AND).
    level: list[Level] | None = Query(default=None),  # noqa: B008
    time: list[Time] | None = Query(default=None),  # noqa: B008
    kind: list[Kind] | None = Query(default=None),  # noqa: B008
    q: str | None = Query(default=None, max_length=200),
    skill: str | None = None,
    language: str | None = None,
    fresh: int | None = Query(default=None, ge=1, le=365),
    min_health: int = Query(default=0, ge=0, le=100),
    # At most QUIET_COMMENTS comments.
    quiet: bool = False,
    # Hide issues whose maintainers want a proposal first.
    no_proposal: bool = False,
    sort: Sort = "fit",
    # Leave out for the column's usual direction; shuffle has none.
    order: Literal["asc", "desc"] | None = None,
    seed: str | None = Query(default=None, max_length=40),
    cursor: str | None = None,
    limit: int = Query(default=PAGE_SIZE, ge=1, le=RADAR_LIMIT),
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> Page:
    now = utcnow()
    taste = await picks.load_taste(db, user.id)
    # Explore covers the whole catalogue and the user's own repos, not only their packs.
    everything = picks.Taste(
        level=taste.level, skills=taste.skills, timezone=taste.timezone, prefs=taste.prefs
    )
    rows = await picks.ranked(db, user.id, everything, now)
    mine = set(
        await db.scalars(
            select(Reservation.card_id).where(
                Reservation.user_id == user.id, Reservation.status == ACTIVE
            )
        )
    )
    oldest = now - timedelta(days=fresh) if fresh else None
    words = (q or "").lower().split()
    kept = [
        (card, result)
        for card, result in rows
        if (not level or card.tier in level)
        and (not time or card.time_bucket in time)
        and (not kind or card.issue_type in kind)
        and (not words or _text_match(card, words))
        and (skill is None or _skill_match(card, skill))
        and (language is None or (card.language or "").lower() == language.lower())
        and (oldest is None or (card.updated_at is not None and card.updated_at >= oldest))
        and (not min_health or (card.health or 0) >= min_health)
        and (not quiet or card.comments <= QUIET_COMMENTS)
        and (not no_proposal or not card.discussion_first)
    ]
    seed = seed or "default"

    down = sort != "shuffle" and (order or ("desc" if sort in HIGH_FIRST else "asc")) == "desc"

    def key(pair: tuple[IssueCard, picks.Fit]) -> list[Any]:
        card, result = pair
        value: Any = result.score
        if sort == "newest":
            value = card.updated_at.timestamp() if card.updated_at else 0.0
        elif sort == "shuffle":
            value = picks.shuffle_key(seed, card.id)
        elif sort == "title":
            value = card.title.lower()
        elif sort == "repo":
            value = card.repo_full_name.lower()
        elif sort == "level":
            value = LEVEL_ORDER.get(card.tier, len(LEVEL_ORDER))
        elif sort == "time":
            value = TIME_ORDER.get(card.time_bucket, len(TIME_ORDER))
        elif sort == "health":
            value = card.health if card.health is not None else -1
        return [value, card.id]

    kept.sort(key=key, reverse=down)
    start = 0
    if cursor:
        after = _decode(cursor)
        try:
            start = next(
                (
                    i
                    for i, pair in enumerate(kept)
                    if (key(pair) < after if down else key(pair) > after)
                ),
                len(kept),
            )
        except TypeError:  # a cursor from another sort
            raise HTTPException(422, "Bad cursor") from None
    page = kept[start : start + limit]
    more = start + limit < len(kept)
    new_repos = {
        n.lower()
        for n in await db.scalars(
            select(CatalogueRepo.full_name).where(CatalogueRepo.added_at > utcnow() - promote.GRACE)
        )
    }
    items = [issue_out(card, result, card.id in mine) for card, result in page]
    for item in items:
        item.repo_new = item.repo.lower() in new_repos
    return Page(
        items=items,
        next_cursor=_encode(key(page[-1])) if page and more else None,
        total=len(kept),
        seed=seed,
    )


async def _pool_cards(db: AsyncSession, user: User) -> Any:
    taste = await picks.load_taste(db, user.id)
    names = await picks.pool(db, user.id, picks.Taste(level=taste.level))
    return func.lower(IssueCard.repo_full_name).in_(names)


SNAPSHOT = "explore"


async def _open_cards(db: AsyncSession, user: User) -> dict[str, str]:
    """The open issues this user can see, as key -> fingerprint, for the refresh diff."""
    in_pool = await _pool_cards(db, user)
    rows = await db.execute(
        select(
            IssueCard.repo_full_name, IssueCard.number, IssueCard.availability, IssueCard.changed_at
        ).where(in_pool, IssueCard.availability.in_(picks.OPEN_STATES))
    )
    return {
        f"{repo}#{number}": f"{availability}|{changed_at.isoformat() if changed_at else ''}"
        for repo, number, availability, changed_at in rows
    }


@router.get("/issues/changes", response_model=Changes)
async def changes(
    since: datetime,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
    redis: Redis = Depends(get_redis),  # noqa: B008
) -> Changes:
    in_pool = await _pool_cards(db, user)
    rows = await db.execute(
        select(IssueCard.availability, func.count())
        .where(in_pool, IssueCard.changed_at > since)
        .group_by(IssueCard.availability)
    )
    counts: dict[str, int] = {state: n for state, n in rows.all()}
    open_now = sum(n for state, n in counts.items() if state in picks.OPEN_STATES)
    snapshot = await snapshots.load(redis, SNAPSHOT, user.id)
    diff = None
    if snapshot is not None:
        diff = snapshots.diff_out(diffs.compare(snapshot[1], await _open_cards(db, user)))
    return Changes(
        since=since,
        new_activity=open_now,
        now_taken=sum(counts.values()) - open_now,
        data_updated_at=await db.scalar(select(func.max(IssueCard.refreshed_at)).where(in_pool)),
        diff=diff,
    )


# ---------------------------------------------------------------- refresh


async def _refresh_state(
    db: AsyncSession, redis: Redis, user: User, **override: Any
) -> RefreshState:
    key = f"{REFRESH_PREFIX}user:{user.id}"
    raw = await redis.get(key)
    ttl = await redis.ttl(key)
    requested = (
        datetime.fromisoformat(raw.decode() if isinstance(raw, bytes) else raw) if raw else None
    )
    in_pool = await _pool_cards(db, user)
    state = {
        "requested_at": requested,
        "next_allowed_at": utcnow() + timedelta(seconds=ttl) if raw and ttl > 0 else None,
        "data_updated_at": await db.scalar(select(func.max(IssueCard.refreshed_at)).where(in_pool)),
    }
    return RefreshState(**{**state, **override})


@router.get("/me/refresh", response_model=RefreshState)
async def refresh_state(
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
    redis: Redis = Depends(get_redis),  # noqa: B008
) -> RefreshState:
    return await _refresh_state(db, redis, user)


@router.post("/me/refresh", response_model=RefreshState, dependencies=[Depends(require_csrf)])
async def refresh(
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
    redis: Redis = Depends(get_redis),  # noqa: B008
    jobs: Jobs = Depends(get_jobs),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> RefreshState:
    """Ask the worker to check this user's repos again, or reuse a check from just now.

    Refresh never fails for pressing it twice: a check that ran in the last two
    minutes is reused, and the page then says what changed since this press.
    """
    every = settings.refresh_every_seconds
    now = utcnow()
    key = f"{REFRESH_PREFIX}user:{user.id}"
    open_now = await _open_cards(db, user)
    if not await redis.set(key, now.isoformat(), nx=True, ex=REUSE_SECONDS):
        state = await _refresh_state(db, redis, user)
        last = state.requested_at
        if last is not None and (state.data_updated_at is None or state.data_updated_at < last):
            # The last check is still running: wait for it with the same snapshot.
            return state
        # It finished: compare from here on, with nothing new asked of GitHub.
        await snapshots.save(redis, SNAPSHOT, user.id, now, open_now)
        return await _refresh_state(db, redis, user, requested_at=now, reused=True)
    # What the user sees now, so the page can say what the sync changed.
    await snapshots.save(redis, SNAPSHOT, user.id, now, open_now)
    asked = False
    sync_plan = await plan.build(db)
    if sync_plan.by_user.get(user.id):
        # Repos only this user watches, with their own token.
        await jobs.enqueue_job("sync_user", user.id, _job_id=f"sync-user:{user.id}")
        asked = True
    # The shared catalogue at most once per interval, whoever asks (the GitHub budget).
    if await redis.set(f"{REFRESH_PREFIX}catalogue", now.isoformat(), nx=True, ex=every):
        await jobs.enqueue_job("sync_catalogue", _job_id="sync-catalogue")
        asked = True
    if not asked:
        # Everything was checked moments ago for someone else: reuse that.
        await redis.delete(key)
        return await _refresh_state(db, redis, user, requested_at=now, reused=True)
    return await _refresh_state(db, redis, user)


# -------------------------------------------------------------- issue page


async def _live(
    request: Request,
    db: AsyncSession,
    redis: Redis,
    user: User,
    card: IssueCard,
    settings: Settings,
    *,
    force: bool = False,
) -> Live | None:
    """The issue as GitHub has it now, when our copy is older than a few minutes.

    force (Check now) asks GitHub even when our copy is new, unless someone checked
    in the last CHECK_REUSE_SECONDS.
    """
    if not force and utcnow() - card.refreshed_at < timedelta(seconds=settings.live_after_seconds):
        return None
    key = f"{LIVE_PREFIX}{card.repo_full_name.lower()}#{card.number}"
    cached = await redis.get(key)
    if cached:
        kept = Live.model_validate_json(cached)
        if not force or utcnow() - kept.checked_at < timedelta(seconds=CHECK_REUSE_SECONDS):
            return kept
    oauth, box = request.app.state.oauth, request.app.state.token_box
    if oauth is None or box is None:
        return None
    token = await accounts.usable_token(db, user.github, box, oauth)
    if token is None:
        return None
    try:
        data = await oauth.get_issue(token, card.repo_full_name, card.number)
    except GitHubAuthError:
        await accounts.mark_reconnect(db, user.github)
        return None
    except httpx.HTTPError:
        return None
    if data is None:
        live = Live(
            checked_at=utcnow(),
            open=False,
            assignees=[],
            comments=card.comments,
            note="This issue is gone from GitHub.",
        )
    else:
        is_open = data.get("state") == "open"
        assignees = [a["login"] for a in data.get("assignees") or [] if a.get("login")]
        comments = int(data.get("comments") or 0)
        note = None
        if not is_open:
            note = "Closed on GitHub since our last sync."
        elif assignees:
            note = "Assigned to " + ", ".join(f"@{a}" for a in assignees) + " since our last sync."
        elif comments > card.comments:
            new = comments - card.comments
            note = (
                f"{new} new comment{'s' if new != 1 else ''} since our last sync. Read them first."
            )
        live = Live(
            checked_at=utcnow(), open=is_open, assignees=assignees, comments=comments, note=note
        )
    await redis.set(key, live.model_dump_json(), ex=settings.live_after_seconds)
    return live


async def _find_card(db: AsyncSession, owner: str, name: str, number: int) -> IssueCard:
    card = await db.scalar(
        select(IssueCard).where(
            func.lower(IssueCard.repo_full_name) == f"{owner}/{name}".lower(),
            IssueCard.number == number,
        )
    )
    if card is None:
        raise HTTPException(404, "We do not track this issue, or it was closed.")
    return card


def _when(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


async def _facts(db: AsyncSession, user: User, card: IssueCard, taste: picks.Taste) -> Facts:
    raw = card.repo_facts or {}
    language = card.language
    your_level = None
    your_merged = 0
    if language:
        if taste.skills is not None:
            your_level = taste.skills.level("languages", language)
        same_language = select(func.lower(IssueCard.repo_full_name)).where(
            func.lower(IssueCard.language) == language.lower()
        )
        your_merged = (
            await db.scalar(
                select(func.count(TrackedPull.id)).where(
                    TrackedPull.user_id == user.id,
                    TrackedPull.merged.is_(True),
                    func.lower(TrackedPull.repo_full_name).in_(same_language),
                )
            )
            or 0
        )
    decided = raw.get("outside_prs_decided")
    return Facts(
        labels=list(card.labels),
        reply_median_days=raw.get("reply_median_days"),
        reply_samples=int(raw.get("reply_samples") or 0),
        outside_prs_accepted=raw.get("outside_prs_accepted") if decided else None,
        outside_prs_decided=decided or None,
        pushed_at=_when(raw.get("pushed_at")),
        language=language,
        your_level=your_level,
        your_merged=your_merged,
    )


async def _detail(
    request: Request,
    db: AsyncSession,
    redis: Redis,
    user: User,
    card: IssueCard,
    settings: Settings,
    *,
    force: bool = False,
) -> IssueDetail:
    taste = await picks.load_taste(db, user.id)
    hold = await db.scalar(
        select(Reservation).where(Reservation.card_id == card.id, Reservation.status == ACTIVE)
    )
    held_by_you = hold is not None and hold.user_id == user.id
    result = picks.fit(card, taste, utcnow())
    live = await _live(request, db, redis, user, card, settings, force=force)
    if force and live is None:
        raise HTTPException(
            503, "Could not reach GitHub just now. Try again in a minute, or sign in again."
        )
    base = _out(card, result, held_by_you)
    if hold is not None and not held_by_you:
        base["why"] = ["Someone else is trying this issue for the next two days."]
    if live is not None and (not live.open or live.assignees):
        # GitHub is newer than our copy: do not offer an issue that is taken or closed.
        base.update(
            availability="closed" if not live.open else Availability.CLAIMED.value,
            availability_label="Closed" if not live.open else Availability.CLAIMED.label,
            fit=None,
            why=[live.note] if live.note else [],
        )
    return IssueDetail(
        **base,
        repo_description=card.repo_description,
        availability_reasons=list(card.availability_reasons),
        difficulty_reasons=list(card.difficulty_reasons),
        health_reasons=list(card.health_reasons),
        checklist=list(card.checklist),
        repo_notes=card.repo_notes,
        refreshed_at=card.refreshed_at,
        held_until=hold.expires_at if held_by_you and hold else None,
        live=live,
        facts=await _facts(db, user, card, taste),
        estimates=Estimates(
            time_label=TimeBucket(card.time_bucket).label,
            likely_files=list(card.paths)[:8],
            fit=base["fit"],
            fit_parts={k: round(v * 100) for k, v in (result.parts if result else {}).items()},
        ),
    )


@router.get("/issues/{owner}/{name}/{number}", response_model=IssueDetail)
async def issue_page(
    owner: str,
    name: str,
    number: int,
    request: Request,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
    redis: Redis = Depends(get_redis),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> IssueDetail:
    card = await _find_card(db, owner, name, number)
    return await _detail(request, db, redis, user, card, settings)


@router.post(
    "/issues/{owner}/{name}/{number}/check",
    response_model=IssueDetail,
    dependencies=[Depends(require_csrf)],
)
async def check_issue(
    owner: str,
    name: str,
    number: int,
    request: Request,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
    redis: Redis = Depends(get_redis),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> IssueDetail:
    """Check now: read the issue on GitHub with the user's token, even if our copy is new.

    A check from the last CHECK_REUSE_SECONDS (anyone's) is reused, so pressing it
    again does not ask GitHub twice.
    """
    card = await _find_card(db, owner, name, number)
    return await _detail(request, db, redis, user, card, settings, force=True)


def similarity(card: IssueCard, other: IssueCard) -> int:
    """How alike two issues are: same repo, language, kind, level and shared labels."""
    score = 0
    if other.repo_full_name.lower() == card.repo_full_name.lower():
        score += 3
    if card.language and (other.language or "").lower() == card.language.lower():
        score += 2
    if other.issue_type == card.issue_type:
        score += 2
    if other.tier == card.tier:
        score += 1
    score += len({x.lower() for x in card.labels} & {x.lower() for x in other.labels})
    return score


@router.get("/issues/{owner}/{name}/{number}/similar", response_model=list[IssueOut])
async def similar_issues(
    owner: str,
    name: str,
    number: int,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[IssueOut]:
    """Up to SIMILAR open issues like this one that the user could take, most alike first."""
    card = await _find_card(db, owner, name, number)
    taste = await picks.load_taste(db, user.id)
    everything = picks.Taste(
        level=taste.level, skills=taste.skills, timezone=taste.timezone, prefs=taste.prefs
    )
    rows = await picks.ranked(db, user.id, everything, utcnow())
    scored = [
        (similarity(card, other), result.score, other, result)
        for other, result in rows
        if other.id != card.id
    ]
    # At least the same language or kind, so "similar" means something.
    scored = [row for row in scored if row[0] >= 2]
    scored.sort(key=lambda row: (-row[0], -row[1], row[2].id))
    return [issue_out(other, result) for _, _, other, result in scored[:SIMILAR]]


async def _card_at(db: AsyncSession, repo: str, number: int) -> IssueCard:
    card = await db.scalar(
        select(IssueCard).where(
            func.lower(IssueCard.repo_full_name) == repo.lower(), IssueCard.number == number
        )
    )
    if card is None:
        raise HTTPException(404, "FirstPR does not know this issue")
    return card


@router.post("/me/hidden", response_model=Hidden, dependencies=[Depends(require_csrf)])
async def hide_issue(
    body: HideIn,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> Hidden:
    """Dismiss an issue, or snooze it for a week: it leaves Explore and your daily picks."""
    card = await _card_at(db, body.repo, body.number)
    until = await picks.hide(db, user.id, card, utcnow(), snooze=body.action == "snooze")
    await db.commit()
    return Hidden(repo=card.repo_full_name, number=card.number, action=body.action, until=until)


@router.delete(
    "/me/hidden/{owner}/{name}/{number}",
    status_code=204,
    dependencies=[Depends(require_csrf)],
)
async def unhide_issue(
    owner: str,
    name: str,
    number: int,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    """Undo a dismiss or snooze."""
    card = await _card_at(db, f"{owner}/{name}", number)
    await picks.unhide(db, user.id, card)
    await db.commit()


@router.post("/me/events", status_code=204, dependencies=[Depends(require_csrf)])
async def record_event(
    body: EventIn,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    card = await db.scalar(
        select(IssueCard).where(
            func.lower(IssueCard.repo_full_name) == body.repo.lower(),
            IssueCard.number == body.number,
        )
    )
    if card is None:
        return
    taste = await picks.load_taste(db, user.id)
    await picks.log(db, user.id, card, body.surface, body.action, picks.fit(card, taste, utcnow()))
    await db.commit()
