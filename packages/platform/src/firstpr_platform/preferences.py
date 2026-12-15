"""What each user can tune, and the defaults everyone starts from. One place for both.

Two kinds of weights, both given as whole numbers 0-100 that need not add up to
100: each one counts for its share of the total (40, 15, 25, 20 is 40%, 15%, 25%,
20%; so is 8, 3, 5, 4).

* Trending weights: how the global repo ranking on /trending is ordered.
* Ranking weights: how issues are ordered for one user (Explore, daily picks).
  Their defaults are the engine's own (packages/core defaults.yaml), so the
  website and the CLI rank alike until a user changes them.

Issue-finding preferences also filter: the kinds of issue a user wants, a
minimum repo health, repo sizes by stars, and skipping issues that need a
discussion first. They are kept on the user's profile as one JSON value.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from issueradar.config.settings import RankingWeights, load_settings
from issueradar.models import IssueType

# Trending score parts and their default weights.
TRENDING_DEFAULTS: dict[str, int] = {"stars": 40, "forks": 15, "commits": 25, "good_issues": 20}
TRENDING_LABELS: dict[str, str] = {
    "stars": "Stars gained",
    "forks": "Forks gained",
    "commits": "Commits this week",
    "good_issues": "Good first issues and help wanted",
}
# Issue ranking parts, in the engine's names.
RANKING_KEYS = ("tier_fit", "repo_health", "stack_fit", "freshness", "low_competition")
RANKING_LABELS: dict[str, str] = {
    "tier_fit": "Matches your level",
    "repo_health": "Repo health",
    "stack_fit": "Uses what you know",
    "freshness": "Recently active",
    "low_competition": "Few people on it",
}
ISSUE_KINDS: tuple[str, ...] = tuple(kind.value for kind in IssueType)
# Repo sizes by stars: lower bound included, upper bound not.
SIZES: dict[str, tuple[int, int | None]] = {
    "small": (0, 1_000),
    "medium": (1_000, 10_000),
    "large": (10_000, None),
}
SIZE_LABELS: dict[str, str] = {
    "small": "Small (under 1,000 stars)",
    "medium": "Medium (1,000 to 10,000 stars)",
    "large": "Large (10,000 stars or more)",
}
MAX_WEIGHT = 100


@lru_cache(maxsize=1)
def ranking_defaults() -> dict[str, int]:
    """The engine's issue ranking weights, as whole percentages."""
    weights = load_settings().ranking.weights.model_dump()
    return {key: round(weights[key] * 100) for key in RANKING_KEYS}


def _weights(raw: Any, defaults: Mapping[str, int]) -> dict[str, int]:
    """Known keys only, each a whole number 0-100; missing ones take the default.

    Weights that are all 0 rank nothing, so they fall back to the defaults.
    """
    out = dict(defaults)
    if isinstance(raw, Mapping):
        for key in defaults:
            value = raw.get(key)
            if isinstance(value, bool) or not isinstance(value, int | float):
                continue
            out[key] = max(0, min(MAX_WEIGHT, round(value)))
    return out if any(out.values()) else dict(defaults)


def shares(weights: Mapping[str, int]) -> dict[str, float]:
    """Each weight as its share of the total (they add up to 1)."""
    total = sum(weights.values())
    return {key: value / total for key, value in weights.items()}


def trending_weights(raw: Any = None) -> dict[str, int]:
    return _weights(raw, TRENDING_DEFAULTS)


def ranking_weights(raw: Any = None) -> dict[str, int]:
    return _weights(raw, ranking_defaults())


@lru_cache(maxsize=256)
def _engine_weights(items: tuple[tuple[str, int], ...]) -> RankingWeights:
    # Shares of whole numbers add up to 1 within float error, which the engine's check allows.
    return RankingWeights.model_validate(shares(dict(items)))


def engine_weights(weights: Mapping[str, int]) -> RankingWeights:
    """Ranking weights in the form the engine's ranking takes."""
    return _engine_weights(tuple(sorted(weights.items())))


@dataclass
class Prefs:
    """One user's choices. Empty lists mean "any"."""

    trending: dict[str, int] = field(default_factory=trending_weights)
    ranking: dict[str, int] = field(default_factory=ranking_weights)
    kinds: list[str] = field(default_factory=list)
    min_health: int = 0
    sizes: list[str] = field(default_factory=list)
    skip_discussion_first: bool = False

    @property
    def custom_ranking(self) -> bool:
        return self.ranking != ranking_defaults()

    def allows(self, *, issue_type: str, health: int | None, stars: int, discussion: bool) -> bool:
        """Whether an issue passes this user's filters. Unknown health passes a minimum."""
        if self.kinds and issue_type not in self.kinds:
            return False
        if self.min_health and health is not None and health < self.min_health:
            return False
        if self.sizes and not any(_in_size(stars, size) for size in self.sizes):
            return False
        return not (self.skip_discussion_first and discussion)

    def to_json(self) -> dict[str, Any]:
        return {
            "trending": dict(self.trending),
            "ranking": dict(self.ranking),
            "kinds": list(self.kinds),
            "min_health": self.min_health,
            "sizes": list(self.sizes),
            "skip_discussion_first": self.skip_discussion_first,
        }


def _in_size(stars: int, size: str) -> bool:
    low, high = SIZES[size]
    return stars >= low and (high is None or stars < high)


def _choices(raw: Any, allowed: tuple[str, ...]) -> list[str]:
    if not isinstance(raw, list):
        return []
    chosen = {value for value in raw if isinstance(value, str)}
    # Every choice ticked is the same as none: no filter.
    kept = [value for value in allowed if value in chosen]
    return [] if len(kept) == len(allowed) else kept


def from_json(raw: Any) -> Prefs:
    """Read stored preferences. Anything unknown or out of range falls back to the default."""
    data = raw if isinstance(raw, Mapping) else {}
    health = data.get("min_health")
    return Prefs(
        trending=trending_weights(data.get("trending")),
        ranking=ranking_weights(data.get("ranking")),
        kinds=_choices(data.get("kinds"), ISSUE_KINDS),
        min_health=(
            max(0, min(100, int(health)))
            if isinstance(health, int | float) and not isinstance(health, bool)
            else 0
        ),
        sizes=_choices(data.get("sizes"), tuple(SIZES)),
        skip_discussion_first=data.get("skip_discussion_first") is True,
    )
