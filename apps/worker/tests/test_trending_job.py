"""The hourly Trending job against a fake GitHub: search once a day, GraphQL every hour."""

from __future__ import annotations

import json
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from firstpr_platform.db import CatalogueRepo, TrendingRank, TrendingRepo
from firstpr_worker import jobs
from issueradar.config import load_settings
from issueradar.github import GitHubClient

REPOS = [(101, "rising/new-thing", "Rust", 2400), (102, "steady/framework", "Python", 9000)]


class FakeGitHub:
    def __init__(self) -> None:
        self.searches = 0
        self.graphql = 0
        self.writes = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.method != "GET" and not request.url.path.endswith("/graphql"):
            self.writes += 1
            return httpx.Response(405)
        if request.url.path == "/search/repositories":
            self.searches += 1
            items = [
                {
                    "id": gid,
                    "node_id": f"R_{gid}",
                    "full_name": name,
                    "description": None,
                    "language": lang,
                    "stargazers_count": stars,
                    "forks_count": 3,
                    "open_issues_count": 4,
                    "html_url": f"https://github.com/{name}",
                    "owner": {"avatar_url": None},
                    "archived": False,
                    "fork": False,
                    "created_at": "2026-12-05T00:00:00Z" if gid == 101 else "2015-01-01T00:00:00Z",
                    "pushed_at": "2026-12-09T00:00:00Z",
                }
                for gid, name, lang, stars in REPOS
            ]
            # Only the first search returns repos; the rest find nothing new.
            return httpx.Response(200, json={"items": items if self.searches == 1 else []})
        if request.url.path == "/graphql":
            self.graphql += 1
            ids = json.loads(request.content)["variables"]["ids"]
            by_id = {f"R_{gid}": (gid, name, lang, stars) for gid, name, lang, stars in REPOS}
            nodes = []
            for node_id in ids:
                gid, name, lang, stars = by_id[node_id]
                nodes.append(
                    {
                        "databaseId": gid,
                        "id": node_id,
                        "nameWithOwner": name,
                        "description": None,
                        "url": f"https://github.com/{name}",
                        "stargazerCount": stars,
                        "forkCount": 3,
                        "isArchived": False,
                        "isFork": False,
                        "createdAt": "2026-12-05T00:00:00Z"
                        if gid == 101
                        else "2015-01-01T00:00:00Z",
                        "pushedAt": "2026-12-09T00:00:00Z",
                        "primaryLanguage": {"name": lang},
                        "owner": {"avatarUrl": None},
                        "openIssues": {"totalCount": 4},
                        "goodFirst": {"totalCount": 5},
                        "helpWanted": {"totalCount": 0},
                        "defaultBranchRef": {"target": {"history": {"totalCount": 9}}},
                    }
                )
            body = {"data": {"nodes": nodes, "rateLimit": {"cost": 1, "remaining": 4999}}}
            return httpx.Response(200, json=body)
        return httpx.Response(404, json={"message": "Not Found"})


def with_fake(ctx: dict[str, Any]) -> FakeGitHub:
    fake = FakeGitHub()
    settings = load_settings(None).github
    transport = httpx.MockTransport(fake.handler)

    async def no_sleep(_: float) -> None:
        return None

    ctx["trending_client"] = lambda token: GitHubClient(
        settings, token, transport=transport, sleep=no_sleep
    )
    return fake


async def test_the_job_finds_refreshes_and_ranks_without_writing(
    ctx: dict[str, Any], sync_db: OrmSession
) -> None:
    fake = with_fake(ctx)
    result = await jobs.refresh_trending(ctx)
    assert result.startswith("searched 2 (2 new), refreshed 2")
    assert fake.writes == 0
    assert fake.searches > 1  # every daily search ran
    assert fake.graphql == 1  # 2 repos fit in one query
    assert sync_db.scalar(select(func.count()).select_from(TrendingRepo)) == 2
    # The repo created this week counts all its stars; the old one has no history yet.
    week = sync_db.scalars(
        select(TrendingRank).where(TrendingRank.window == "week", TrendingRank.language == "")
    ).all()
    assert [(r.github_id, r.stars_gained, r.method) for r in week] == [(101, 2400, "new")]
    # It has 5 good first issues, so it joins the catalogue for Explore and picks.
    assert (
        sync_db.scalar(
            select(CatalogueRepo.source).where(CatalogueRepo.full_name == "rising/new-thing")
        )
        == "trending"
    )

    # The next hour: no new searches, just the refresh.
    searches = fake.searches
    await jobs.refresh_trending(ctx)
    assert fake.searches == searches
    assert fake.graphql == 2


async def test_without_the_github_app_nothing_runs(ctx: dict[str, Any]) -> None:
    ctx["app_tokens"] = None
    assert await jobs.refresh_trending(ctx) == "skipped: the GitHub App is not set up"


async def test_a_first_run_is_queued_when_nothing_was_found_yet(ctx: dict[str, Any]) -> None:
    assert await jobs.trending_if_empty(ctx) is True
    assert ctx["redis"].queued[-1][0] == "refresh_trending"
