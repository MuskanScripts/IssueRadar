"""Public pages: real numbers, the stack picker, Trending, previews, profiles,
the sitemap, the rate limit, and the analytics funnel."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from conftest import add_card, csrf, sign_in
from firstpr_api import public
from firstpr_platform.analytics import Analytics
from firstpr_platform.db import (
    CatalogueRepo,
    Profile,
    Reservation,
    TrackedPull,
    TrendingRank,
    TrendingRepo,
    User,
    Workspace,
)


def merged_pull(sync_db: OrmSession, uid: int, number: int, days_ago: int) -> None:
    when = datetime.now(UTC) - timedelta(days=days_ago)
    sync_db.add(
        Workspace(
            user_id=uid,
            repo_full_name="pallets/flask",
            number=number,
            issue_title="x",
            mode="local",
            status="pr_open",
            steps=[],
            pr_number=100 + number,
            pr_url="u",
            pr_state="merged",
        )
    )
    sync_db.add(
        TrackedPull(
            user_id=uid,
            repo_full_name="pallets/flask",
            number=100 + number,
            title=f"Fix {number}",
            url="https://github.com/pallets/flask/pull/1",
            state="closed",
            merged=True,
            draft=False,
            status="merged",
            needs_you="",
            reasons=[],
            days_quiet=0,
            timeline=[],
            closed_at=when,
        )
    )
    sync_db.commit()


def test_every_number_comes_from_the_database(client: TestClient, sync_db: OrmSession) -> None:
    for n in range(1, 4):
        add_card(sync_db, "pallets/flask", n)
    add_card(sync_db, "vitejs/vite", 9, availability="claimed")
    sign_in(client)
    uid = sync_db.scalar(select(User.id))
    assert uid is not None
    merged_pull(sync_db, uid, 1, days_ago=2)
    merged_pull(sync_db, uid, 2, days_ago=30)
    client.cookies.clear()
    stats = client.get("/api/v1/public/stats").json()
    assert stats == {
        "free_issues": 3,
        "repos": 2,
        "people": 1,
        "merged_this_week": 1,
        "merged_total": 2,
    }
    merged = client.get("/api/v1/public/trending", params={"tab": "merged"}).json()["merged"]
    assert [m["title"] for m in merged] == ["Fix 1"] and merged[0]["handle"] is None  # private


def test_stack_picker_shows_free_issues_in_that_stack(
    client: TestClient, sync_db: OrmSession
) -> None:
    for n in range(1, 6):
        add_card(sync_db, "pallets/flask", n)
    add_card(sync_db, "vitejs/vite", 7, language="TypeScript", languages=["typescript"])
    sign_in(client)
    held = sync_db.scalar(select(Reservation))
    assert held is None
    uid = sync_db.scalar(select(User.id))
    first_card = 1
    sync_db.add(
        Reservation(
            user_id=uid,
            card_id=first_card,
            status="active",
            day="2026-10-05",
            fit=0.5,
            expires_at=datetime.now(UTC) + timedelta(days=2),
        )
    )
    sync_db.commit()
    python = client.get("/api/v1/public/issues", params={"stack": "python"}).json()["items"]
    assert len(python) == 4 and all(i["language"] == "Python" for i in python)
    assert 1 not in [i["number"] for i in python]  # someone is working on it
    ts = client.get("/api/v1/public/issues", params={"stack": "typescript"}).json()["items"]
    assert [i["number"] for i in ts] == [7]
    assert client.get("/api/v1/public/issues", params={"stack": "cobol"}).status_code == 422


def test_trending_tabs_and_previews(client: TestClient, sync_db: OrmSession) -> None:
    add_card(sync_db, "pallets/flask", 1, tier="beginner")
    add_card(sync_db, "pallets/flask", 2, tier="pro")
    for tab in ("fresh", "beginner", "repos", "merged"):
        assert client.get("/api/v1/public/trending", params={"tab": tab}).status_code == 200
    beginner = client.get("/api/v1/public/trending", params={"tab": "beginner"}).json()
    assert [i["number"] for i in beginner["issues"]] == [1]
    repos = client.get("/api/v1/public/trending", params={"tab": "repos"}).json()["repos"]
    assert repos[0]["repo"] == "pallets/flask" and repos[0]["free_issues"] == 2
    assert [r["repo"] for r in repos] == ["pallets/flask"]
    preview = client.get("/api/v1/public/issues/pallets/flask/1").json()
    assert preview["checklist"] and preview["availability_label"] == "Free"
    assert client.get("/api/v1/public/issues/pallets/flask/99").status_code == 404


def test_profiles_are_public_only_when_switched_on(client: TestClient, sync_db: OrmSession) -> None:
    sign_in(client)
    client.put("/api/v1/me/profile", json={}, headers=csrf(client))
    uid = sync_db.scalar(select(User.id))
    assert uid is not None
    merged_pull(sync_db, uid, 1, days_ago=1)
    private = client.get("/api/v1/public/profiles/MuskanScripts")
    missing = client.get("/api/v1/public/profiles/nobody")
    assert private.status_code == missing.status_code == 404
    assert private.json() == missing.json()  # nothing tells the two apart
    client.put("/api/v1/me/profile/visibility", json={"public": True}, headers=csrf(client))
    body = client.get("/api/v1/public/profiles/muskanscripts").json()
    assert body["handle"] == "MuskanScripts" and body["merged"] == 1 and len(body["calendar"]) > 360
    assert "email" not in json.dumps(body)
    paths = [e["path"] for e in client.get("/api/v1/public/sitemap").json()["entries"]]
    assert "/u/MuskanScripts" in paths and "/" in paths
    assert sync_db.scalar(select(Profile.public)) is True


def test_responses_are_cached(client: TestClient, sync_db: OrmSession) -> None:
    add_card(sync_db, "pallets/flask", 1)
    assert client.get("/api/v1/public/stats").json()["free_issues"] == 1
    add_card(sync_db, "pallets/flask", 2)
    assert client.get("/api/v1/public/stats").json()["free_issues"] == 1  # 5-minute cache


def test_rate_limit_per_ip(client: TestClient, monkeypatch: Any) -> None:
    monkeypatch.setattr(public, "REQUESTS_PER_MINUTE", 3)
    codes = [client.get("/api/v1/public/stats").status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_the_funnel_links_the_visitor_to_the_user(client: TestClient) -> None:
    sent: list[dict[str, Any]] = []

    def posthog(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"status": 1})

    client.app.state.analytics = Analytics(  # type: ignore[attr-defined]
        "phc_test", transport=httpx.MockTransport(posthog)
    )
    event = {
        "event": "stack_picker_used",
        "anonymous_id": "anon-12345678",
        "properties": {"stack": "python"},
    }
    assert client.post("/api/v1/public/events", json=event).status_code == 204
    bad = client.post("/api/v1/public/events", json={**event, "event": "signed_in"})
    assert bad.status_code == 422  # only browser events from the browser
    client.cookies.set("firstpr_aid", "anon-12345678")
    sign_in(client)
    names = [(e["event"], e["distinct_id"]) for e in sent]
    assert names[0] == ("stack_picker_used", "anon-12345678")
    assert ("$identify", "user:1") in names and ("signed_in", "user:1") in names
    identify = next(e for e in sent if e["event"] == "$identify")
    assert identify["properties"]["$anon_distinct_id"] == "anon-12345678"


def test_trending_repos_are_one_global_ranking(client: TestClient, sync_db: OrmSession) -> None:
    now = datetime.now(UTC)
    for gid, name, lang, stars in [
        (1, "a/rust-thing", "Rust", 2400),
        (2, "b/py-lib", "Python", 900),
    ]:
        sync_db.add(
            TrendingRepo(
                github_id=gid,
                node_id=f"R_{gid}",
                full_name=name,
                language=lang,
                stars=stars,
                forks=10,
                open_issues=3,
                good_first_issues=4,
                help_wanted=1,
                commits_week=7,
                archived=False,
                fork=False,
                first_seen_at=now - timedelta(days=3),
                last_found_at=now,
                refreshed_at=now,
            )
        )
    for rank, (gid, gained, score, lang) in enumerate(
        [(1, 600, 0.9, ""), (2, 50, 0.3, "")], start=1
    ):
        sync_db.add(
            TrendingRank(
                window="week",
                language=lang,
                rank=rank,
                github_id=gid,
                stars_gained=gained,
                forks_gained=2,
                score=score,
                method="growth",
                since=now - timedelta(days=3),
                computed_at=now,
            )
        )
    sync_db.add(
        TrendingRank(
            window="week",
            language="Rust",
            rank=1,
            github_id=1,
            stars_gained=600,
            forks_gained=2,
            score=0.9,
            method="growth",
            since=now - timedelta(days=3),
            computed_at=now,
        )
    )
    sync_db.add(CatalogueRepo(full_name="b/py-lib", source="trending"))
    sync_db.commit()

    body = client.get("/api/v1/public/trending/repos?window=week").json()
    assert [(r["rank"], r["repo"], r["stars_gained"], r["score"]) for r in body["repos"]] == [
        (1, "a/rust-thing", 600, 90),
        (2, "b/py-lib", 50, 30),
    ]
    assert [r["in_catalogue"] for r in body["repos"]] == [False, True]
    assert body["tracked"] == 2 and body["languages"] == ["Rust"]
    rust = client.get("/api/v1/public/trending/repos?window=week&language=Rust").json()
    assert [r["repo"] for r in rust["repos"]] == ["a/rust-thing"]
    # Signed in or not, everyone reads the same rows.
    sign_in(client)
    again = client.get("/api/v1/public/trending/repos?window=week").json()
    assert again["repos"] == body["repos"]
    assert client.get("/api/v1/public/trending/repos?window=year").status_code == 422
    # No hourly run has reported yet: no change note.
    assert body["change"] is None


def test_trending_says_what_the_last_hourly_run_changed(client: TestClient) -> None:
    redis = client.app.state.redis  # type: ignore[attr-defined]
    stored = {"entered": 0, "left": 0, "moved": 0, "first_run": False}
    at = "2026-12-10T10:35:00+00:00"
    key = public.TRENDING_CHANGE_KEY
    portal = client.portal  # type: ignore[attr-defined]
    portal.call(redis.set, key + "day", json.dumps({**stored, "computed_at": at}))
    portal.call(redis.set, key + "week", json.dumps({**stored, "moved": 3, "computed_at": at}))
    day = client.get("/api/v1/public/trending/repos?window=day").json()["change"]
    assert day["nothing"] is True
    week = client.get("/api/v1/public/trending/repos?window=week").json()["change"]
    assert week["nothing"] is False and week["moved"] == 3


def test_trending_reorders_by_a_signed_in_users_own_weights(
    client: TestClient, sync_db: OrmSession
) -> None:
    now = datetime.now(UTC)
    for gid, name in [(1, "a/starry"), (2, "b/busy")]:
        sync_db.add(
            TrendingRepo(
                github_id=gid,
                node_id=f"R_{gid}",
                full_name=name,
                stars=1000,
                forks=10,
                first_seen_at=now,
                last_found_at=now,
                refreshed_at=now,
            )
        )
    # starry gained the most stars; busy has the most commits.
    for rank, (gid, stars, commits) in enumerate([(1, 1.0, 0.0), (2, 0.2, 1.0)], start=1):
        sync_db.add(
            TrendingRank(
                window="week",
                language="",
                rank=rank,
                github_id=gid,
                stars_gained=100 * (3 - rank),
                forks_gained=0,
                score=0.4 * stars + 0.25 * commits,
                stars_part=stars,
                commits_part=commits,
                method="growth",
                since=now - timedelta(days=3),
                computed_at=now,
            )
        )
    sync_db.commit()
    url = "/api/v1/public/trending/repos?window=week"
    # A visitor's weights are ignored: own weights come with signing in.
    visitor = client.get(url + "&stars=0&forks=0&commits=100&issues=0").json()
    assert visitor["custom"] is False and visitor["preview"] is True
    assert [r["repo"] for r in visitor["repos"]] == ["a/starry", "b/busy"]
    sign_in(client)

    plain = client.get(url).json()
    assert [r["repo"] for r in plain["repos"]] == ["a/starry", "b/busy"]
    assert plain["custom"] is False and plain["versus_default"] is None
    assert plain["weights"] == {"stars": 40, "forks": 15, "commits": 25, "good_issues": 20}

    mine = client.get(url + "&stars=0&forks=0&commits=100&issues=0").json()
    assert [(r["rank"], r["repo"], r["score"]) for r in mine["repos"]] == [
        (1, "b/busy", 100),
        (2, "a/starry", 0),
    ]
    assert mine["custom"] is True and mine["weights_applied"] is True
    assert mine["versus_default"] == {"moved": 2, "entered": 0}
    # Weights not given keep their default; all zero means the defaults.
    assert client.get(url + "&stars=40").json()["custom"] is False
    zero = client.get(url + "&stars=0&forks=0&commits=0&issues=0").json()
    assert zero["custom"] is False
    assert client.get(url + "&stars=101").status_code == 422


def test_trending_keeps_the_default_order_until_parts_are_stored(
    client: TestClient, sync_db: OrmSession
) -> None:
    now = datetime.now(UTC)
    sync_db.add(
        TrendingRepo(
            github_id=1,
            node_id="R_1",
            full_name="a/old-row",
            stars=10,
            forks=1,
            first_seen_at=now,
            last_found_at=now,
            refreshed_at=now,
        )
    )
    sync_db.add(
        TrendingRank(
            window="week",
            language="",
            rank=1,
            github_id=1,
            stars_gained=5,
            forks_gained=0,
            score=0.5,
            method="growth",
            since=now,
            computed_at=now,
        )
    )
    sync_db.commit()
    sign_in(client)
    body = client.get("/api/v1/public/trending/repos?window=week&commits=100").json()
    assert body["custom"] is True and body["weights_applied"] is False
    assert [(r["repo"], r["score"]) for r in body["repos"]] == [("a/old-row", 50)]


def test_visitors_see_the_top_ten_and_signing_in_shows_the_rest(
    client: TestClient, sync_db: OrmSession
) -> None:
    now = datetime.now(UTC)
    for gid in range(1, 13):
        sync_db.add(
            TrendingRepo(
                github_id=gid,
                node_id=f"R_{gid}",
                full_name=f"o/repo-{gid}",
                stars=1000,
                forks=10,
                first_seen_at=now,
                last_found_at=now,
                refreshed_at=now,
            )
        )
        sync_db.add(
            TrendingRank(
                window="week",
                language="",
                rank=gid,
                github_id=gid,
                stars_gained=100 - gid,
                forks_gained=0,
                score=1 - gid / 100,
                stars_part=1 - gid / 100,
                method="growth",
                since=now - timedelta(days=3),
                computed_at=now,
            )
        )
    for number in range(1, 15):
        add_card(sync_db, "pallets/flask", number)
    url = "/api/v1/public/trending/repos?window=week"

    visitor = client.get(url).json()
    assert visitor["preview"] is True and visitor["total"] == 12
    assert [r["rank"] for r in visitor["repos"]] == list(range(1, 11))
    issues = client.get("/api/v1/public/trending?tab=fresh").json()
    assert issues["preview"] is True and len(issues["issues"]) == 10 and issues["total"] == 14

    sign_in(client)
    member = client.get(url).json()
    assert member["preview"] is False and len(member["repos"]) == 12 and member["total"] == 12
    assert len(client.get("/api/v1/public/trending?tab=fresh").json()["issues"]) == 14


def test_trending_tags_repos_that_entered_in_the_last_run(
    client: TestClient, sync_db: OrmSession
) -> None:
    now = datetime.now(UTC)
    for gid, name in [(1, "a/old-favourite"), (2, "b/newcomer")]:
        sync_db.add(
            TrendingRepo(
                github_id=gid,
                node_id=f"R_{gid}",
                full_name=name,
                stars=1000,
                forks=10,
                first_seen_at=now,
                last_found_at=now,
                refreshed_at=now,
            )
        )
        sync_db.add(
            TrendingRank(
                window="day",
                language="",
                rank=gid,
                github_id=gid,
                stars_gained=100 // gid,
                forks_gained=0,
                score=1 / gid,
                method="growth",
                since=now - timedelta(hours=20),
                computed_at=now,
            )
        )
    sync_db.commit()
    stored = {
        "entered": 1,
        "left": 1,
        "moved": 0,
        "first_run": False,
        "before": 2,
        "after": 2,
        "entered_ids": [2],
        "computed_at": now.isoformat(),
    }
    portal = client.portal  # type: ignore[attr-defined]
    redis = client.app.state.redis  # type: ignore[attr-defined]
    portal.call(redis.set, public.TRENDING_CHANGE_KEY + "day", json.dumps(stored))

    body = client.get("/api/v1/public/trending/repos?window=day").json()
    assert [(r["repo"], r["new"]) for r in body["repos"]] == [
        ("a/old-favourite", False),
        ("b/newcomer", True),
    ]
    change = body["change"]
    assert (change["before"], change["after"], change["entered"], change["left"]) == (2, 2, 1, 1)
