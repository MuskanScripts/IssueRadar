"""The dashboard's Refresh button: run a sync in the background and count what changed.

The sync is the same one `firstpr sync` runs (read-only toward GitHub). Before and
after it, the open issues are compared, so the dashboard can say "12 new, 30
updated, 4 closed" instead of only "done". One refresh runs at a time.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select

from issueradar.storage.db import Database
from issueradar.storage.models import Issue, Repo
from issueradar.sync.service import SyncReport

SyncRunner = Callable[[], Coroutine[Any, Any, SyncReport]]
Snapshot = dict[tuple[str, int], datetime | None]


@dataclass
class RefreshCounts:
    repos_synced: int = 0
    repos_failed: int = 0
    new_issues: int = 0
    updated_issues: int = 0
    closed_issues: int = 0
    open_issues: int = 0


@dataclass
class RefreshStatus:
    state: Literal["idle", "running", "done", "failed"] = "idle"
    started_at: datetime | None = None
    finished_at: datetime | None = None
    counts: RefreshCounts = field(default_factory=RefreshCounts)
    message: str | None = None


def snapshot(db: Database) -> Snapshot:
    """Every open issue, with when GitHub last saw it change."""
    with db.sessions() as session:
        rows = session.execute(
            select(Repo.full_name, Issue.number, Issue.gh_updated_at)
            .join(Repo, Repo.id == Issue.repo_id)
            .where(Issue.state == "open")
        ).all()
    return {(repo.lower(), number): updated for repo, number, updated in rows}


def compare(before: Snapshot, after: Snapshot) -> RefreshCounts:
    return RefreshCounts(
        new_issues=len(after.keys() - before.keys()),
        closed_issues=len(before.keys() - after.keys()),
        updated_issues=sum(1 for k in after.keys() & before.keys() if after[k] != before[k]),
        open_issues=len(after),
    )


class Refresher:
    def __init__(self, db: Database, runner: SyncRunner | None) -> None:
        self._db = db
        self._runner = runner
        self._lock = threading.Lock()
        self.status = RefreshStatus()

    @property
    def available(self) -> bool:
        return self._runner is not None

    def start(self) -> bool:
        """Start a refresh in the background. False if one is already running."""
        with self._lock:
            if self.status.state == "running":
                return False
            self.status = RefreshStatus(state="running", started_at=datetime.now(UTC))
        threading.Thread(target=self._run, name="firstpr-refresh", daemon=True).start()
        return True

    def run_now(self) -> RefreshStatus:
        """Run a refresh in this thread (tests, and the start() thread)."""
        self._run()
        return self.status

    def _run(self) -> None:
        if self._runner is None:
            self._finish("failed", RefreshCounts(), "Refresh needs a GitHub token.")
            return
        try:
            before = snapshot(self._db)
            report = asyncio.run(self._runner())
            counts = compare(before, snapshot(self._db))
        except Exception as exc:  # shown in the dashboard; the next click tries again
            self._finish("failed", RefreshCounts(), f"Refresh failed: {exc}")
            return
        counts.repos_synced = sum(1 for o in report.outcomes if o.status != "failed")
        counts.repos_failed = sum(1 for o in report.outcomes if o.status == "failed")
        message = report.message
        if report.status != "completed" and not message:
            message = "Stopped early to save the GitHub budget. Refresh again later to finish."
        self._finish("done", counts, message)

    def _finish(
        self, state: Literal["done", "failed"], counts: RefreshCounts, message: str | None
    ) -> None:
        with self._lock:
            self.status = RefreshStatus(
                state=state,
                started_at=self.status.started_at,
                finished_at=datetime.now(UTC),
                counts=counts,
                message=message,
            )
