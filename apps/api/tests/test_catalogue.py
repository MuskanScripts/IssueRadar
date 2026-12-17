"""The Repositories page: the catalogue healthiest first, new repos, and the daily swap."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from conftest import add_card, sign_in
from firstpr_platform import promote
from firstpr_platform.db import CatalogueRepo, User, Watch


def trending(db: OrmSession, repo: str, health: int, days_ago: int) -> None:
    db.add(
        CatalogueRepo(
            full_name=repo,
            source="trending",
            added_at=datetime.now(UTC) - timedelta(days=days_ago),
        )
    )
    db.commit()
    add_card(db, repo, 1, health=health)


def test_repos_come_healthiest_first_with_new_and_leaving_marked(
    client: TestClient, sync_db: OrmSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(promote, "TRENDING_CAP", 4)
    sign_in(client)
    add_card(sync_db, "pallets/flask", 1, health=85)
    trending(sync_db, "t/low", 30, days_ago=10)
    trending(sync_db, "t/mid", 50, days_ago=10)
    trending(sync_db, "t/high", 95, days_ago=10)
    trending(sync_db, "t/fresh", 20, days_ago=1)
    me = sync_db.scalar(select(User))
    assert me is not None
    sync_db.add(Watch(user_id=me.id, repo_full_name="t/low"))
    sync_db.commit()

    body = client.get("/api/v1/catalogue").json()
    repos = {r["full_name"]: r for r in body["repos"]}
    assert [r["full_name"] for r in body["repos"]] == [
        "t/high",
        "pallets/flask",
        "t/mid",
        "t/low",
        "t/fresh",
    ]
    assert body["trending_count"] == 4 and body["swaps_per_day"] == 2
    assert repos["t/fresh"]["new"] is True and repos["t/mid"]["new"] is False
    # t/low is kept by this user and t/fresh is new, so the next two up are leaving.
    leaving = {name for name, r in repos.items() if r["leaving_next"]}
    assert leaving == {"t/mid", "t/high"}
    assert repos["t/low"]["kept_by_you"] is True and repos["t/low"]["keepers"] == 1
    assert repos["pallets/flask"]["rotates"] is False
    assert repos["pallets/flask"]["source_label"] == "Starter pack"


def test_nothing_leaves_while_there_is_room(client: TestClient, sync_db: OrmSession) -> None:
    sign_in(client)
    trending(sync_db, "t/low", 10, days_ago=30)
    body = client.get("/api/v1/catalogue").json()
    assert not any(r["leaving_next"] for r in body["repos"])


def test_explore_marks_issues_from_new_repos(client: TestClient, sync_db: OrmSession) -> None:
    sign_in(client)
    add_card(sync_db, "pallets/flask", 1)
    pack = sync_db.get(CatalogueRepo, "pallets/flask")
    assert pack is not None
    pack.added_at = datetime.now(UTC) - timedelta(days=60)
    sync_db.commit()
    trending(sync_db, "t/fresh", 90, days_ago=1)
    items = {i["repo"]: i for i in client.get("/api/v1/issues").json()["items"]}
    assert items["t/fresh"]["repo_new"] is True
    assert items["pallets/flask"]["repo_new"] is False  # in the catalogue for months


def test_the_catalogue_needs_a_sign_in(client: TestClient) -> None:
    assert client.get("/api/v1/catalogue").status_code == 401
