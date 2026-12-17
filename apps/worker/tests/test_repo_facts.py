"""Issue cards carry the numbers behind repo health, for the issue page's Facts."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from conftest import make_card
from firstpr_platform.db import CatalogueRepo, IssueCard
from firstpr_worker import jobs
from firstpr_worker.catalogue import repo_facts
from issueradar.storage.models import Repo


def test_facts_come_from_the_last_health_check_with_the_push_date_of_now() -> None:
    repo = Repo(
        full_name="a/one",
        health={"score": 80, "facts": {"reply_median_days": 2.0, "reply_samples": 6}},
        pushed_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
    )
    assert repo_facts(repo) == {
        "reply_median_days": 2.0,
        "reply_samples": 6,
        "pushed_at": "2026-12-01T09:00:00+00:00",
    }
    # Not enriched yet: no numbers, and no push date either.
    assert repo_facts(Repo(full_name="b/two", health={}, pushed_at=None)) == {"pushed_at": None}


async def test_the_sync_stores_the_facts_on_each_card(
    ctx: dict[str, Any], sync_db: OrmSession
) -> None:
    sync_db.add(CatalogueRepo(full_name="a/one", source="pack"))
    sync_db.commit()
    facts = {"outside_prs_accepted": 3, "outside_prs_decided": 4}
    tools = {"ecosystem": "go", "install": ["go mod download"], "test": ["go test ./..."]}
    ctx["catalogue"].issues["a/one"] = [make_card("a/one", 1, repo_facts=facts, repo_tooling=tools)]
    await jobs.sync_catalogue(ctx)
    card = sync_db.scalars(select(IssueCard)).one()
    assert cast(dict[str, Any], card.repo_facts) == facts
    assert cast(dict[str, Any], card.repo_tooling) == tools
