"""The skill radar and "where to grow next", from the user's own pull requests.

Each tracked pull request counts for its repo's main language and for its kind of
change (docs, tests, bug, feature, refactor, ci). A skill's score is 20 points per
merged pull request and 5 per open one, up to 100, so it grows with real work.
The same score as it stood THEN_DAYS ago gives the dashed outline on /radar.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_platform import picks
from firstpr_platform.db import (
    ACTIVE,
    IssueCard,
    RepoProfile,
    Reservation,
    TrackedPull,
    Workspace,
)
from issueradar.engine.difficulty import kind_of_change
from issueradar.models import IssueType

MERGED_POINTS = 20
OPEN_POINTS = 5
THEN_DAYS = 90
GROW = 3
KIND_LABELS = {
    IssueType.DOCS.value: "Docs",
    IssueType.TESTS.value: "Tests",
    IssueType.BUG.value: "Bug fixes",
    IssueType.FEATURE.value: "Features",
    IssueType.REFACTOR.value: "Refactoring",
    IssueType.CI.value: "CI and builds",
}
OTHER = "Other"


@dataclass
class PullSkill:
    repo: str
    language: str
    kind: str
    merged: bool
    state: str
    opened_at: datetime | None
    closed_at: datetime | None


@dataclass
class Axis:
    name: str
    score: int
    then: int
    pulls: int
    merged: int


def score(merged: int, open_: int) -> int:
    return min(100, merged * MERGED_POINTS + open_ * OPEN_POINTS)


def _as_of(item: PullSkill, when: datetime | None) -> tuple[int, int]:
    """(merged, open) for one pull request as it stood at `when` (None: now)."""
    if when is None:
        if item.merged:
            return 1, 0
        return (0, 1) if item.state == "open" else (0, 0)
    if item.opened_at is None or item.opened_at > when:
        return 0, 0
    if item.closed_at is not None and item.closed_at <= when:
        return (1, 0) if item.merged else (0, 0)
    return 0, 1


def axes(items: list[PullSkill], now: datetime, by: str) -> list[Axis]:
    """One axis per language (by="language") or kind of change, strongest first."""
    then = now - timedelta(days=THEN_DAYS)
    groups: dict[str, list[PullSkill]] = {}
    for item in items:
        name = item.language if by == "language" else KIND_LABELS.get(item.kind, OTHER)
        groups.setdefault(name, []).append(item)
    out = []
    for name, group in groups.items():
        now_counts = [_as_of(i, None) for i in group]
        then_counts = [_as_of(i, then) for i in group]
        out.append(
            Axis(
                name=name,
                score=score(sum(m for m, _ in now_counts), sum(o for _, o in now_counts)),
                then=score(sum(m for m, _ in then_counts), sum(o for _, o in then_counts)),
                pulls=len(group),
                merged=sum(1 for i in group if i.merged),
            )
        )
    return sorted(out, key=lambda a: (-a.score, -a.pulls, a.name.lower()))


async def pull_skills(db: AsyncSession, user_id: int) -> list[PullSkill]:
    """The user's tracked pull requests, each with a language and a kind of change."""
    pulls = list(await db.scalars(select(TrackedPull).where(TrackedPull.user_id == user_id)))
    if not pulls:
        return []
    repos = {p.repo_full_name.lower() for p in pulls}
    languages: dict[str, str] = {
        name.lower(): lang
        for name, lang in (
            await db.execute(
                select(RepoProfile.full_name, RepoProfile.language).where(
                    func.lower(RepoProfile.full_name).in_(repos)
                )
            )
        ).all()
        if lang
    }
    # Repos without a profile yet: the language most of their issue cards have.
    seen: dict[str, Counter[str]] = {}
    for name, lang in (
        await db.execute(
            select(IssueCard.repo_full_name, IssueCard.language).where(
                func.lower(IssueCard.repo_full_name).in_(repos - set(languages))
            )
        )
    ).all():
        if lang:
            seen.setdefault(name.lower(), Counter())[lang] += 1
    for key, counts in seen.items():
        languages[key] = counts.most_common(1)[0][0]
    # A pull request opened from Start working has the issue's own kind of change.
    kinds: dict[tuple[str, int], str] = {}
    for ws, kind in (
        await db.execute(
            select(Workspace, IssueCard.issue_type)
            .join(
                IssueCard,
                (func.lower(IssueCard.repo_full_name) == func.lower(Workspace.repo_full_name))
                & (IssueCard.number == Workspace.number),
            )
            .where(Workspace.user_id == user_id, Workspace.pr_number.is_not(None))
        )
    ).all():
        if ws.pr_number is not None:
            kinds[(ws.repo_full_name.lower(), ws.pr_number)] = kind
    return [
        PullSkill(
            repo=p.repo_full_name,
            language=languages.get(p.repo_full_name.lower(), OTHER),
            kind=kinds.get((p.repo_full_name.lower(), p.number)) or kind_of_change(p.title).value,
            merged=p.merged,
            state=p.state,
            opened_at=p.opened_at,
            closed_at=p.closed_at,
        )
        for p in pulls
    ]


@dataclass
class Suggestion:
    card: IssueCard
    fit: picks.Fit
    skill: str
    why: str


def _weakest(languages: list[Axis], kinds: list[Axis], taste: picks.Taste) -> list[tuple[str, str]]:
    """(by, name) of skills to grow, weakest first: known languages with no merged work
    come first, then the lowest-scoring languages, then kinds of change."""
    out: list[tuple[str, str]] = []
    scored = {a.name.lower() for a in languages}
    declared = list((taste.skills.languages if taste.skills else {}).keys())
    for name in sorted(declared, key=str.lower):
        if name.lower() not in scored:
            out.append(("language", name))
    for axis in sorted(languages, key=lambda a: (a.score, a.name.lower())):
        if axis.name != OTHER:
            out.append(("language", axis.name))
    labels = {v: k for k, v in KIND_LABELS.items()}
    done = {a.name for a in kinds}
    for kind, label in KIND_LABELS.items():
        if label not in done:
            out.append(("kind", kind))
    for axis in sorted(kinds, key=lambda a: (a.score, a.name)):
        if axis.name in labels:
            out.append(("kind", labels[axis.name]))
    return out


async def grow_next(
    db: AsyncSession,
    user_id: int,
    languages: list[Axis],
    kinds: list[Axis],
    now: datetime,
) -> list[Suggestion]:
    """Up to GROW free issues from the weakest skills, best fit first, one per repo."""
    taste = await picks.load_taste(db, user_id)
    held = set(
        await db.scalars(
            select(Reservation.card_id).where(
                Reservation.user_id == user_id, Reservation.status == ACTIVE
            )
        )
    )
    cards = [c for c in await db.scalars(select(IssueCard)) if c.id not in held]
    scored = [(c, f) for c in cards if (f := picks.fit(c, taste, now)) is not None]
    scored.sort(key=lambda pair: -pair[1].score)
    by_language = {a.name.lower(): a for a in languages}
    by_kind = {a.name: a for a in kinds}
    out: list[Suggestion] = []
    repos: set[str] = set()
    for by, name in _weakest(languages, kinds, taste):
        if len(out) >= GROW:
            break
        if any(s.skill.lower() == name.lower() for s in out):
            continue
        for card, fit in scored:
            if card.repo_full_name.lower() in repos:
                continue
            if by == "language":
                match = (card.language or "").lower() == name.lower() or name.lower() in {
                    lang.lower() for lang in card.languages
                }
            else:
                match = card.issue_type == name
            if not match:
                continue
            if by == "language":
                axis = by_language.get(name.lower())
                skill = name
                why = (
                    f"{skill}: {axis.merged} merged of {axis.pulls} pull requests so far"
                    if axis
                    else f"{skill} is in your skills but none of your pull requests use it yet"
                )
            else:
                skill = KIND_LABELS.get(name, name)
                kind_axis = by_kind.get(skill)
                why = (
                    f"{skill}: {kind_axis.merged} merged so far"
                    if kind_axis
                    else f"You have not done {skill.lower()} work yet"
                )
            out.append(Suggestion(card=card, fit=fit, skill=skill, why=why))
            repos.add(card.repo_full_name.lower())
            break
    return out
