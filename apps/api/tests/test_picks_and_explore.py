"""Onboarding, today's pick, Show me another, Explore, the issue page and Refresh."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from conftest import FakeGitHub, FakeJobs, add_card, csrf, sign_in
from firstpr_platform.db import (
    FeatureInterest,
    HiddenIssue,
    IssueCard,
    RecommendationEvent,
    Reservation,
)

PYTHON_STRONG = {
    "level": "beginner",
    "skills": [{"kind": "languages", "name": "python", "level": "strong"}],
    "packs": [],
    "timezone": "Europe/Berlin",
}


def best(today: dict[str, Any]) -> dict[str, Any]:
    """The best-match slot of GET /me/today."""
    slot: dict[str, Any] = today["picks"][0]
    assert slot["slot"] == "best"
    return slot


def onboard(client: TestClient, profile: dict[str, object] | None = None) -> None:
    resp = client.put("/api/v1/me/profile", json=profile or PYTHON_STRONG, headers=csrf(client))
    assert resp.status_code == 200, resp.text


Saved = list[tuple[str, str, str, str]]


def as_someone_else(client: TestClient, github: FakeGitHub) -> Saved:
    """Sign a second person in on the same test client. Returns the first one's cookies."""
    # Plain values, not a cookie object: newer Starlette test clients use httpx2,
    # whose cookie store does not mix with httpx's.
    first = [(c.name, c.value or "", c.domain, c.path) for c in client.cookies.jar]
    client.cookies.clear()
    github.user = {"id": 777, "login": "friend", "name": "Friend", "email": None}
    sign_in(client)
    onboard(client)
    return first


def switch_to(client: TestClient, cookies: Saved) -> None:
    client.cookies.clear()
    for name, value, domain, path in cookies:
        client.cookies.set(name, value, domain=domain, path=path)


def test_options_list_levels_skills_and_packs(client: TestClient) -> None:
    body = client.get("/api/v1/onboarding/options").json()
    assert set(body["levels"]) == {"beginner", "intermediate", "pro"}
    assert "python" in body["skills"]["languages"] and "react" in body["skills"]["frameworks"]
    assert any(p["key"] == "python-tooling" for p in body["packs"])


def test_onboarding_saves_the_profile(client: TestClient) -> None:
    sign_in(client)
    assert client.get("/api/v1/me").json()["onboarded"] is False
    assert client.put("/api/v1/me/profile", json=PYTHON_STRONG).status_code == 403
    onboard(client, {**PYTHON_STRONG, "packs": ["python-tooling"]})
    assert client.get("/api/v1/me").json()["onboarded"] is True
    profile = client.get("/api/v1/me/profile").json()
    assert profile["skills"] == [{"kind": "languages", "name": "python", "level": "strong"}]
    assert profile["packs"] == ["python-tooling"] and profile["timezone"] == "Europe/Berlin"

    for bad in (
        {**PYTHON_STRONG, "skills": [{"kind": "languages", "name": "klingon", "level": "strong"}]},
        {**PYTHON_STRONG, "packs": ["no-such-pack"]},
        {**PYTHON_STRONG, "timezone": "Mars/Base"},
        {**PYTHON_STRONG, "level": "wizard"},
    ):
        assert client.put("/api/v1/me/profile", json=bad, headers=csrf(client)).status_code == 422


def test_skipping_onboarding_still_finishes_it(client: TestClient) -> None:
    sign_in(client)
    onboard(client, {})
    assert client.get("/api/v1/me").json()["onboarded"] is True
    assert client.get("/api/v1/me/profile").json()["level"] == "beginner"


def test_todays_pick_is_the_best_fit_and_stays_the_same(
    client: TestClient, sync_db: OrmSession
) -> None:
    add_card(sync_db, "pallets/flask", 1, tier="pro")
    add_card(sync_db, "vitejs/vite", 2, language="TypeScript", languages=["typescript"])
    add_card(sync_db, "pallets/flask", 3)
    add_card(sync_db, "pallets/flask", 4, availability="claimed")
    sign_in(client)
    onboard(client)

    today = best(client.get("/api/v1/me/today").json())
    pick = today["pick"]
    assert (pick["repo"], pick["number"]) == ("pallets/flask", 3)
    assert pick["held_by_you"] and pick["fit"] > 50
    assert any("python (strong)" in line for line in pick["why"])
    held_until = datetime.fromisoformat(today["held_until"])
    assert timedelta(hours=47) < held_until - datetime.now(UTC) <= timedelta(hours=48)
    assert today["swaps_left"] == 3

    again = best(client.get("/api/v1/me/today").json())
    assert again["pick"]["number"] == 3
    assert len(sync_db.scalars(select(Reservation)).all()) == 1  # nothing else fits a slot


def test_two_people_never_get_the_same_pick(
    client: TestClient, github: FakeGitHub, sync_db: OrmSession
) -> None:
    for number in range(1, 4):
        add_card(sync_db, "pallets/flask", number)
    sign_in(client)
    onboard(client)
    mine = best(client.get("/api/v1/me/today").json())["pick"]["number"]
    me = as_someone_else(client, github)
    theirs = best(client.get("/api/v1/me/today").json())["pick"]["number"]
    assert mine != theirs
    switch_to(client, me)
    # Explore hides an issue someone else holds, and shows yours as yours.
    listed = {i["number"]: i for i in client.get("/api/v1/issues").json()["items"]}
    assert theirs not in listed and listed[mine]["held_by_you"]
    page = client.get(f"/api/v1/issues/pallets/flask/{theirs}").json()
    assert page["why"] == ["Someone else is trying this issue for the next two days."]


def test_show_me_another_three_times_a_day(client: TestClient, sync_db: OrmSession) -> None:
    for number in range(1, 7):
        add_card(sync_db, "pallets/flask", number, comments=number)
    sign_in(client)
    onboard(client)
    seen = [best(client.get("/api/v1/me/today").json())["pick"]["number"]]
    for left in (2, 1, 0):
        resp = client.post("/api/v1/me/today/another", headers=csrf(client))
        assert resp.status_code == 200
        body = best(resp.json())
        assert body["swaps_left"] == left
        seen.append(body["pick"]["number"])
    assert len(set(seen)) == 4  # a swapped issue never comes back
    assert client.post("/api/v1/me/today/another", headers=csrf(client)).status_code == 429
    assert client.post("/api/v1/me/today/another").status_code == 403
    actions = [e.action for e in sync_db.scalars(select(RecommendationEvent))]
    assert actions.count("shown") == 4 and actions.count("swapped") == 3


def test_no_pick_before_the_first_sync(client: TestClient) -> None:
    sign_in(client)
    onboard(client)
    body = best(client.get("/api/v1/me/today").json())
    assert body["pick"] is None and "first sync" in body["empty_reason"]


def test_picks_come_from_the_chosen_packs(client: TestClient, sync_db: OrmSession) -> None:
    add_card(sync_db, "pallets/flask", 1, health=95)  # not in any pack
    add_card(sync_db, "pytest-dev/pytest", 2, health=40)
    sign_in(client)
    onboard(client, {**PYTHON_STRONG, "packs": ["python-tooling"]})
    assert best(client.get("/api/v1/me/today").json())["pick"]["repo"] == "pytest-dev/pytest"


def test_explore_filters_and_pages_without_repeats(client: TestClient, sync_db: OrmSession) -> None:
    now = datetime.now(UTC)
    for number in range(1, 26):
        add_card(
            sync_db,
            "pallets/flask" if number % 2 else "vitejs/vite",
            number,
            tier="beginner" if number <= 20 else "intermediate",
            language="Python" if number % 2 else "TypeScript",
            languages=["python"] if number % 2 else ["typescript"],
            frameworks=["react"] if number % 2 == 0 else [],
            updated_at=now - timedelta(days=number),
        )
    sign_in(client)
    onboard(client)

    seen: list[int] = []
    cursor = None
    while True:
        params = {"limit": 7, **({"cursor": cursor} if cursor else {})}
        body = client.get("/api/v1/issues", params=params).json()
        assert body["total"] == 25
        seen += [i["number"] for i in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert sorted(seen) == list(range(1, 26))
    fits = [i["fit"] for i in client.get("/api/v1/issues", params={"limit": 50}).json()["items"]]
    assert fits == sorted(fits, reverse=True)

    def numbers(**params: object) -> list[int]:
        resp = client.get("/api/v1/issues", params={"limit": 50, **params})
        return [i["number"] for i in resp.json()["items"]]

    assert set(numbers(level="intermediate")) == {21, 22, 23, 24, 25}
    assert all(n % 2 == 0 for n in numbers(skill="react"))
    assert all(n % 2 == 1 for n in numbers(language="python"))
    assert set(numbers(fresh=3)) == {1, 2}
    assert numbers(sort="newest")[:3] == [1, 2, 3]
    shuffled = numbers(sort="shuffle", seed="abc")
    assert shuffled == numbers(sort="shuffle", seed="abc")
    assert shuffled != numbers(sort="shuffle", seed="xyz")
    assert client.get("/api/v1/issues", params={"cursor": "nonsense"}).status_code == 422


def test_refresh_asks_github_once_and_reuses_a_check_from_just_now(
    client: TestClient, sync_db: OrmSession, jobs: FakeJobs
) -> None:
    add_card(sync_db, "pallets/flask", 1)
    sign_in(client)
    onboard(client)
    assert client.post("/api/v1/me/refresh").status_code == 403
    first = client.post("/api/v1/me/refresh", headers=csrf(client)).json()
    assert first["reused"] is False and first["requested_at"]
    assert [j[0] for j in jobs.queued] == ["sync_catalogue"]
    # Pressed again while the check runs: wait for the same one.
    again = client.post("/api/v1/me/refresh", headers=csrf(client)).json()
    assert again["requested_at"] == first["requested_at"] and again["reused"] is False
    assert len(jobs.queued) == 1
    assert client.get("/api/v1/me/refresh").json()["requested_at"]


def land_sync(sync_db: OrmSession) -> None:
    """The worker finished: every card was just refreshed."""
    for card in sync_db.scalars(select(IssueCard)):
        card.refreshed_at = datetime.now(UTC) + timedelta(seconds=1)
    sync_db.commit()


def test_refreshing_twice_in_a_row_says_nothing_changed_the_second_time(
    client: TestClient, sync_db: OrmSession, jobs: FakeJobs
) -> None:
    add_card(sync_db, "pallets/flask", 1)
    add_card(sync_db, "pallets/flask", 2)
    sign_in(client)
    onboard(client)
    first = client.post("/api/v1/me/refresh", headers=csrf(client)).json()
    add_card(sync_db, "pallets/flask", 3)  # the check found a new issue
    land_sync(sync_db)
    found = client.get("/api/v1/issues/changes", params={"since": first["requested_at"]}).json()
    assert found["diff"]["added"] == ["pallets/flask#3"]

    second = client.post("/api/v1/me/refresh", headers=csrf(client)).json()
    assert second["reused"] is True and len(jobs.queued) == 1  # GitHub was not asked again
    same = client.get("/api/v1/issues/changes", params={"since": second["requested_at"]}).json()
    assert same["diff"]["nothing"] is True
    assert (same["diff"]["before"], same["diff"]["after"]) == (3, 3)


def test_refresh_reuses_the_shared_check_when_it_is_not_due(
    client: TestClient, sync_db: OrmSession, jobs: FakeJobs, github: FakeGitHub
) -> None:
    add_card(sync_db, "pallets/flask", 1)
    sign_in(client)
    onboard(client)
    client.post("/api/v1/me/refresh", headers=csrf(client))
    land_sync(sync_db)
    # Someone else presses Refresh: the catalogue was checked moments ago.
    first = as_someone_else(client, github)
    other = client.post("/api/v1/me/refresh", headers=csrf(client)).json()
    assert other["reused"] is True and len(jobs.queued) == 1
    switch_to(client, first)


def test_changes_since_a_refresh(client: TestClient, sync_db: OrmSession) -> None:
    before = datetime.now(UTC) - timedelta(minutes=5)
    add_card(sync_db, "pallets/flask", 1, changed_at=before - timedelta(hours=1))
    add_card(sync_db, "pallets/flask", 2)
    add_card(sync_db, "pallets/flask", 3, availability="claimed")
    sign_in(client)
    onboard(client)
    body = client.get("/api/v1/issues/changes", params={"since": before.isoformat()}).json()
    assert (body["new_activity"], body["now_taken"]) == (1, 1)


def test_issue_page_explains_and_checks_github_when_stale(
    client: TestClient, sync_db: OrmSession, github: FakeGitHub
) -> None:
    add_card(sync_db, "pallets/flask", 1)
    add_card(sync_db, "pallets/flask", 2, refreshed_at=datetime.now(UTC) - timedelta(hours=1))
    github.issues["pallets/flask#2"] = {
        "state": "open",
        "assignees": [{"login": "someone"}],
        "comments": 0,
    }
    sign_in(client)
    onboard(client)

    fresh = client.get("/api/v1/issues/pallets/flask/1").json()
    assert fresh["checklist"] and fresh["availability_reasons"] and fresh["live"] is None
    stale = client.get("/api/v1/issues/Pallets/Flask/2").json()
    assert stale["live"]["note"] == "Assigned to @someone since our last sync."
    # GitHub is newer than our copy, so the page does not offer it as free.
    assert stale["availability"] == "claimed" and stale["fit"] is None
    calls = len(github.requests)
    client.get("/api/v1/issues/pallets/flask/2")
    assert len(github.requests) == calls  # cached for a while
    assert client.get("/api/v1/issues/pallets/flask/99").status_code == 404


def test_events_and_interest_are_recorded(client: TestClient, sync_db: OrmSession) -> None:
    add_card(sync_db, "pallets/flask", 1)
    sign_in(client)
    onboard(client)
    event = {"repo": "pallets/flask", "number": 1, "surface": "explore", "action": "github"}
    assert client.post("/api/v1/me/events", json=event, headers=csrf(client)).status_code == 204
    logged = sync_db.scalar(select(RecommendationEvent))
    assert logged is not None and logged.action == "github" and logged.fit is not None

    for _ in range(2):
        resp = client.post(
            "/api/v1/me/interest", json={"feature": "ai-mentor"}, headers=csrf(client)
        )
        assert resp.json() == ["ai-mentor"]
    assert len(sync_db.scalars(select(FeatureInterest)).all()) == 1
    bad = client.post("/api/v1/me/interest", json={"feature": "time-travel"}, headers=csrf(client))
    assert bad.status_code == 422


def test_the_sidebar_coming_soon_pages_can_be_asked_for(client: TestClient) -> None:
    sign_in(client)
    onboard(client)
    for feature in ("repositories", "radar", "daily-digest", "search"):
        resp = client.post("/api/v1/me/interest", json={"feature": feature}, headers=csrf(client))
        assert resp.status_code == 200, feature
    assert client.get("/api/v1/me/interest").json() == [
        "daily-digest",
        "radar",
        "repositories",
        "search",
    ]


PREFS = {
    "trending": {"stars": 10, "forks": 0, "commits": 80, "good_issues": 10},
    "ranking": {
        "tier_fit": 35,
        "repo_health": 25,
        "stack_fit": 20,
        "freshness": 10,
        "low_competition": 10,
    },
    "kinds": [],
    "min_health": 0,
    "sizes": [],
    "skip_discussion_first": False,
}


def test_preferences_start_at_the_defaults_and_are_saved(client: TestClient) -> None:
    assert client.get("/api/v1/me/preferences").status_code == 401
    sign_in(client)
    first = client.get("/api/v1/me/preferences").json()
    assert first["trending"] == {"stars": 40, "forks": 15, "commits": 25, "good_issues": 20}
    assert first["trending"] == first["defaults"]["trending"]
    assert first["ranking"] == first["defaults"]["ranking"]
    assert first["options"]["kinds"] == ["docs", "tests", "bug", "feature", "refactor", "ci"]
    assert client.put("/api/v1/me/preferences", json=PREFS).status_code == 403
    saved = client.put("/api/v1/me/preferences", json=PREFS, headers=csrf(client))
    assert saved.status_code == 200, saved.text
    assert client.get("/api/v1/me/preferences").json()["trending"]["commits"] == 80


def test_preferences_refuse_what_cannot_rank(client: TestClient) -> None:
    sign_in(client)
    zero = {**PREFS, "trending": {"stars": 0, "forks": 0, "commits": 0, "good_issues": 0}}
    for bad in [
        zero,
        {**PREFS, "kinds": ["poems"]},
        {**PREFS, "min_health": 101},
        {**PREFS, "trending": {**PREFS["trending"], "stars": 101}},  # type: ignore[dict-item]
    ]:
        assert (
            client.put("/api/v1/me/preferences", json=bad, headers=csrf(client)).status_code == 422
        )


def test_issue_preferences_filter_and_reorder_explore(
    client: TestClient, sync_db: OrmSession
) -> None:
    now = datetime.now(UTC)
    add_card(sync_db, "a/docs", 1, issue_type="docs", health=90, stars=500)
    add_card(sync_db, "b/big", 2, issue_type="bug", health=90, stars=50_000)
    add_card(sync_db, "c/talk", 3, issue_type="docs", health=90, stars=500, discussion_first=True)
    add_card(sync_db, "d/slow", 4, issue_type="docs", health=40, stars=500)
    # Old and busy, but in a very healthy repo.
    add_card(
        sync_db,
        "e/old",
        5,
        issue_type="tests",
        health=100,
        stars=500,
        comments=9,
        updated_at=now - timedelta(days=200),
    )
    sign_in(client)
    onboard(client)

    def numbers() -> list[int]:
        return [i["number"] for i in client.get("/api/v1/issues").json()["items"]]

    assert sorted(numbers()) == [1, 2, 3, 4, 5]
    picky = {
        **PREFS,
        "kinds": ["docs", "tests"],
        "min_health": 60,
        "sizes": ["small"],
        "skip_discussion_first": True,
    }
    client.put("/api/v1/me/preferences", json=picky, headers=csrf(client))
    assert numbers() == [1, 5]
    health_only = {
        **picky,
        "ranking": {
            "tier_fit": 0,
            "repo_health": 100,
            "stack_fit": 0,
            "freshness": 0,
            "low_competition": 0,
        },
    }
    client.put("/api/v1/me/preferences", json=health_only, headers=csrf(client))
    assert numbers() == [5, 1]


def test_the_theme_is_saved_per_user_and_system_clears_it(client: TestClient) -> None:
    # Works before onboarding too: the switch is in the top bar of every page.
    sign_in(client)
    assert client.get("/api/v1/me").json()["theme"] is None

    for theme in ("light", "dark"):
        resp = client.put("/api/v1/me/theme", json={"theme": theme}, headers=csrf(client))
        assert resp.status_code == 200
        assert resp.json() == {"theme": theme}
        assert client.get("/api/v1/me").json()["theme"] == theme

    resp = client.put("/api/v1/me/theme", json={"theme": "system"}, headers=csrf(client))
    assert resp.json() == {"theme": None}
    assert client.get("/api/v1/me").json()["theme"] is None

    bad = client.put("/api/v1/me/theme", json={"theme": "neon"}, headers=csrf(client))
    assert bad.status_code == 422
    no_csrf = client.put("/api/v1/me/theme", json={"theme": "dark"})
    assert no_csrf.status_code == 403


def test_refresh_diff_says_what_was_added_removed_and_changed(
    client: TestClient, sync_db: OrmSession
) -> None:
    old = datetime.now(UTC) - timedelta(hours=2)
    for n in (1, 2, 3):
        add_card(sync_db, "pallets/flask", n, changed_at=old)
    sign_in(client)
    onboard(client)
    pressed = client.post("/api/v1/me/refresh", headers=csrf(client)).json()["requested_at"]

    # The sync lands: #2 got new activity, #3 was claimed, #4 is new.
    later = datetime.now(UTC)
    two = sync_db.scalar(select(IssueCard).where(IssueCard.number == 2))
    three = sync_db.scalar(select(IssueCard).where(IssueCard.number == 3))
    assert two is not None and three is not None
    two.changed_at = later
    three.availability = "claimed"
    sync_db.commit()
    add_card(sync_db, "pallets/flask", 4)

    diff = client.get("/api/v1/issues/changes", params={"since": pressed}).json()["diff"]
    assert diff["added"] == ["pallets/flask#4"]
    assert diff["removed"] == ["pallets/flask#3"]
    assert diff["changed"] == ["pallets/flask#2"]
    assert (diff["before"], diff["after"]) == (3, 3)
    assert diff["nothing"] is False


def test_refresh_diff_when_nothing_changed(client: TestClient, sync_db: OrmSession) -> None:
    add_card(sync_db, "pallets/flask", 1)
    sign_in(client)
    onboard(client)
    pressed = client.post("/api/v1/me/refresh", headers=csrf(client)).json()["requested_at"]
    diff = client.get("/api/v1/issues/changes", params={"since": pressed}).json()["diff"]
    assert diff["nothing"] is True and (diff["before"], diff["after"]) == (1, 1)


# Explore filters: one card per row, each different in the field a filter looks at.
FILTER_CARDS = [
    # number, tier, time_bucket, issue_type, comments, health, discussion_first, title, labels
    (1, "beginner", "under_an_hour", "docs", 0, 90, False, "Fix a typo in the README", ["docs"]),
    (2, "beginner", "half_a_day", "tests", 2, 70, False, "Add tests for the CLI", ["testing"]),
    (3, "intermediate", "a_weekend", "bug", 5, 40, True, "Crash on empty config", ["bug"]),
    (4, "pro", "a_week_or_more", "feature", 9, 20, True, "Plugin system", ["enhancement"]),
    (5, "intermediate", "half_a_day", "refactor", 3, 60, False, "Split the parser module", []),
    (6, "beginner", "under_an_hour", "ci", 1, 85, False, "Cache pip in the CI workflow", ["ci"]),
]


def filtered(client: TestClient, **params: object) -> tuple[set[int], int]:
    body = client.get("/api/v1/issues", params={"limit": 50, **params}).json()
    return {i["number"] for i in body["items"]}, body["total"]


def explore_with_filter_cards(client: TestClient, sync_db: OrmSession) -> None:
    for number, tier, time, kind, comments, health, proposal, title, labels in FILTER_CARDS:
        add_card(
            sync_db,
            "pallets/flask" if number % 2 else "pallets/click",
            number,
            tier=tier,
            time_bucket=time,
            issue_type=kind,
            comments=comments,
            health=health,
            discussion_first=proposal,
            title=title,
            labels=labels,
        )
    sign_in(client)
    onboard(client)


def test_explore_filters_by_level_chips(client: TestClient, sync_db: OrmSession) -> None:
    explore_with_filter_cards(client, sync_db)
    assert filtered(client, level="pro") == ({4}, 1)
    assert filtered(client, level=["beginner", "pro"]) == ({1, 2, 4, 6}, 4)
    assert client.get("/api/v1/issues", params={"level": "wizard"}).status_code == 422


def test_explore_filters_by_time(client: TestClient, sync_db: OrmSession) -> None:
    explore_with_filter_cards(client, sync_db)
    assert filtered(client, time="under_an_hour") == ({1, 6}, 2)
    assert filtered(client, time=["a_weekend", "a_week_or_more"]) == ({3, 4}, 2)


def test_explore_filters_by_kind(client: TestClient, sync_db: OrmSession) -> None:
    explore_with_filter_cards(client, sync_db)
    assert filtered(client, kind="docs") == ({1}, 1)
    assert filtered(client, kind=["tests", "ci"]) == ({2, 6}, 2)
    assert client.get("/api/v1/issues", params={"kind": "chores"}).status_code == 422


def test_explore_searches_titles_repos_and_labels(client: TestClient, sync_db: OrmSession) -> None:
    explore_with_filter_cards(client, sync_db)
    assert filtered(client, q="readme") == ({1}, 1)  # title
    assert filtered(client, q="click") == ({2, 4, 6}, 3)  # repo name
    assert filtered(client, q="enhancement") == ({4}, 1)  # label
    assert filtered(client, q="CLICK tests") == ({2}, 1)  # every word, any case
    assert filtered(client, q="nothing like this") == (set(), 0)


def test_explore_filters_by_minimum_health(client: TestClient, sync_db: OrmSession) -> None:
    explore_with_filter_cards(client, sync_db)
    assert filtered(client, min_health=80) == ({1, 6}, 2)
    assert filtered(client, min_health=0)[1] == 6
    assert client.get("/api/v1/issues", params={"min_health": 101}).status_code == 422


def test_explore_less_competition_keeps_three_comments_or_fewer(
    client: TestClient, sync_db: OrmSession
) -> None:
    explore_with_filter_cards(client, sync_db)
    assert filtered(client, quiet=True) == ({1, 2, 5, 6}, 4)


def test_explore_can_hide_issues_that_need_a_proposal(
    client: TestClient, sync_db: OrmSession
) -> None:
    explore_with_filter_cards(client, sync_db)
    assert filtered(client, no_proposal=True) == ({1, 2, 5, 6}, 4)
    cards = client.get("/api/v1/issues", params={"limit": 50}).json()["items"]
    assert {c["number"] for c in cards if c["discussion_first"]} == {3, 4}


def test_explore_filters_or_within_a_group_and_across_groups(
    client: TestClient, sync_db: OrmSession
) -> None:
    explore_with_filter_cards(client, sync_db)
    # Beginner OR intermediate, AND half a day, AND healthy enough.
    both = filtered(client, level=["beginner", "intermediate"], time="half_a_day", min_health=65)
    assert both == ({2}, 1)
    # Every filter at once still narrows, never widens.
    assert filtered(client, level="beginner", kind="ci", quiet=True, q="pip") == ({6}, 1)
    assert filtered(client, level="pro", quiet=True) == (set(), 0)


# ------------------------------------------------------------ table sort, dismiss, snooze


def ordered(client: TestClient, **params: object) -> list[int]:
    body = client.get("/api/v1/issues", params={"limit": 50, **params}).json()
    return [i["number"] for i in body["items"]]


def test_explore_sorts_by_each_table_column_both_ways(
    client: TestClient, sync_db: OrmSession
) -> None:
    explore_with_filter_cards(client, sync_db)
    # Titles A to Z: Add, Cache, Crash, Fix, Plugin, Split.
    assert ordered(client, sort="title") == [2, 6, 3, 1, 4, 5]
    assert ordered(client, sort="title", order="desc") == [5, 4, 1, 3, 6, 2]
    # Repos: click before flask; ties go by when FirstPR first saw the issue.
    assert ordered(client, sort="repo") == [2, 4, 6, 1, 3, 5]
    # Level: easiest first, then flipped.
    levels = ordered(client, sort="level")
    assert levels[:3] == [1, 2, 6] and levels[-1] == 4
    assert ordered(client, sort="level", order="desc")[0] == 4
    # Time: shortest first.
    assert ordered(client, sort="time")[:2] == [1, 6] and ordered(client, sort="time")[-1] == 4
    # Health: healthiest first by default, flipped on the second click.
    assert ordered(client, sort="health") == [1, 6, 2, 5, 3, 4]
    assert ordered(client, sort="health", order="asc") == [4, 3, 5, 2, 6, 1]
    # Fit: best first, and the flip is its exact reverse.
    fits = ordered(client, sort="fit")
    assert ordered(client, sort="fit", order="asc") == fits[::-1]
    assert client.get("/api/v1/issues", params={"sort": "stars"}).status_code == 422


def test_explore_pages_a_flipped_sort_without_repeats(
    client: TestClient, sync_db: OrmSession
) -> None:
    explore_with_filter_cards(client, sync_db)
    for sort, order in [("title", "desc"), ("health", "desc"), ("level", "asc")]:
        seen: list[int] = []
        cursor = None
        while True:
            params = {
                "sort": sort,
                "order": order,
                "limit": 4,
                **({"cursor": cursor} if cursor else {}),
            }
            body = client.get("/api/v1/issues", params=params).json()
            seen += [i["number"] for i in body["items"]]
            cursor = body["next_cursor"]
            if cursor is None:
                break
        assert seen == ordered(client, sort=sort, order=order)
    # A cursor from one sort is refused by another, not a server error.
    first = client.get("/api/v1/issues", params={"sort": "title", "limit": 2}).json()
    mixed = {"sort": "health", "cursor": first["next_cursor"]}
    assert client.get("/api/v1/issues", params=mixed).status_code == 422


def hide(client: TestClient, number: int, action: str) -> dict[str, object]:
    resp = client.post(
        "/api/v1/me/hidden",
        json={"repo": "pallets/flask", "number": number, "action": action},
        headers=csrf(client),
    )
    assert resp.status_code == 200, resp.text
    body: dict[str, object] = resp.json()
    return body


def test_dismiss_hides_an_issue_from_explore_for_good_and_undo_brings_it_back(
    client: TestClient, sync_db: OrmSession
) -> None:
    explore_with_filter_cards(client, sync_db)
    assert hide(client, 1, "dismiss")["until"] is None
    assert filtered(client) == ({2, 3, 4, 5, 6}, 5)
    # Dismissing twice is fine.
    hide(client, 1, "dismiss")
    undo = client.delete("/api/v1/me/hidden/pallets/flask/1", headers=csrf(client))
    assert undo.status_code == 204
    assert filtered(client)[1] == 6


def test_snooze_hides_an_issue_for_a_week(client: TestClient, sync_db: OrmSession) -> None:
    explore_with_filter_cards(client, sync_db)
    until = datetime.fromisoformat(str(hide(client, 3, "snooze")["until"]))
    assert timedelta(days=6, hours=23) < until - datetime.now(UTC) <= timedelta(days=7)
    assert 3 not in filtered(client)[0]
    # A week later it is back.
    row = sync_db.scalar(select(HiddenIssue))
    assert row is not None
    row.until = datetime.now(UTC) - timedelta(minutes=1)
    sync_db.commit()
    assert 3 in filtered(client)[0]
    # A snoozed issue can then be dismissed instead.
    assert hide(client, 3, "dismiss")["until"] is None
    assert 3 not in filtered(client)[0]
    assert sync_db.scalar(select(func.count()).select_from(HiddenIssue)) == 1


def test_hidden_issues_never_become_the_daily_pick(client: TestClient, sync_db: OrmSession) -> None:
    add_card(sync_db, "pallets/flask", 1)
    sign_in(client)
    onboard(client)
    hide(client, 1, "snooze")
    today = best(client.get("/api/v1/me/today").json())
    assert today["pick"] is None


def test_hiding_is_per_person_and_needs_a_known_issue(
    client: TestClient, sync_db: OrmSession, github: FakeGitHub
) -> None:
    explore_with_filter_cards(client, sync_db)
    hide(client, 1, "dismiss")
    first = as_someone_else(client, github)
    assert 1 in filtered(client)[0]  # the other person still sees it
    switch_to(client, first)
    assert 1 not in filtered(client)[0]
    missing = {"repo": "pallets/flask", "number": 999, "action": "dismiss"}
    assert client.post("/api/v1/me/hidden", json=missing, headers=csrf(client)).status_code == 404
    bad = {"repo": "pallets/flask", "number": 1, "action": "forget"}
    assert client.post("/api/v1/me/hidden", json=bad, headers=csrf(client)).status_code == 422
    assert client.post("/api/v1/me/hidden", json={**missing, "number": 1}).status_code == 403


def test_the_radar_gets_up_to_300_issues_in_one_page_with_their_opened_date(
    client: TestClient, sync_db: OrmSession
) -> None:
    for number in range(1, 61):
        add_card(sync_db, "pallets/flask" if number % 2 else "pallets/click", number)
    sign_in(client)
    onboard(client)
    body = client.get("/api/v1/issues", params={"limit": 300, "level": "beginner"}).json()
    assert body["total"] == 60 and len(body["items"]) == 60
    assert body["next_cursor"] is None
    assert all(item["opened_at"] for item in body["items"])
    # The radar's filters are the list's: the same query without a limit gives the same total.
    assert client.get("/api/v1/issues", params={"level": "beginner"}).json()["total"] == 60
    assert client.get("/api/v1/issues", params={"limit": 301}).status_code == 422


def test_today_has_three_slots_and_each_swaps_on_its_own(
    client: TestClient, sync_db: OrmSession
) -> None:
    add_card(sync_db, "pallets/flask", 1)
    add_card(sync_db, "pallets/click", 2, health=90, time_bucket="under_an_hour", issue_type="docs")
    add_card(sync_db, "pallets/click", 3, health=90, time_bucket="under_an_hour", issue_type="docs")
    sign_in(client)
    onboard(client)
    today = client.get("/api/v1/me/today").json()
    slots = {p["slot"]: p for p in today["picks"]}
    assert [p["slot_label"] for p in today["picks"]] == ["Best match", "Quick win", "Stretch"]
    assert {slots["best"]["pick"]["repo"], slots["quick"]["pick"]["repo"]} == {
        "pallets/flask",
        "pallets/click",
    }
    assert slots["quick"]["pick"]["why"][0].startswith("Quick win")
    # Nothing is one level up, so the stretch slot says so instead of a poor fit.
    assert (
        slots["stretch"]["pick"] is None and "No stretch today" in slots["stretch"]["empty_reason"]
    )

    swap = client.post("/api/v1/me/today/another", json={"slot": "quick"}, headers=csrf(client))
    after = {p["slot"]: p for p in swap.json()["picks"]}
    assert after["quick"]["swaps_left"] == 2 and after["best"]["swaps_left"] == 3
    assert after["best"]["pick"]["number"] == slots["best"]["pick"]["number"]
    bad = client.post("/api/v1/me/today/another", json={"slot": "work"}, headers=csrf(client))
    assert bad.status_code == 422
