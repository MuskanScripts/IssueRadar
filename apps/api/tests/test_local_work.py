"""Work on my computer: what the commands are built from, from the database only."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as OrmSession
from test_workspaces import REPO, run_worker, start

from conftest import FakeGitHub, add_card, csrf, sign_in

TOOLS = {
    "ecosystem": "python",
    "found": ["python"],
    "install": ['python -m pip install -e ".[dev]"'],
    "install_from": "pyproject.toml",
    "test": ["python -m pytest"],
    "test_from": "pyproject.toml",
    "before": ["Please open an issue before a large change."],
    "sign_off": True,
    "pre_commit": False,
    "contributing_url": "https://github.com/pallets/flask/blob/main/CONTRIBUTING.rst",
}


def started(client: TestClient, sync_db: OrmSession, github: FakeGitHub, **card: object) -> int:
    add_card(sync_db, REPO, 7, title="Docs: fix the broken link", **card)
    github.work.upstream(REPO)
    sign_in(client)
    assert client.put("/api/v1/me/profile", json={}, headers=csrf(client)).status_code == 200
    ws_id: int = start(client, mode="local").json()["id"]
    run_worker(sync_db, github, ws_id)
    return ws_id


def test_local_work_uses_the_setup_and_the_repo_tools(
    client: TestClient, sync_db: OrmSession, github: FakeGitHub
) -> None:
    ws_id = started(client, sync_db, github, repo_tooling=TOOLS)
    saved = {
        "commit_name": "Muskan",
        "commit_email": "4242+MuskanScripts@users.noreply.github.com",
        "system": "linux",
        "clone_method": "ssh",
        "projects_folder": "~/code",
        "editor": "vim",
        "start_default": "local",
        "branch_pattern": "firstpr/{number}-{title}",
    }
    assert client.put("/api/v1/me/setup", json=saved, headers=csrf(client)).status_code == 200
    writes = list(github.work.writes)
    body = client.get(f"/api/v1/workspaces/{ws_id}/local").json()
    assert body["upstream"] == REPO and body["fork"] == "MuskanScripts/flask"
    assert body["branch"] == "firstpr/7-docs-fix-the-broken-link"
    assert body["setup"] == {
        "saved": True,
        "system": "linux",
        "clone_method": "ssh",
        "projects_folder": "~/code",
        "editor": "vim",
        "commit_name": "Muskan",
        "commit_email": "4242+MuskanScripts@users.noreply.github.com",
    }
    assert body["tooling"]["install"] == ['python -m pip install -e ".[dev]"']
    assert body["tooling"]["sign_off"] is True
    assert body["before"] == ["Please open an issue before a large change."]
    assert body["before_from"] == "CONTRIBUTING"
    assert body["commits_pushed"] == 0
    assert github.work.writes == writes  # reading it changed nothing on GitHub


def test_without_setup_or_tools_it_falls_back(
    client: TestClient, sync_db: OrmSession, github: FakeGitHub
) -> None:
    ws_id = started(client, sync_db, github)
    body = client.get(f"/api/v1/workspaces/{ws_id}/local").json()
    assert body["setup"]["saved"] is False and body["setup"]["clone_method"] == "https"
    assert body["setup"]["commit_email"] == "4242+MuskanScripts@users.noreply.github.com"
    assert body["tooling"] is None
    assert body["before_from"] == "checklist" and body["before"]


def test_only_your_own_workspace(client: TestClient) -> None:
    sign_in(client)
    assert client.get("/api/v1/workspaces/999/local").status_code == 404
