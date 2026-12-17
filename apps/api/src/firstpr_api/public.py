"""Pages for people who are not signed in: live numbers, the stack picker,
Trending, issue previews, public profiles and the sitemap.

Everything is read-only, cached in Redis for a few minutes and rate-limited per
IP address. Only public data is shown: catalogue issues, and profiles whose
owner switched them to public.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from typing import Literal, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_api.deps import get_db, get_redis, optional_user
from firstpr_platform import picks, plan, preferences, progress
from firstpr_platform import trending as trending_engine
from firstpr_platform.analytics import FROM_BROWSER
from firstpr_platform.db import (
    ACTIVE,
    CatalogueRepo,
    IssueCard,
    Profile,
    Reservation,
    TrackedPull,
    TrendingRank,
    TrendingRepo,
    User,
    UserSkill,
    Workspace,
    utcnow,
)
from issueradar.engine.stack import SkillProfile
from issueradar.models import Availability, Tier, TimeBucket

router = APIRouter(prefix="/public")

CACHE_PREFIX = "firstpr:public:"
# Written by the worker's hourly trending run (firstpr_worker.jobs.TRENDING_CHANGE_KEY).
TRENDING_CHANGE_KEY = "firstpr:trending:change:"
CACHE_SECONDS = 300
# Visitors see this many rows of a Trending list; signing in shows the rest.
PREVIEW_ROWS = 10
PAGE_CACHE_SECONDS = 3600
LIMIT_PREFIX = "firstpr:ratelimit:public:"
REQUESTS_PER_MINUTE = 120

T = TypeVar("T", bound=BaseModel)


async def rate_limit(request: Request, redis: Redis = Depends(get_redis)) -> None:  # noqa: B008
    ip = request.client.host if request.client else "unknown"
    key = f"{LIMIT_PREFIX}{ip}:{int(utcnow().timestamp() // 60)}"
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, 120)
    if count > REQUESTS_PER_MINUTE:
        raise HTTPException(429, "Too many requests. Try again in a minute.")


async def cached(
    redis: Redis, key: str, model: type[T], make: Callable[[], Awaitable[T]], seconds: int
) -> T:
    raw = await redis.get(CACHE_PREFIX + key)
    if raw:
        return model.model_validate_json(raw)
    value = await make()
    await redis.set(CACHE_PREFIX + key, value.model_dump_json(), ex=seconds)
    return value


class Stats(BaseModel):
    free_issues: int
    repos: int
    people: int
    merged_this_week: int
    merged_total: int


class PublicIssue(BaseModel):
    repo: str
    number: int
    title: str
    language: str | None
    tier: str
    time_label: str
    labels: list[str]
    health: int | None
    comments: int
    updated_at: datetime | None
    why_free: str | None


class IssueList(BaseModel):
    items: list[PublicIssue]


class IssuePreview(PublicIssue):
    repo_description: str | None
    availability: str
    availability_label: str
    url: str | None
    checklist: list[str]
    difficulty_reasons: list[str]
    health_reasons: list[str]


class MergedItem(BaseModel):
    repo: str
    number: int
    title: str
    url: str | None
    merged_at: datetime | None
    # Only for people with a public profile.
    handle: str | None


class RepoItem(BaseModel):
    repo: str
    description: str | None
    language: str | None
    free_issues: int
    health: int | None


class Trending(BaseModel):
    # True for a visitor: each list is cut to PREVIEW_ROWS, and `total` says how long it is.
    preview: bool = False
    total: int = 0
    tab: str
    issues: list[PublicIssue]
    repos: list[RepoItem]
    merged: list[MergedItem]


class PublicDay(BaseModel):
    day: date
    minutes: int
    green: bool


class PublicProfile(BaseModel):
    handle: str
    name: str | None
    avatar_url: str | None
    xp: int
    streak: int
    best_streak: int
    merged: int
    repos: int
    badges: list[str]
    skills: list[str]
    calendar: list[PublicDay]
    merged_pulls: list[MergedItem]


class SitemapEntry(BaseModel):
    path: str
    updated_at: datetime | None


class Sitemap(BaseModel):
    entries: list[SitemapEntry]


def _issue(card: IssueCard) -> PublicIssue:
    return PublicIssue(
        repo=card.repo_full_name,
        number=card.number,
        title=card.title,
        language=card.language,
        tier=card.tier,
        time_label=TimeBucket(card.time_bucket).label,
        labels=list(card.labels)[:5],
        health=card.health,
        comments=card.comments,
        updated_at=card.updated_at,
        why_free=card.availability_reasons[0] if card.availability_reasons else None,
    )


async def _open_cards(db: AsyncSession, stack: str | None, level: Tier) -> list[IssueCard]:
    """Free issues nobody holds, best first for a newcomer in this stack."""
    skills = SkillProfile.model_validate({"languages": {stack: "medium"}}) if stack else None
    taste = picks.Taste(level=level, skills=skills)
    ranked = await picks.ranked(db, 0, taste, utcnow())
    cards = [card for card, _ in ranked]
    if stack:
        cards = [
            c
            for c in cards
            if stack in {x.lower() for x in c.languages} or (c.language or "").lower() == stack
        ]
    return cards


async def _merged(db: AsyncSession, since: datetime | None, limit: int) -> list[MergedItem]:
    """Pull requests merged through FirstPR (they come from a workspace)."""
    query = (
        select(TrackedPull, User.handle, Profile.public)
        .join(User, User.id == TrackedPull.user_id)
        .outerjoin(Profile, Profile.user_id == TrackedPull.user_id)
        .join(
            Workspace,
            (Workspace.user_id == TrackedPull.user_id)
            & (func.lower(Workspace.repo_full_name) == func.lower(TrackedPull.repo_full_name))
            & (Workspace.pr_number == TrackedPull.number),
        )
        .where(TrackedPull.merged.is_(True))
        .order_by(TrackedPull.closed_at.desc())
        .limit(limit)
    )
    if since is not None:
        query = query.where(TrackedPull.closed_at >= since)
    rows = (await db.execute(query)).all()
    return [
        MergedItem(
            repo=pull.repo_full_name,
            number=pull.number,
            title=pull.title,
            url=pull.url,
            merged_at=pull.closed_at,
            handle=handle if public else None,
        )
        for pull, handle, public in rows
    ]


# ---------------------------------------------------------------- endpoints


@router.get("/stats", response_model=Stats, dependencies=[Depends(rate_limit)])
async def stats(
    db: AsyncSession = Depends(get_db),  # noqa: B008
    redis: Redis = Depends(get_redis),  # noqa: B008
) -> Stats:
    async def make() -> Stats:
        week = utcnow() - timedelta(days=7)
        free = await db.scalar(
            select(func.count(IssueCard.id)).where(IssueCard.availability.in_(picks.OPEN_STATES))
        )
        merged_week = len(await _merged(db, week, 10_000))
        merged_all = len(await _merged(db, None, 100_000))
        return Stats(
            free_issues=free or 0,
            repos=await db.scalar(select(func.count()).select_from(CatalogueRepo)) or 0,
            people=await db.scalar(select(func.count()).select_from(User)) or 0,
            merged_this_week=merged_week,
            merged_total=merged_all,
        )

    return await cached(redis, "stats", Stats, make, CACHE_SECONDS)


@router.get("/issues", response_model=IssueList, dependencies=[Depends(rate_limit)])
async def stack_picker(
    stack: Literal["python", "typescript", "javascript", "java", "go", "rust"] = "python",
    db: AsyncSession = Depends(get_db),  # noqa: B008
    redis: Redis = Depends(get_redis),  # noqa: B008
) -> IssueList:
    """The intro page's stack picker: the best four beginner issues in one stack."""

    async def make() -> IssueList:
        cards = await _open_cards(db, stack, Tier.BEGINNER)
        return IssueList(items=[_issue(c) for c in cards[:4]])

    return await cached(redis, f"issues:{stack}", IssueList, make, CACHE_SECONDS)


@router.get("/trending", response_model=Trending, dependencies=[Depends(rate_limit)])
async def trending(
    tab: Literal["fresh", "beginner", "repos", "merged"] = "fresh",
    db: AsyncSession = Depends(get_db),  # noqa: B008
    redis: Redis = Depends(get_redis),  # noqa: B008
    user: User | None = Depends(optional_user),  # noqa: B008
) -> Trending:
    async def make() -> Trending:
        out = Trending(tab=tab, issues=[], repos=[], merged=[])
        if tab == "fresh":
            cards = await _open_cards(db, None, Tier.BEGINNER)
            cards.sort(key=lambda c: c.opened_at.timestamp() if c.opened_at else 0, reverse=True)
            out.issues = [_issue(c) for c in cards[:20]]
        elif tab == "beginner":
            cards = [c for c in await _open_cards(db, None, Tier.BEGINNER) if c.tier == "beginner"]
            out.issues = [_issue(c) for c in cards[:20]]
        elif tab == "repos":
            # Only the shared catalogue (starter packs, admin picks and community repos
            # that cleared the bar), not repos someone watches just for themselves.
            catalogue = {n.lower() for n in await db.scalars(select(CatalogueRepo.full_name))}
            catalogue -= await plan.opted_out(db)
            rows = await db.execute(
                select(
                    IssueCard.repo_full_name,
                    func.max(IssueCard.repo_description),
                    func.max(IssueCard.language),
                    func.count(IssueCard.id),
                    func.max(IssueCard.health),
                )
                .where(
                    IssueCard.availability.in_(picks.OPEN_STATES),
                    func.lower(IssueCard.repo_full_name).in_(catalogue),
                )
                .group_by(IssueCard.repo_full_name)
                .order_by(func.max(IssueCard.health).desc(), func.count(IssueCard.id).desc())
                .limit(20)
            )
            out.repos = [
                RepoItem(repo=r, description=d, language=lang, free_issues=n, health=h)
                for r, d, lang, n, h in rows.all()
            ]
        else:
            out.merged = await _merged(db, utcnow() - timedelta(days=7), 20)
        return out

    full = await cached(redis, f"trending:{tab}", Trending, make, CACHE_SECONDS)
    total = len(full.issues) + len(full.repos) + len(full.merged)
    if user is not None:
        return full.model_copy(update={"total": total})
    return full.model_copy(
        update={
            "issues": full.issues[:PREVIEW_ROWS],
            "repos": full.repos[:PREVIEW_ROWS],
            "merged": full.merged[:PREVIEW_ROWS],
            "preview": True,
            "total": total,
        }
    )


class TrendingRepoItem(BaseModel):
    rank: int
    repo: str
    description: str | None
    language: str | None
    stars: int
    stars_gained: int
    forks_gained: int
    # Trending score, 0-100, with the weights in TrendingRepos.weights.
    score: int
    # Open "good first issue" + "help wanted" issues, and commits in the last 7 days.
    help_wanted: int | None
    commits_week: int | None
    # "growth": measured from FirstPR's own star snapshots; "new": created inside the window.
    method: str
    # The gain is counted from here: the window start, or later while history builds up.
    since: datetime
    forks: int
    good_first_issues: int | None
    url: str | None
    avatar_url: str | None
    in_catalogue: bool
    # Entered the ranking in the last hourly run. Shown as "New" until the next one.
    new: bool = False


class RankChange(BaseModel):
    """What the last hourly run changed in this window's ranking (all languages)."""

    entered: int
    left: int
    moved: int
    first_run: bool
    nothing: bool
    computed_at: datetime
    # How many repos the list had before and after the run (0 from runs before this was kept).
    before: int = 0
    after: int = 0


class Weights(BaseModel):
    stars: int
    forks: int
    commits: int
    good_issues: int


class VersusDefault(BaseModel):
    """How the list with someone's own weights differs from the default list."""

    moved: int
    entered: int


class TrendingRepos(BaseModel):
    window: str
    language: str
    weights: Weights
    default_weights: Weights
    # True when the weights are not the defaults.
    custom: bool
    # False until the hourly run has stored the score's parts; the default order is shown.
    weights_applied: bool
    versus_default: VersusDefault | None
    computed_at: datetime | None
    change: RankChange | None
    # How many public repos FirstPR follows for this ranking, and since when.
    tracked: int
    tracking_since: datetime | None
    languages: list[str]
    repos: list[TrendingRepoItem]
    # True for a visitor: only the top PREVIEW_ROWS, with the default weights.
    preview: bool = False
    # How many repos the full list has.
    total: int = 0


@router.get("/trending/repos", response_model=TrendingRepos, dependencies=[Depends(rate_limit)])
async def trending_repos(
    window: Literal["day", "week", "month"] = "week",
    language: str = Query(default="", max_length=100),
    stars: int | None = Query(default=None, ge=0, le=preferences.MAX_WEIGHT),
    forks: int | None = Query(default=None, ge=0, le=preferences.MAX_WEIGHT),
    commits: int | None = Query(default=None, ge=0, le=preferences.MAX_WEIGHT),
    issues: int | None = Query(default=None, ge=0, le=preferences.MAX_WEIGHT),
    db: AsyncSession = Depends(get_db),  # noqa: B008
    redis: Redis = Depends(get_redis),  # noqa: B008
    user: User | None = Depends(optional_user),  # noqa: B008
) -> TrendingRepos:
    """The one global ranking of public repos gaining stars fastest.

    Signed in, the whole list, re-ordered by the user's own weights when they give
    some (weights not given keep their default). A visitor sees the top
    PREVIEW_ROWS with the default weights.
    """
    given = {"stars": stars, "forks": forks, "commits": commits, "good_issues": issues}
    if user is None:
        given = {}
    weights = preferences.trending_weights({k: v for k, v in given.items() if v is not None})
    custom = weights != preferences.TRENDING_DEFAULTS
    shown = trending_engine.TOP_ALL if language == "" else trending_engine.TOP_PER_LANGUAGE

    async def make() -> TrendingRepos:
        rows = (
            await db.execute(
                select(TrendingRank, TrendingRepo)
                .join(TrendingRepo, TrendingRepo.github_id == TrendingRank.github_id)
                .where(TrendingRank.window == window, TrendingRank.language == language)
                .order_by(TrendingRank.rank)
            )
        ).all()
        repo_of = {rank.github_id: repo for rank, repo in rows}
        default_order = [(rank, rank.score) for rank, _ in rows]
        # Rows from before the parts were stored have none; they keep the default order.
        applied = not rows or any(
            rank.stars_part or rank.forks_part or rank.commits_part or rank.good_issues_part
            for rank, _ in rows
        )
        ordered = (
            trending_engine.rescore([rank for rank, _ in rows], weights)
            if custom and applied
            else default_order
        )[:shown]
        versus = None
        if custom and applied:
            before = {rank.github_id: i for i, (rank, _) in enumerate(default_order[:shown])}
            after = [rank.github_id for rank, _ in ordered]
            versus = VersusDefault(
                moved=sum(1 for i, gid in enumerate(after) if gid in before and before[gid] != i),
                entered=sum(1 for gid in after if gid not in before),
            )
        catalogue = {n.lower() for n in await db.scalars(select(CatalogueRepo.full_name))}
        stored_change = await redis.get(TRENDING_CHANGE_KEY + window)
        stored = json.loads(stored_change) if stored_change else None
        new_ids = set(stored.get("entered_ids", [])) if stored else set()
        items = [
            TrendingRepoItem(
                rank=position,
                repo=repo.full_name,
                description=repo.description,
                language=repo.language,
                stars=repo.stars,
                stars_gained=rank.stars_gained,
                forks_gained=rank.forks_gained,
                score=round(value * 100),
                help_wanted=repo.help_wanted,
                commits_week=repo.commits_week,
                method=rank.method,
                since=rank.since,
                forks=repo.forks,
                good_first_issues=repo.good_first_issues,
                url=repo.html_url,
                avatar_url=repo.avatar_url,
                in_catalogue=repo.full_name.lower() in catalogue,
                new=rank.github_id in new_ids,
            )
            for position, (rank, value) in enumerate(ordered, start=1)
            for repo in [repo_of[rank.github_id]]
        ]
        languages = sorted(
            set(
                await db.scalars(
                    select(TrendingRank.language).where(
                        TrendingRank.window == window, TrendingRank.language != ""
                    )
                )
            ),
            key=lambda name: (name not in trending_engine.LANGUAGES, name.lower()),
        )
        computed = await db.scalar(
            select(func.max(TrendingRank.computed_at)).where(TrendingRank.window == window)
        )
        tracked = await db.scalar(select(func.count()).select_from(TrendingRepo)) or 0
        since = await db.scalar(select(func.min(TrendingRepo.first_seen_at)))
        change = None
        if stored:
            first, moves = stored["first_run"], stored["entered"] + stored["left"] + stored["moved"]
            change = RankChange(
                entered=stored["entered"],
                left=stored["left"],
                moved=stored["moved"],
                first_run=first,
                nothing=not first and moves == 0,
                computed_at=stored["computed_at"],
                before=stored.get("before", 0),
                after=stored.get("after", 0),
            )
        return TrendingRepos(
            window=window,
            language=language,
            weights=Weights(**weights),
            default_weights=Weights(**preferences.TRENDING_DEFAULTS),
            custom=custom,
            weights_applied=applied,
            versus_default=versus,
            computed_at=computed,
            change=change,
            tracked=tracked,
            tracking_since=since,
            languages=languages,
            repos=items,
        )

    full = await cached(
        redis,
        f"trending-repos:{window}:{language.lower()}:" + ",".join(map(str, weights.values())),
        TrendingRepos,
        make,
        CACHE_SECONDS,
    )
    if user is not None:
        return full.model_copy(update={"total": len(full.repos)})
    return full.model_copy(
        update={"repos": full.repos[:PREVIEW_ROWS], "preview": True, "total": len(full.repos)}
    )


@router.get(
    "/issues/{owner}/{name}/{number}",
    response_model=IssuePreview,
    dependencies=[Depends(rate_limit)],
)
async def issue_preview(
    owner: str,
    name: str,
    number: int,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> IssuePreview:
    card = await db.scalar(
        select(IssueCard).where(
            func.lower(IssueCard.repo_full_name) == f"{owner}/{name}".lower(),
            IssueCard.number == number,
        )
    )
    if card is None:
        raise HTTPException(404, "We do not track this issue, or it was closed.")
    held = await db.scalar(
        select(Reservation.id).where(Reservation.card_id == card.id, Reservation.status == ACTIVE)
    )
    state = Availability(card.availability)
    label = "Someone is working on it" if held else state.label
    return IssuePreview(
        **_issue(card).model_dump(),
        repo_description=card.repo_description,
        availability="held" if held else card.availability,
        availability_label=label,
        url=card.url,
        checklist=list(card.checklist),
        difficulty_reasons=list(card.difficulty_reasons),
        health_reasons=list(card.health_reasons),
    )


@router.get("/profiles/{handle}", response_model=PublicProfile, dependencies=[Depends(rate_limit)])
async def public_profile(
    handle: str,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> PublicProfile:
    user = await db.scalar(select(User).where(func.lower(User.handle) == handle.lower()))
    profile = await db.get(Profile, user.id) if user else None
    if user is None or profile is None or not profile.public:
        # The same answer for "no such person" and "private", so nothing leaks.
        raise HTTPException(404, "No public profile here.")
    taste = await picks.load_taste(db, user.id)
    today = picks.local_day(taste, utcnow())
    known = await progress.days(db, user.id, today - timedelta(days=400), today)
    streak = progress.streak(known, today)
    first = today - timedelta(days=today.weekday()) - timedelta(weeks=52)
    calendar = []
    d = first
    while d <= today:
        item = known.get(d, progress.Day(d))
        calendar.append(PublicDay(day=d, minutes=item.minutes, green=item.green))
        d += timedelta(days=1)
    merged_rows = list(
        await db.scalars(
            select(TrackedPull)
            .where(TrackedPull.user_id == user.id, TrackedPull.merged.is_(True))
            .order_by(TrackedPull.closed_at.desc())
        )
    )
    earned = await progress.earned(db, user.id)
    skills = await db.scalars(select(UserSkill.name).where(UserSkill.user_id == user.id))
    return PublicProfile(
        handle=user.handle,
        name=user.name,
        avatar_url=user.avatar_url,
        xp=user.xp,
        streak=streak.current,
        best_streak=streak.best,
        merged=len(merged_rows),
        repos=len({p.repo_full_name.lower() for p in merged_rows}),
        badges=[b.name for b in progress.BADGES if b.key in earned],
        skills=sorted(set(skills)),
        calendar=calendar,
        merged_pulls=[
            MergedItem(
                repo=p.repo_full_name,
                number=p.number,
                title=p.title,
                url=p.url,
                merged_at=p.closed_at,
                handle=user.handle,
            )
            for p in merged_rows[:20]
        ],
    )


@router.get("/sitemap", response_model=Sitemap, dependencies=[Depends(rate_limit)])
async def sitemap(
    db: AsyncSession = Depends(get_db),  # noqa: B008
    redis: Redis = Depends(get_redis),  # noqa: B008
) -> Sitemap:
    async def make() -> Sitemap:
        entries = [
            SitemapEntry(path="/", updated_at=None),
            SitemapEntry(path="/trending", updated_at=None),
        ]
        cards = await db.scalars(
            select(IssueCard)
            .where(IssueCard.availability.in_(picks.OPEN_STATES))
            .order_by(IssueCard.updated_at.desc())
            .limit(1000)
        )
        entries += [
            SitemapEntry(path=f"/i/{c.repo_full_name}/{c.number}", updated_at=c.updated_at)
            for c in cards
        ]
        handles = await db.scalars(
            select(User.handle)
            .join(Profile, Profile.user_id == User.id)
            .where(Profile.public.is_(True))
        )
        entries += [SitemapEntry(path=f"/u/{h}", updated_at=None) for h in handles]
        return Sitemap(entries=entries)

    return await cached(redis, "sitemap", Sitemap, make, PAGE_CACHE_SECONDS)


class EventIn(BaseModel):
    event: str
    anonymous_id: str
    properties: dict[str, str] = {}


@router.post("/events", status_code=204, dependencies=[Depends(rate_limit)])
async def browser_event(body: EventIn, request: Request) -> None:
    """Funnel events from the public pages, passed on to PostHog (if it is set up)."""
    if body.event not in FROM_BROWSER or not 8 <= len(body.anonymous_id) <= 64:
        raise HTTPException(422, "Unknown event")
    props = {k[:40]: v[:200] for k, v in list(body.properties.items())[:10]}
    await request.app.state.analytics.capture(body.event, body.anonymous_id, props)
