"""GET /api/v1/search: stored data only, never GitHub."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as OrmSession

from conftest import FakeGitHub, add_card, csrf, sign_in


def test_search_finds_issues_and_repos_without_calling_github(
    client: TestClient, sync_db: OrmSession, github: FakeGitHub
) -> None:
    add_card(sync_db, "pallets/flask", 1, title="Document the config loader")
    add_card(sync_db, "pallets/flask", 2, title="Fix a typo")
    sync_db.commit()
    sign_in(client)
    calls = len(github.requests)

    resp = client.get("/api/v1/search", params={"q": "docum"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["searched"] is True and body["query"] == "docum"
    assert [(i["repo"], i["number"]) for i in body["issues"]] == [("pallets/flask", 1)]
    assert body["issues"][0]["availability_label"]
    assert body["repos"] == []

    repos = client.get("/api/v1/search", params={"q": "flask"}).json()["repos"]
    assert repos == [
        {
            "full_name": "pallets/flask",
            "description": "A repo",
            "language": "Python",
            "open_issues": 2,
        }
    ]
    assert len(github.requests) == calls  # nothing went to GitHub


def test_people_need_a_public_profile(client: TestClient) -> None:
    sign_in(client)
    me = client.get("/api/v1/me").json()["handle"]
    assert client.get("/api/v1/search", params={"q": me}).json()["people"] == []
    resp = client.put("/api/v1/me/profile/visibility", json={"public": True}, headers=csrf(client))
    assert resp.status_code == 200
    people = client.get("/api/v1/search", params={"q": me}).json()["people"]
    assert [p["handle"] for p in people] == [me]


def test_one_kind_with_a_bigger_limit(client: TestClient, sync_db: OrmSession) -> None:
    for n in range(1, 8):
        add_card(sync_db, "pallets/flask", n, title=f"Document part {n}")
    sync_db.commit()
    sign_in(client)
    top = client.get("/api/v1/search", params={"q": "document"}).json()
    assert len(top["issues"]) == 5
    every = client.get("/api/v1/search", params={"q": "document", "kind": "issues", "limit": 20})
    assert len(every.json()["issues"]) == 7
    assert every.json()["repos"] == [] and every.json()["people"] == []


def test_short_or_empty_queries_search_nothing(client: TestClient) -> None:
    sign_in(client)
    for q in ("", "a", "  !! "):
        body = client.get("/api/v1/search", params={"q": q}).json()
        assert body["searched"] is False
        assert body["issues"] == body["repos"] == body["people"] == []
    assert client.get("/api/v1/search", params={"limit": 0}).status_code == 422


def test_search_needs_sign_in(client: TestClient) -> None:
    assert client.get("/api/v1/search", params={"q": "flask"}).status_code == 401
