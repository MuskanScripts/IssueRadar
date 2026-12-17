"""The one-time setup: every field is checked, and branch names follow the pattern."""

from __future__ import annotations

from dataclasses import replace

from firstpr_platform import setup

GOOD = setup.Setup(
    commit_name="Muskan",
    commit_email="1234+muskan@users.noreply.github.com",
    system="windows",
    clone_method="https",
    projects_folder=r"C:\Users\muskan\projects",
    editor="vscode",
    start_default="ask",
    branch_pattern=setup.DEFAULT_BRANCH,
)


def test_a_good_setup_has_no_errors() -> None:
    assert setup.validate(GOOD) == {}
    assert setup.validate(replace(GOOD, projects_folder="%USERPROFILE%\\projects")) == {}
    assert setup.validate(replace(GOOD, system="linux", projects_folder="~/code")) == {}


def test_each_field_says_what_is_wrong() -> None:
    bad = setup.Setup(
        commit_name="",
        commit_email="not-an-email",
        system="beos",
        clone_method="ftp",
        projects_folder="projects",
        editor="notepad",
        start_default="later",
        branch_pattern="my-branch",
    )
    errors = setup.validate(bad)
    assert set(errors) == {
        "commit_name",
        "commit_email",
        "system",
        "clone_method",
        "projects_folder",
        "editor",
        "start_default",
        "branch_pattern",
    }
    assert "{number}" in errors["branch_pattern"]


def test_folders_must_be_full_paths_for_the_system() -> None:
    assert setup.validate(replace(GOOD, projects_folder="~/projects")) == {}  # fine on Windows
    assert (
        "full path" in setup.validate(replace(GOOD, projects_folder="projects"))["projects_folder"]
    )
    mac = replace(GOOD, system="macos", projects_folder=r"C:\code")
    assert "~/projects" in setup.validate(mac)["projects_folder"]


def test_branch_patterns_must_make_a_name_git_accepts() -> None:
    def problem(pattern: str) -> str | None:
        return setup.validate(replace(GOOD, branch_pattern=pattern)).get("branch_pattern")

    assert problem("fix/{number}") is None
    assert problem("{login}/{number}-{title}") is None
    assert problem("fix {number}") is not None  # a space
    assert problem("fix..{number}") is not None
    assert problem("fix/{number}.lock") is not None
    assert problem("fix/{id}") is not None and "{id}" in (problem("fix/{number}-{id}") or "")


def test_branch_names_follow_the_pattern() -> None:
    title = "Add NO_COLOR support (CLI)"
    assert setup.branch_name(7, title) == "firstpr/7-add-no-color-support-cli"
    assert setup.branch_name(7, "!!!") == "firstpr/7"
    assert setup.branch_name(7, title, "{login}/{number}", "Muskan") == "muskan/7"
    assert setup.branch_name(7, "!!!", "fix/{title}-{number}") == "fix/7"
    assert setup.noreply_email(42, "muskan") == "42+muskan@users.noreply.github.com"


def test_access_says_which_right_is_missing() -> None:
    full = {
        "permissions": {"administration": "write", "contents": "write", "pull_requests": "write"},
        "repository_selection": "all",
    }
    assert all(r.ok for r in setup.access_rights(full))
    some = {**full, "repository_selection": "selected", "permissions": {"contents": "read"}}
    rights = {r.key: r for r in setup.access_rights(some)}
    assert not rights["fork"].ok and "Administration" in rights["fork"].detail
    assert not rights["branch"].ok and "Contents (write)" in rights["branch"].detail
    assert not rights["pull_request"].ok
    only_selected = {**full, "repository_selection": "selected"}
    fork = setup.access_rights(only_selected)[0]
    assert not fork.ok and "all repositories" in fork.detail
    assert all("not installed" in r.detail for r in setup.access_rights(None))
