"""Who is in the shared catalogue: one rule for every way a repo can get there.

The catalogue is the set of repos FirstPR sends everyone to (Trending, Explore,
daily picks). A repo gets in one of four ways:

- "pack":      a starter pack repo. Always in.
- "admin":     added by hand on /admin. Always in.
- "community": a repo someone added to My repos that cleared the bar below
               after its first sync. No limit on how many.
- "trending":  one of the week's fastest-growing public repos with beginner
               issues (firstpr_platform.trending.feed_catalogue): at most
               TRENDING_PER_DAY a day and TRENDING_CAP in total, on trial.

The bar is the same for every repo, and uses only what the sync already
measured (no extra GitHub calls): health MIN_HEALTH or more (how fast
maintainers reply, how many outside pull requests they merge, recent commits,
the PR backlog and contributor docs), at least MIN_FREE_ISSUES free issues, not
archived, and not opted out by its maintainers.

Community and trending repos that still fail the bar TRIAL after joining are
retired (retire_weak), which also makes room under the trending cap. Pack and
admin repos are never retired automatically; admins can still remove any repo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_platform import plan
from firstpr_platform.db import CatalogueRepo, IssueCard, RepoSync

COMMUNITY = "community"
TRENDING = "trending"
# Sources the bar can retire; "pack" and "admin" repos are never retired automatically.
RETIRABLE = (COMMUNITY, TRENDING)
# Health 75+ means maintainers reply quickly and merge outside pull requests.
MIN_HEALTH = 75
# A repo with fewer free issues has little to offer the rest of FirstPR yet.
MIN_FREE_ISSUES = 3
# Trending repos join on trial: this many a day, this many at most.
TRENDING_PER_DAY = 5
TRENDING_CAP = 50
# How long a community or trending repo may fail the bar before it is retired.
TRIAL = timedelta(days=7)
OPEN_STATES = ("free", "likely_free")


@dataclass
class Assessment:
    full_name: str
    analysed: bool = False  # False until the first sync produced issue cards
    health: int | None = None
    health_reasons: list[str] = field(default_factory=list)
    free_issues: int = 0
    in_catalogue: bool = False
    source: str | None = None  # "pack", "admin" or "community" when in the catalogue
    opted_out: bool = False
    archived: bool = False

    @property
    def passes(self) -> bool:
        return not self.blockers

    @property
    def blockers(self) -> list[str]:
        """Why this repo is not good enough for everyone's Trending (empty: it is)."""
        out = []
        if self.opted_out:
            out.append("Its maintainers asked FirstPR not to send people")
        if self.archived:
            out.append("The repo is archived")
        if not self.analysed:
            out.append("Not analysed yet: the first sync has not finished")
            return out
        if self.health is None or self.health < MIN_HEALTH:
            out.append(
                f"Health {self.health if self.health is not None else '?'} (needs {MIN_HEALTH})"
            )
        if self.free_issues < MIN_FREE_ISSUES:
            out.append(f"{self.free_issues} free issues (needs {MIN_FREE_ISSUES})")
        return out

    @property
    def verdict(self) -> str:
        if self.in_catalogue:
            return "On Trending: everyone on FirstPR gets its issues."
        if not self.analysed:
            return "Analysing: the first sync usually takes a minute or two."
        if self.passes:
            return "Good enough for Trending: it joins after the next sync."
        return "Only in your watchlist. Not on Trending: " + "; ".join(self.blockers) + "."


async def assess(db: AsyncSession, names: list[str]) -> dict[str, Assessment]:
    """One assessment per repo name, keyed by the lower-case name."""
    keys = {n.lower(): n for n in names}
    out = {key: Assessment(full_name=name) for key, name in keys.items()}
    if not keys:
        return out
    rows = await db.execute(
        select(
            func.lower(IssueCard.repo_full_name),
            func.max(IssueCard.health),
            func.count(IssueCard.id).filter(IssueCard.availability.in_(OPEN_STATES)),
            func.count(IssueCard.id),
        )
        .where(func.lower(IssueCard.repo_full_name).in_(keys))
        .group_by(func.lower(IssueCard.repo_full_name))
    )
    for key, health, free, _total in rows.all():
        found = out[key]
        found.analysed = True
        found.health = health
        found.free_issues = free or 0
    # The reasons behind the score, from any one card of the repo (they are per repo).
    for key in [k for k, a in out.items() if a.analysed]:
        reasons = await db.scalar(
            select(IssueCard.health_reasons)
            .where(func.lower(IssueCard.repo_full_name) == key)
            .limit(1)
        )
        out[key].health_reasons = list(reasons or [])
    for row in await db.scalars(
        select(CatalogueRepo).where(func.lower(CatalogueRepo.full_name).in_(keys))
    ):
        found = out[row.full_name.lower()]
        found.opted_out = row.opted_out_at is not None
        found.in_catalogue = not found.opted_out
        found.source = row.source
    for sync in await db.scalars(select(RepoSync).where(func.lower(RepoSync.full_name).in_(keys))):
        out[sync.full_name.lower()].archived = sync.status == "archived"
        # A repo synced with no open issues has no cards, but it was analysed.
        if sync.status == "synced":
            out[sync.full_name.lower()].analysed = True
    excluded = await plan.opted_out(db)
    for key in excluded & set(out):
        out[key].opted_out = True
        out[key].in_catalogue = False
    return out


async def promote(db: AsyncSession, names: list[str]) -> list[str]:
    """Add the repos that clear the bar to the catalogue. Returns the ones added."""
    added = []
    for found in (await assess(db, names)).values():
        if found.in_catalogue or found.opted_out or not found.passes:
            continue
        if await db.scalar(
            select(CatalogueRepo).where(
                func.lower(CatalogueRepo.full_name) == found.full_name.lower()
            )
        ):
            continue
        db.add(CatalogueRepo(full_name=found.full_name, source=COMMUNITY))
        added.append(found.full_name)
    if added:
        await db.commit()
    return added


async def retire_weak(db: AsyncSession, now: datetime) -> list[str]:
    """Retire community and trending repos that still fail the bar after their trial.

    Only repos the sync has analysed are judged; one the sync has not reached yet
    stays. Opted-out repos stay too: their row is what remembers the opt-out.
    """
    rows = list(
        await db.scalars(
            select(CatalogueRepo).where(
                CatalogueRepo.source.in_(RETIRABLE), CatalogueRepo.added_at <= now - TRIAL
            )
        )
    )
    if not rows:
        return []
    found = await assess(db, [r.full_name for r in rows])
    retired = []
    for row in rows:
        verdict = found[row.full_name.lower()]
        if verdict.analysed and not verdict.opted_out and not verdict.passes:
            await db.delete(row)
            retired.append(row.full_name)
    if retired:
        await db.commit()
    return retired
