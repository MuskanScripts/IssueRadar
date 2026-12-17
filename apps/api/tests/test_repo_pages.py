"""A repo's page: header, health parts (or not enough data), weekly commits, issues by fit."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as OrmSession

from conftest import add_card, csrf, sign_in
from firstpr_platform.db import RepoProfile


def profile(db: OrmSession, **values: object) -> None:
    fields: dict[str, object] = {
        "full_name": "pallets/flask",
        "description": "The Python micro framework",
        "html_url": "https://github.com/pallets/flask",
        "language": "Python",
        "stars": 68000,
        "forks": 16000,
        "archived": False,
        "health": 82,
        "health_parts": {
            "first_response": 0.9,
            "outside_merge_rate": 0.75,
            "recent_commit": 1.0,
            "pr_backlog": 0.6,
            "contributor_docs": None,
        },
        "health_reasons": ["Maintainers reply within a week"],
        "facts": {
            "reply_median_days": 1.5,
            "reply_samples": 8,
            "outside_prs_accepted": 3,
            "outside_prs_decided": 4,
        },
        "tooling": {"test": ["python -m pytest"], "test_from": "pyproject.toml"},
        "weekly_commits": [4, 0, 2, 7, 1, 3, 5, 0, 9, 2, 6, 3],
    }
    db.add(RepoProfile(**{**fields, **values}))
    db.commit()


def test_the_page_has_the_header_health_parts_commits_and_issues_by_fit(
    client: TestClient, sync_db: OrmSession
) -> None:
    add_card(sync_db, "pallets/flask", 1, tier="pro", time_bucket="a_week_or_more")
    add_card(sync_db, "pallets/flask", 2, tier="beginner", time_bucket="under_an_hour")
    add_card(sync_db, "pallets/flask", 3, availability="claimed")
    profile(sync_db)
    sign_in(client)
    client.put("/api/v1/me/profile", json={"level": "beginner"}, headers=csrf(client))

    page = client.get("/api/v1/repos/Pallets/Flask").json()
    assert page["full_name"] == "pallets/flask"
    assert (page["stars"], page["forks"], page["language"]) == (68000, 16000, "Python")
    assert page["in_catalogue"] is True and page["source_label"] == "Starter pack"
    parts = {p["key"]: p for p in page["parts"]}
    assert parts["first_response"]["value"] == 90
    assert parts["first_response"]["detail"] == "Median 1.5 days to a first reply (8 issues)"
    assert parts["outside_merge_rate"]["detail"] == "3 of 4 accepted"
    assert parts["contributor_docs"]["value"] is None  # not enough data
    assert page["enough_data"] is True
    assert page["tests"] == {
        "found": True,
        "commands": ["python -m pytest"],
        "source": "pyproject.toml",
    }
    assert len(page["weekly_commits"]) == 12
    # Only issues you could take, the best fit first.
    assert [i["number"] for i in page["issues"]] == [2, 1]
    assert page["open_issues"] == 2


def test_a_repo_with_no_profile_yet_says_there_is_not_enough_data(
    client: TestClient, sync_db: OrmSession
) -> None:
    add_card(sync_db, "pallets/click", 1, health=60)
    sign_in(client)
    page = client.get("/api/v1/repos/pallets/click").json()
    assert page["enough_data"] is False and page["weekly_commits"] is None
    assert page["health"] == 60 and page["forks"] is None
    assert page["followed_by_you"] is False


def test_unknown_repos_are_not_found(client: TestClient) -> None:
    sign_in(client)
    resp = client.get("/api/v1/repos/nobody/nothing")
    assert resp.status_code == 404
    assert "My Repositories" in resp.json()["detail"]


def test_the_catalogue_list_carries_descriptions(client: TestClient, sync_db: OrmSession) -> None:
    add_card(sync_db, "pallets/flask", 1)
    profile(sync_db)
    sign_in(client)
    repos = client.get("/api/v1/catalogue").json()["repos"]
    assert repos[0]["description"] == "The Python micro framework"
