"""The dashboard's Refresh button: a background sync and the counts of what changed."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from fake_github import FakeGitHub
from issueradar.api.app import create_app
from issueradar.api.refresh import Refresher, compare
from issueradar.config import Settings
from issueradar.engine.rules import load_rules
from issueradar.storage import Database
from issueradar.storage.models import Issue
from issueradar.sync.service import RepoOutcome, SyncReport
from scenario import REPO

T0 = datetime(2026, 12, 1, tzinfo=UTC)


def test_compare_counts_new_updated_and_closed() -> None:
    before = {("a/b", 1): T0, ("a/b", 2): T0, ("a/b", 3): T0}
    after = {("a/b", 1): T0, ("a/b", 2): T0 + timedelta(hours=1), ("a/b", 4): T0}
    counts = compare(before, after)
    assert (counts.new_issues, counts.updated_issues, counts.closed_issues) == (1, 1, 1)
    assert counts.open_issues == 3


async def test_refresh_reports_what_the_sync_changed(
    db: Database, settings: Settings, synced: FakeGitHub
) -> None:
    async def fake_sync() -> SyncReport:
        # Stands in for a real sync: GitHub closed one issue and updated another.
        with db.sessions() as session:
            issues = list(session.scalars(select(Issue).where(Issue.state == "open")))
            issues[0].state = "closed"
            issues[1].gh_updated_at = datetime.now(UTC)
            session.commit()
        return SyncReport(
            run_id=1,
            status="completed",
            resumed=False,
            outcomes=[RepoOutcome(full_name=REPO, status="synced")],
        )

    # In the dashboard it runs in its own thread, away from the server's event loop.
    status = await asyncio.to_thread(Refresher(db, fake_sync).run_now)
    assert status.state == "done" and status.message is None, status.message
    counts = status.counts
    assert (counts.repos_synced, counts.repos_failed) == (1, 0)
    assert (counts.new_issues, counts.updated_issues, counts.closed_issues) == (0, 1, 1)


def test_a_failing_sync_is_reported_not_raised(db: Database) -> None:
    async def broken() -> SyncReport:
        raise RuntimeError("GitHub is down")

    status = Refresher(db, broken).run_now()
    assert status.state == "failed" and status.message == "Refresh failed: GitHub is down"


def test_refresh_endpoint(db: Database, settings: Settings) -> None:
    calls = []

    async def fake_sync() -> SyncReport:
        calls.append(1)
        return SyncReport(run_id=1, status="interrupted", resumed=False)

    c = TestClient(create_app(db, settings, load_rules(), sync_runner=fake_sync))
    assert c.get("/api/meta").json()["can_refresh"] is True
    assert c.get("/api/refresh").json()["state"] == "idle"
    assert c.post("/api/refresh").status_code == 202
    for _ in range(100):  # the sync runs in a background thread
        state = c.get("/api/refresh").json()
        if state["state"] != "running":
            break
    assert state["state"] == "done" and calls == [1]
    assert "Stopped early" in state["message"]


def test_no_refresh_on_demo_data_or_without_a_token(db: Database, settings: Settings) -> None:
    async def fake_sync() -> SyncReport:
        raise AssertionError("must not run")

    demo = TestClient(create_app(db, settings, load_rules(), demo=True, sync_runner=fake_sync))
    assert demo.get("/api/meta").json()["can_refresh"] is False
    assert demo.post("/api/refresh").status_code == 409
    no_token = TestClient(create_app(db, settings, load_rules()))
    resp = no_token.post("/api/refresh")
    assert resp.status_code == 409 and "token" in resp.json()["detail"]
