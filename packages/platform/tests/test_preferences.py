"""Each user's weights and filters, and the defaults everyone starts from."""

from __future__ import annotations

import math

from firstpr_platform import preferences as prefs


def test_trending_defaults_are_stars_40_forks_15_commits_25_good_issues_20() -> None:
    assert prefs.TRENDING_DEFAULTS == {"stars": 40, "forks": 15, "commits": 25, "good_issues": 20}
    assert sum(prefs.TRENDING_DEFAULTS.values()) == 100


def test_issue_ranking_defaults_are_the_engines() -> None:
    assert prefs.ranking_defaults() == {
        "tier_fit": 35,
        "repo_health": 25,
        "stack_fit": 20,
        "freshness": 10,
        "low_competition": 10,
    }


def test_each_weight_counts_for_its_share_of_the_total() -> None:
    share = prefs.shares({"stars": 8, "forks": 3, "commits": 5, "good_issues": 4})
    assert share == prefs.shares(prefs.TRENDING_DEFAULTS)
    assert math.isclose(sum(share.values()), 1.0)


def test_bad_or_missing_weights_fall_back_to_the_defaults() -> None:
    assert prefs.trending_weights(None) == prefs.TRENDING_DEFAULTS
    assert prefs.trending_weights({"stars": 0, "forks": 0, "commits": 0, "good_issues": 0}) == (
        prefs.TRENDING_DEFAULTS
    )
    mixed = prefs.trending_weights({"stars": 250, "forks": -3, "commits": "x", "other": 9})
    assert mixed == {"stars": 100, "forks": 0, "commits": 25, "good_issues": 20}


def test_any_user_weights_are_valid_engine_weights() -> None:
    weights = prefs.engine_weights(
        {"tier_fit": 7, "repo_health": 3, "stack_fit": 1, "freshness": 0, "low_competition": 1}
    )
    assert math.isclose(sum(weights.model_dump().values()), 1.0)
    assert math.isclose(weights.tier_fit, 7 / 12)


def test_stored_preferences_are_read_safely() -> None:
    stored = prefs.from_json(
        {
            "trending": {"stars": 70},
            "kinds": ["docs", "nonsense", "tests"],
            "min_health": 300,
            "sizes": ["small", "medium", "large"],
            "skip_discussion_first": "yes",
        }
    )
    assert stored.trending == {**prefs.TRENDING_DEFAULTS, "stars": 70}
    assert stored.ranking == prefs.ranking_defaults() and not stored.custom_ranking
    assert stored.kinds == ["docs", "tests"]
    assert stored.min_health == 100
    # Every size ticked is no filter at all.
    assert stored.sizes == []
    assert stored.skip_discussion_first is False
    assert prefs.from_json(stored.to_json()) == stored
    assert prefs.from_json("not a dict") == prefs.Prefs()


def test_filters_keep_only_what_the_user_wants() -> None:
    chosen = prefs.Prefs(
        kinds=["docs", "tests"], min_health=60, sizes=["small"], skip_discussion_first=True
    )

    def allows(**changes: object) -> bool:
        issue = {"issue_type": "docs", "health": 80, "stars": 500, "discussion": False}
        return chosen.allows(**{**issue, **changes})  # type: ignore[arg-type]

    assert allows()
    assert not allows(issue_type="feature")
    assert not allows(health=59)
    # Health not measured yet does not hide an issue.
    assert allows(health=None)
    assert not allows(stars=1_000)
    assert not allows(discussion=True)
    assert prefs.Prefs().allows(issue_type="ci", health=0, stars=10**6, discussion=True)
