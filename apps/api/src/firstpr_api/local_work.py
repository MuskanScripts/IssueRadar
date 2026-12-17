"""What the "Work on my computer" commands are built from, for one workspace.

The page builds the commands itself (PowerShell or bash, by clone method) from this:
the user's setup, the fork and branch, and how the repo installs and tests, as the
last sync found it. Everything comes from the database: nothing here calls GitHub.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_api.deps import current_user, get_db
from firstpr_api.workspaces import _card_query, _mine
from firstpr_platform import setup
from firstpr_platform.db import SetupSettings, User

router = APIRouter()


class Tooling(BaseModel):
    ecosystem: str | None = None
    found: list[str] = []
    install: list[str] = []
    install_from: str | None = None
    test: list[str] = []
    test_from: str | None = None
    sign_off: bool = False
    pre_commit: bool = False
    contributing_url: str | None = None


class LocalSetup(BaseModel):
    # False when the user has not saved /setup: the values are then defaults.
    saved: bool
    system: str
    clone_method: str
    projects_folder: str
    editor: str
    commit_name: str
    commit_email: str


class LocalWork(BaseModel):
    upstream: str
    fork: str | None
    branch: str | None
    base_branch: str | None
    number: int
    setup: LocalSetup
    # None until a sync has looked at the repo's files.
    tooling: Tooling | None
    # From CONTRIBUTING; the issue's own checklist when the guide says nothing usable.
    before: list[str]
    before_from: str
    started_at: datetime
    pr_opened_at: datetime | None
    # Commits on the branch FirstPR has seen, as of the last check.
    commits_pushed: int
    default_folders: dict[str, str]


def _tooling(raw: dict[str, Any] | None) -> Tooling | None:
    if not raw:
        return None
    return Tooling.model_validate({k: v for k, v in raw.items() if k in Tooling.model_fields})


@router.get("/workspaces/{workspace_id}/local", response_model=LocalWork)
async def local_work(
    workspace_id: int,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> LocalWork:
    ws = await _mine(db, user, workspace_id)
    card = await db.scalar(_card_query(ws.repo_full_name, ws.number))
    saved = await db.get(SetupSettings, user.id)
    raw = (card.repo_tooling if card else None) or {}
    rules = [str(r) for r in raw.get("before") or []]
    checklist = list(card.checklist) if card else []
    return LocalWork(
        upstream=ws.repo_full_name,
        fork=ws.fork_full_name,
        branch=ws.branch,
        base_branch=ws.base_branch,
        number=ws.number,
        setup=LocalSetup(
            saved=saved is not None,
            system=saved.system if saved else "",
            clone_method=saved.clone_method if saved else "https",
            projects_folder=saved.projects_folder if saved else "",
            editor=saved.editor if saved else "",
            commit_name=saved.commit_name if saved else (user.name or user.github.login),
            commit_email=saved.commit_email
            if saved
            else setup.noreply_email(user.github.github_id, user.github.login),
        ),
        tooling=_tooling(raw),
        before=rules or checklist,
        before_from="CONTRIBUTING" if rules else "checklist",
        started_at=ws.created_at,
        pr_opened_at=ws.pr_opened_at,
        commits_pushed=len(ws.counted_commits or []),
        default_folders=setup.DEFAULT_FOLDER,
    )
