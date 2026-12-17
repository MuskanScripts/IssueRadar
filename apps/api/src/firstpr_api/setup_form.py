"""/setup, "Get ready to contribute": filled once before the first Start working.

It never asks for a password or a personal token. The GitHub access check reads the
app's installation with the user's own sign-in, and only when they click.
"""

from __future__ import annotations

from datetime import datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from firstpr_api.deps import current_user, get_db, get_settings, require_csrf
from firstpr_api.settings import Settings
from firstpr_api.workspaces import _github, _install_url
from firstpr_platform import setup
from firstpr_platform.db import SetupSettings, User, utcnow
from firstpr_platform.github_user import GitHubError
from firstpr_platform.workspaces import INSTALLATIONS_URL

router = APIRouter()


class SetupFields(BaseModel):
    # Plain strings with generous limits: setup.validate says what is wrong, per field.
    commit_name: str = Field(default="", max_length=1000)
    commit_email: str = Field(default="", max_length=1000)
    system: str = Field(default="", max_length=100)
    clone_method: str = Field(default="", max_length=100)
    projects_folder: str = Field(default="", max_length=1000)
    editor: str = Field(default="", max_length=100)
    start_default: str = Field(default="ask", max_length=100)
    branch_pattern: str = Field(default=setup.DEFAULT_BRANCH, max_length=1000)


class EmailChoice(BaseModel):
    email: str
    label: str


class Choices(BaseModel):
    systems: dict[str, str]
    clone_methods: dict[str, str]
    editors: dict[str, str]
    start_defaults: dict[str, str]
    default_folders: dict[str, str]
    emails: list[EmailChoice]


class SetupOut(BaseModel):
    # False until the user saved the form once; values are then suggestions.
    saved: bool
    values: SetupFields
    choices: Choices
    # An example branch from the saved pattern.
    branch_example: str
    updated_at: datetime | None


class RightOut(BaseModel):
    key: str
    label: str
    ok: bool
    detail: str


class AccessOut(BaseModel):
    installed: bool
    ready: bool
    rights: list[RightOut]
    # Where to change what the app may do, or install it.
    settings_url: str
    install_url: str | None
    checked_at: datetime


def _emails(user: User) -> list[EmailChoice]:
    out = [
        EmailChoice(
            email=setup.noreply_email(user.github.github_id, user.github.login),
            label="GitHub no-reply address (recommended: keeps your email private)",
        )
    ]
    if user.email:
        out.append(EmailChoice(email=user.email, label="Your email on GitHub (shown publicly)"))
    return out


def _out(user: User, saved: SetupSettings | None) -> SetupOut:
    if saved is not None:
        values = SetupFields(
            commit_name=saved.commit_name,
            commit_email=saved.commit_email,
            system=saved.system,
            clone_method=saved.clone_method,
            projects_folder=saved.projects_folder,
            editor=saved.editor,
            start_default=saved.start_default,
            branch_pattern=saved.branch_pattern,
        )
    else:
        values = SetupFields(
            commit_name=user.name or user.github.login,
            commit_email=_emails(user)[0].email,
            clone_method="https",
            editor="vscode",
        )
    return SetupOut(
        saved=saved is not None,
        values=values,
        choices=Choices(
            systems=setup.SYSTEMS,
            clone_methods=setup.CLONE_METHODS,
            editors=setup.EDITORS,
            start_defaults=setup.START_DEFAULTS,
            default_folders=setup.DEFAULT_FOLDER,
            emails=_emails(user),
        ),
        branch_example=setup.branch_name(
            123, "Fix a typo in the README", values.branch_pattern, user.github.login
        ),
        updated_at=saved.updated_at if saved else None,
    )


@router.get("/me/setup", response_model=SetupOut)
async def get_setup(
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> SetupOut:
    return _out(user, await db.get(SetupSettings, user.id))


@router.put("/me/setup", response_model=SetupOut, dependencies=[Depends(require_csrf)])
async def save_setup(
    body: SetupFields,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> SetupOut:
    """Save the form. Every field is checked; the problems come back by field name."""
    values = setup.Setup(**{k: v.strip() for k, v in body.model_dump().items()})
    errors = setup.validate(values)
    if errors:
        raise HTTPException(
            422,
            {
                "code": "invalid",
                "message": "Some fields need a fix before saving.",
                "fields": errors,
            },
        )
    row = await db.get(SetupSettings, user.id)
    if row is None:
        row = SetupSettings(user_id=user.id)
        db.add(row)
    for key, value in vars(values).items():
        setattr(row, key, value)
    row.updated_at = utcnow()
    await db.commit()
    return _out(user, row)


@router.post("/me/setup/access", response_model=AccessOut, dependencies=[Depends(require_csrf)])
async def check_access(
    request: Request,
    user: User = Depends(current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> AccessOut:
    """Whether FirstPR may fork, create branches and open a pull request for the user.

    Reads the app's installation on their account (one GitHub call). Nothing is changed.
    """
    async with await _github(request, db, user) as gh:
        try:
            found = await gh.installation(user.github.login)
        except GitHubError:
            found = None
        except httpx.HTTPError:
            raise HTTPException(502, "GitHub did not answer. Try again in a minute.") from None
    rights = setup.access_rights(found)
    return AccessOut(
        installed=found is not None,
        ready=all(r.ok for r in rights),
        rights=[RightOut(key=r.key, label=r.label, ok=r.ok, detail=r.detail) for r in rights],
        settings_url=str((found or {}).get("html_url") or INSTALLATIONS_URL),
        install_url=None if found else _install_url(settings, "/setup"),
        checked_at=utcnow(),
    )
