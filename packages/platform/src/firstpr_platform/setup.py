"""The one-time setup a user fills in before their first Start working.

Plain choices and checks, shared by the API (the /setup form) and the worker (the
branch it creates). Nothing here asks for a password or a token.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_platform.db import SetupSettings

SYSTEMS = {"windows": "Windows", "macos": "macOS", "linux": "Linux"}
CLONE_METHODS = {"https": "HTTPS", "ssh": "SSH", "gh": "GitHub CLI"}
EDITORS = {
    "vscode": "VS Code",
    "cursor": "Cursor",
    "jetbrains": "A JetBrains IDE",
    "vim": "Vim or Neovim",
    "sublime": "Sublime Text",
    "other": "Something else",
}
START_DEFAULTS = {"ask": "Ask each time", "codespace": "Codespace", "local": "My computer"}
DEFAULT_BRANCH = "firstpr/{number}-{title}"
PLACEHOLDERS = ("{number}", "{title}", "{login}")
DEFAULT_FOLDER = {
    "windows": "%USERPROFILE%\\projects",
    "macos": "~/projects",
    "linux": "~/projects",
}

MAX_NAME = 100
MAX_EMAIL = 254
MAX_FOLDER = 300
MAX_BRANCH = 100
_EMAIL = re.compile(r"^[^@\s<>,;\"]+@[^@\s<>,;\"]+\.[A-Za-z]{2,}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
# What git does not allow in a branch name (git check-ref-format), plus spaces.
_BAD_REF = re.compile(r"[\s~^:?*\[\\]|\.\.|@\{|//")
_WINDOWS_PATH = re.compile(r"^([A-Za-z]:[\\/]|%[A-Z_]+%|~|\\\\)")


@dataclass
class Setup:
    commit_name: str
    commit_email: str
    system: str
    clone_method: str
    projects_folder: str
    editor: str
    start_default: str
    branch_pattern: str


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].rstrip("-")


def branch_name(number: int, title: str, pattern: str = DEFAULT_BRANCH, login: str = "") -> str:
    """The branch for an issue, from the user's pattern. Empty parts leave no stray dashes."""
    name = pattern.replace("{number}", str(number)).replace("{login}", login.lower())
    name = name.replace("{title}", slug(title))
    name = re.sub(r"-{2,}", "-", name)
    name = re.sub(r"-+(/|$)", r"\1", name)
    name = re.sub(r"/-+", "/", name)
    return name.strip("/") or f"firstpr/{number}"


def _branch_problem(pattern: str) -> str | None:
    if not pattern:
        return "Enter a pattern, for example firstpr/{number}-{title}."
    if len(pattern) > MAX_BRANCH:
        return f"Keep it under {MAX_BRANCH} characters."
    if "{number}" not in pattern:
        return "Include {number}, so each issue gets its own branch."
    unknown = set(re.findall(r"\{[^}]*\}", pattern)) - set(PLACEHOLDERS)
    if unknown:
        return f"Unknown part {sorted(unknown)[0]}. Use {{number}}, {{title}} or {{login}}."
    sample = branch_name(123, "Fix the docs", pattern, "you")
    if (
        _BAD_REF.search(sample)
        or _CONTROL.search(sample)
        or sample.startswith(("-", "/", "."))
        or sample.endswith((".", ".lock", "/"))
        or "/." in sample
    ):
        return "Git does not allow that branch name. Use letters, numbers, - and /."
    return None


def _folder_problem(folder: str, system: str) -> str | None:
    if not folder:
        return "Enter the folder where you keep projects."
    if len(folder) > MAX_FOLDER or _CONTROL.search(folder):
        return "That folder name is too long or has characters a path cannot hold."
    if system == "windows":
        if not _WINDOWS_PATH.match(folder):
            return r"Use a full path, such as C:\Users\you\projects or %USERPROFILE%\projects."
    elif system in SYSTEMS:
        if not folder.startswith(("/", "~")):
            return "Use a full path, such as ~/projects or /home/you/projects."
    elif not (folder.startswith(("/", "~")) or _WINDOWS_PATH.match(folder)):
        return "Use a full path to the folder."
    return None


def validate(values: Setup) -> dict[str, str]:
    """Every field's problem, in words people understand. Empty when all are fine."""
    errors: dict[str, str] = {}
    name = values.commit_name.strip()
    if not name:
        errors["commit_name"] = "Enter the name to put on your commits."
    elif len(name) > MAX_NAME or _CONTROL.search(name) or "<" in name or ">" in name:
        errors["commit_name"] = "Use a plain name without < or >, under 100 characters."
    email = values.commit_email.strip()
    if not email:
        errors["commit_email"] = (
            "Enter the email for your commits. The GitHub no-reply one is best."
        )
    elif len(email) > MAX_EMAIL or not _EMAIL.match(email):
        errors["commit_email"] = "That does not look like an email address."
    if values.system not in SYSTEMS:
        errors["system"] = "Pick Windows, macOS or Linux."
    if values.clone_method not in CLONE_METHODS:
        errors["clone_method"] = "Pick HTTPS, SSH or GitHub CLI."
    if values.editor not in EDITORS:
        errors["editor"] = "Pick an editor from the list."
    if values.start_default not in START_DEFAULTS:
        errors["start_default"] = "Pick what Start working does."
    folder = _folder_problem(values.projects_folder.strip(), values.system)
    if folder:
        errors["projects_folder"] = folder
    branch = _branch_problem(values.branch_pattern.strip())
    if branch:
        errors["branch_pattern"] = branch
    return errors


def noreply_email(github_id: int, login: str) -> str:
    """GitHub's private commit address: commits count for the user, the real email stays hidden."""
    return f"{github_id}+{login}@users.noreply.github.com"


async def branch_pattern_for(db: AsyncSession, user_id: int) -> str:
    saved = await db.get(SetupSettings, user_id)
    return saved.branch_pattern if saved is not None else DEFAULT_BRANCH


@dataclass
class Right:
    key: str  # fork, branch, pull_request
    label: str
    ok: bool
    # What is missing and where to fix it, when not ok.
    detail: str


def access_rights(installation: dict[str, Any] | None) -> list[Right]:
    """What the GitHub App may do for the user, from its installation on their account.

    Forking needs Administration write and access to all repositories (a new fork is a
    new repository); a branch needs Contents write; a pull request needs Pull requests write.
    """
    perms = (installation or {}).get("permissions") or {}
    all_repos = (installation or {}).get("repository_selection") == "all"
    missing = "FirstPR is not installed on your account yet." if installation is None else ""

    def can(name: str) -> bool:
        return perms.get(name) == "write"

    fork_detail = missing or (
        "Allow Administration (write) in the app's settings."
        if not can("administration")
        else "Give the app access to all repositories, so it can see the fork it makes."
    )
    return [
        Right(
            "fork",
            "Fork a repository to your account",
            can("administration") and all_repos,
            "" if can("administration") and all_repos else fork_detail,
        ),
        Right(
            "branch",
            "Create branches in your fork",
            can("contents"),
            "" if can("contents") else missing or "Allow Contents (write) in the app's settings.",
        ),
        Right(
            "pull_request",
            "Open a pull request",
            can("pull_requests"),
            ""
            if can("pull_requests")
            else missing or "Allow Pull requests (write) in the app's settings.",
        ),
    ]
