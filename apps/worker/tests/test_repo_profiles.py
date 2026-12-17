"""Repo pages: the worker saves each repo's header, health parts and weekly commits."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session as OrmSession

from conftest import make_card
from firstpr_platform.db import CatalogueRepo, RepoProfile
from firstpr_worker import jobs
from firstpr_worker.catalogue import repo_profile
from issueradar.storage.models import Repo


def test_a_profile_comes_from_the_engine_copy() -> None:
    repo = Repo(
        full_name="a/one",
        description="A tool",
        language="Python",
        stars=120,
        forks=30,
        archived=False,
        disabled=False,
        health={
            "score": 71,
            "parts": {"first_response": 0.8, "outside_merge_rate": None},
            "reasons": ["Replies in 2 days"],
            "weekly_commits": [3, 0, 5],
        },
    )
    profile = repo_profile(repo)
    assert profile["health"] == 71 and profile["forks"] == 30
    assert profile["health_parts"] == {"first_response": 0.8, "outside_merge_rate": None}
    assert profile["weekly_commits"] == [3, 0, 5]
    assert repo_profile(Repo(full_name="b/two", health={}))["weekly_commits"] is None


async def test_the_sync_saves_profiles(ctx: dict[str, Any], sync_db: OrmSession) -> None:
    sync_db.add(CatalogueRepo(full_name="a/one", source="pack"))
    sync_db.commit()
    ctx["catalogue"].issues["a/one"] = [make_card("a/one", 1)]
    ctx["catalogue"].repo_profiles["a/one"] = {
        "full_name": "a/one",
        "description": "A tool",
        "html_url": "https://github.com/a/one",
        "language": "Python",
        "stars": 120,
        "forks": 30,
        "archived": False,
        "health": 71,
        "health_parts": {"first_response": 0.8},
        "health_reasons": [],
        "facts": {},
        "tooling": {},
        "weekly_commits": [1] * 12,
        "health_computed_at": None,
    }
    await jobs.sync_catalogue(ctx)
    saved = sync_db.get(RepoProfile, "a/one")
    assert saved is not None and (saved.forks, saved.weekly_commits) == (30, [1] * 12)
