"""/setup: suggestions, field-by-field validation, saving, and the GitHub access check."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from conftest import FakeGitHub, csrf, sign_in

GOOD: dict[str, Any] = {
    "commit_name": "Muskan",
    "commit_email": "4242+MuskanScripts@users.noreply.github.com",
    "system": "windows",
    "clone_method": "gh",
    "projects_folder": r"C:\Users\muskan\projects",
    "editor": "vscode",
    "start_default": "codespace",
    "branch_pattern": "fix/{number}-{title}",
}


def test_setup_starts_with_suggestions_and_no_token_fields(client: TestClient) -> None:
    sign_in(client)
    body = client.get("/api/v1/me/setup").json()
    assert body["saved"] is False
    values = body["values"]
    assert values["commit_name"] == "Muskan"
    assert values["commit_email"] == "4242+MuskanScripts@users.noreply.github.com"
    assert values["branch_pattern"] == "firstpr/{number}-{title}"
    assert body["branch_example"] == "firstpr/123-fix-a-typo-in-the-readme"
    assert body["choices"]["systems"] == {"windows": "Windows", "macos": "macOS", "linux": "Linux"}
    # Never a password or a personal token.
    assert not any("token" in k or "password" in k for k in values)


def test_each_bad_field_comes_back_with_its_own_message(client: TestClient) -> None:
    sign_in(client)
    bad = {
        **GOOD,
        "commit_email": "nope",
        "system": "beos",
        "projects_folder": "projects",
        "branch_pattern": "fix {title}",
    }
    resp = client.put("/api/v1/me/setup", json=bad, headers=csrf(client))
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert detail["code"] == "invalid"
    assert set(detail["fields"]) == {"commit_email", "system", "projects_folder", "branch_pattern"}
    assert "{number}" in detail["fields"]["branch_pattern"]
    assert client.get("/api/v1/me/setup").json()["saved"] is False  # nothing stored


def test_a_good_setup_is_saved_and_can_be_changed(client: TestClient) -> None:
    sign_in(client)
    assert client.put("/api/v1/me/setup", json=GOOD).status_code == 403  # needs the CSRF token
    saved = client.put("/api/v1/me/setup", json=GOOD, headers=csrf(client)).json()
    assert saved["saved"] is True and saved["values"] == GOOD
    assert saved["branch_example"] == "fix/123-fix-a-typo-in-the-readme"
    changed = {**GOOD, "system": "linux", "projects_folder": "  ~/code  "}
    again = client.put("/api/v1/me/setup", json=changed, headers=csrf(client)).json()
    assert again["values"]["projects_folder"] == "~/code"  # trimmed
    assert client.get("/api/v1/me/setup").json()["values"]["system"] == "linux"


def test_access_check_lists_each_right_and_where_to_fix_it(
    client: TestClient, github: FakeGitHub
) -> None:
    sign_in(client)
    ok = client.post("/api/v1/me/setup/access", headers=csrf(client)).json()
    assert ok["ready"] is True and [r["key"] for r in ok["rights"]] == [
        "fork",
        "branch",
        "pull_request",
    ]
    assert ok["settings_url"] == "https://github.com/settings/installations/99"

    github.work.permissions = {"contents": "write"}
    some = client.post("/api/v1/me/setup/access", headers=csrf(client)).json()
    rights = {r["key"]: r for r in some["rights"]}
    assert some["ready"] is False and rights["branch"]["ok"] is True
    assert "Pull requests (write)" in rights["pull_request"]["detail"]

    github.work.installed = False
    missing = client.post("/api/v1/me/setup/access", headers=csrf(client)).json()
    assert missing["installed"] is False and not any(r["ok"] for r in missing["rights"])
    assert client.post("/api/v1/me/setup/access").status_code == 403
