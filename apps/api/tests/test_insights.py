"""/radar and /insights from stored pull requests, workspaces and repo profiles."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from conftest import add_card, sign_in
from firstpr_api.insights import month_keys
from firstpr_platform.db import RepoProfile, TrackedPull, User


def me(db: OrmSession) -> int:
    user = db.scalar(select(User))
    assert user is not None
    return user.id


def pull(
    db: OrmSession, repo: str, number: int, title: str, opened: int, merged_after: float | None
) -> None:
    now = datetime.now(UTC)
    opened_at = now - timedelta(days=opened)
    db.add(
        TrackedPull(
            user_id=me(db),
            repo_full_name=repo,
            number=number,
            title=title,
            url=None,
            state="closed" if merged_after is not None else "open",
            merged=merged_after is not None,
            status="merged" if merged_after is not None else "waiting_for_review",
            needs_you="",
            opened_at=opened_at,
            closed_at=opened_at + timedelta(days=merged_after)
            if merged_after is not None
            else None,
        )
    )
    db.commit()


def test_radar_scores_skills_and_suggests_where_to_grow(
    client: TestClient, sync_db: OrmSession
) -> None:
    sign_in(client)
    sync_db.add(
        RepoProfile(full_name="pallets/flask", language="Python", stars=1, forks=1, archived=False)
    )
    sync_db.commit()
    pull(sync_db, "pallets/flask", 10, "Fix typo in the docs", opened=200, merged_after=2)
    pull(sync_db, "pallets/flask", 11, "Add support for async views", opened=5, merged_after=None)
    add_card(sync_db, "rust-lang/book", 3, language="Rust", languages=["rust"])

    body = client.get("/api/v1/me/radar").json()
    python = body["by_language"][0]
    assert (python["name"], python["score"], python["then"], python["pulls"]) == (
        "Python",
        25,
        20,
        2,
    )
    assert {a["name"] for a in body["by_kind"]} == {"Docs", "Features"}
    assert body["then_days"] == 90
    # The only free issue is Rust: Python is the weakest language with work, but has no issues.
    assert [g["issue"]["repo"] for g in body["grow"]] == ["rust-lang/book"]


def test_insights_count_months_merge_time_languages_and_replies(
    client: TestClient, sync_db: OrmSession
) -> None:
    sign_in(client)
    sync_db.add(
        RepoProfile(
            full_name="pallets/flask",
            language="Python",
            stars=1,
            forks=1,
            archived=False,
            facts={"reply_median_days": 1.5, "reply_samples": 8},
        )
    )
    sync_db.commit()
    add_card(sync_db, "vitejs/vite", 1, language="TypeScript")
    pull(sync_db, "pallets/flask", 1, "Fix docs", opened=10, merged_after=2)
    pull(sync_db, "pallets/flask", 2, "Fix bug", opened=8, merged_after=4)
    pull(sync_db, "vitejs/vite", 3, "Add test", opened=3, merged_after=None)

    body = client.get("/api/v1/me/insights").json()
    assert len(body["months"]) == 12
    assert sum(m["opened"] for m in body["months"]) == 3
    assert sum(m["merged"] for m in body["months"]) == 2
    assert (body["pulls"], body["merged"], body["merge_days_median"]) == (3, 2, 3.0)
    assert body["languages"] == [
        {"language": "Python", "repos": 1},
        {"language": "TypeScript", "repos": 1},
    ]
    replies = {r["repo"]: r for r in body["replies"]}
    assert replies["pallets/flask"]["median_days"] == 1.5
    assert replies["vitejs/vite"]["median_days"] is None  # not enough data


def test_month_keys_cross_the_year() -> None:
    keys = month_keys(datetime(2026, 2, 3, tzinfo=UTC), 4)
    assert keys == ["2025-11", "2025-12", "2026-01", "2026-02"]


def test_nothing_yet(client: TestClient) -> None:
    sign_in(client)
    body = client.get("/api/v1/me/insights").json()
    assert body["pulls"] == 0 and body["merge_days_median"] is None
    radar = client.get("/api/v1/me/radar").json()
    assert radar["by_language"] == [] and radar["pulls"] == 0
