"""Saved views: Explore filters under a name, kept with the account."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from test_picks_and_explore import as_someone_else, switch_to

from conftest import FakeGitHub, csrf, sign_in

PYTHON_DOCS = {"level": ["beginner"], "kind": ["docs"], "language": ["Python"], "view": ["table"]}


def save(
    client: TestClient, name: str, query: dict[str, list[str]] | None = None
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/me/views",
        json={"name": name, "query": query or PYTHON_DOCS},
        headers=csrf(client),
    )
    assert resp.status_code == 201, resp.text
    body: dict[str, Any] = resp.json()
    return body


def test_a_saved_view_survives_signing_out(client: TestClient) -> None:
    sign_in(client)
    view = save(client, "  Python   docs ")
    assert view["name"] == "Python docs" and view["query"] == PYTHON_DOCS
    assert client.post("/api/v1/auth/logout", headers=csrf(client)).status_code in (200, 204)
    assert client.get("/api/v1/me/views").status_code == 401
    sign_in(client)
    views = client.get("/api/v1/me/views").json()
    assert [(v["name"], v["query"]) for v in views] == [("Python docs", PYTHON_DOCS)]


def test_views_list_in_the_order_they_were_saved_and_drop_empty_filters(
    client: TestClient,
) -> None:
    sign_in(client)
    save(client, "First")
    second = save(client, "Second", {"q": ["parser"], "level": []})
    assert second["query"] == {"q": ["parser"]}
    assert [v["name"] for v in client.get("/api/v1/me/views").json()] == ["First", "Second"]


def test_rename_and_delete_a_view(client: TestClient) -> None:
    sign_in(client)
    view = save(client, "Docs")
    other = save(client, "Tests")
    path = f"/api/v1/me/views/{view['id']}"
    renamed = client.patch(path, json={"name": "Python docs"}, headers=csrf(client))
    assert renamed.status_code == 200 and renamed.json()["name"] == "Python docs"
    # Names are unique per person, whatever the case.
    clash = client.patch(path, json={"name": "tests"}, headers=csrf(client))
    assert clash.status_code == 409 and "already have" in clash.json()["detail"]
    assert client.patch(path, json={"name": "   "}, headers=csrf(client)).status_code == 422
    assert client.delete(path, headers=csrf(client)).status_code == 204
    assert [v["id"] for v in client.get("/api/v1/me/views").json()] == [other["id"]]
    assert client.delete(path, headers=csrf(client)).status_code == 404


def test_views_refuse_unknown_filters_duplicates_and_too_many(client: TestClient) -> None:
    sign_in(client)
    bad = {"name": "Odd", "query": {"password": ["x"]}}
    assert client.post("/api/v1/me/views", json=bad, headers=csrf(client)).status_code == 422
    save(client, "Docs")
    dup = {"name": "DOCS", "query": PYTHON_DOCS}
    assert client.post("/api/v1/me/views", json=dup, headers=csrf(client)).status_code == 409
    for n in range(19):
        save(client, f"View {n}")
    full = client.post(
        "/api/v1/me/views", json={"name": "One more", "query": {}}, headers=csrf(client)
    )
    assert full.status_code == 409 and "20 views" in full.json()["detail"]
    # Changing views needs the CSRF header.
    assert client.post("/api/v1/me/views", json={"name": "X", "query": {}}).status_code == 403


def test_views_are_private_to_their_owner(client: TestClient, github: FakeGitHub) -> None:
    sign_in(client)
    view = save(client, "Mine")
    first = as_someone_else(client, github)
    assert client.get("/api/v1/me/views").json() == []
    path = f"/api/v1/me/views/{view['id']}"
    assert client.patch(path, json={"name": "Taken"}, headers=csrf(client)).status_code == 404
    assert client.delete(path, headers=csrf(client)).status_code == 404
    switch_to(client, first)
    assert [v["name"] for v in client.get("/api/v1/me/views").json()] == ["Mine"]
