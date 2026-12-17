"""The issue page: Facts and Estimates, Check now, and similar issues."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as OrmSession
from test_picks_and_explore import onboard

from conftest import FakeGitHub, add_card, csrf, sign_in
from firstpr_platform.db import TrackedPull, User

FACTS = {
    "reply_median_days": 1.5,
    "reply_samples": 12,
    "outside_prs_accepted": 7,
    "outside_prs_decided": 9,
    "pushed_at": "2026-12-10T08:00:00+00:00",
}


def merged_pull(sync_db: OrmSession, repo: str, number: int) -> None:
    user = sync_db.query(User).one()
    sync_db.add(
        TrackedPull(
            user_id=user.id,
            repo_full_name=repo,
            number=number,
            title="A fix",
            url=None,
            state="closed",
            merged=True,
            status="merged",
            needs_you="Nothing",
        )
    )
    sync_db.commit()


def test_facts_and_estimates_are_kept_apart(client: TestClient, sync_db: OrmSession) -> None:
    add_card(
        sync_db,
        "pallets/flask",
        1,
        labels=["good first issue", "docs"],
        paths=["docs/quickstart.rst"],
        repo_facts=FACTS,
    )
    add_card(sync_db, "pallets/click", 2)
    sign_in(client)
    onboard(client)
    merged_pull(sync_db, "pallets/click", 40)  # a Python repo
    merged_pull(sync_db, "vitejs/vite", 41)  # not one FirstPR knows as Python

    page = client.get("/api/v1/issues/pallets/flask/1").json()
    assert page["facts"] == {
        "labels": ["good first issue", "docs"],
        "reply_median_days": 1.5,
        "reply_samples": 12,
        "outside_prs_accepted": 7,
        "outside_prs_decided": 9,
        "pushed_at": "2026-12-10T08:00:00Z",
        "language": "Python",
        "your_level": "strong",
        "your_merged": 1,
    }
    estimates = page["estimates"]
    assert estimates["time_label"] and estimates["likely_files"] == ["docs/quickstart.rst"]
    assert estimates["fit"] == page["fit"] and set(estimates["fit_parts"]) >= {"tier_fit"}

    # A repo not enriched yet has no numbers: the page says they are not known.
    other = client.get("/api/v1/issues/pallets/click/2").json()["facts"]
    assert other["reply_median_days"] is None and other["outside_prs_decided"] is None


def test_check_now_asks_github_even_when_our_copy_is_new(
    client: TestClient, sync_db: OrmSession, github: FakeGitHub
) -> None:
    add_card(sync_db, "pallets/flask", 1, comments=0)
    github.issues["pallets/flask#1"] = {"state": "open", "assignees": [], "comments": 2}
    sign_in(client)
    onboard(client)
    assert client.get("/api/v1/issues/pallets/flask/1").json()["live"] is None  # copy is new

    calls = len(github.requests)
    checked = client.post("/api/v1/issues/pallets/flask/1/check", headers=csrf(client))
    assert checked.status_code == 200
    live = checked.json()["live"]
    assert live["comments"] == 2 and "2 new comments" in live["note"]
    assert len(github.requests) == calls + 1
    before = datetime.fromisoformat(live["checked_at"])
    assert datetime.now(UTC) - before < timedelta(minutes=1)

    # Pressed again straight away: the answer from a moment ago is reused.
    again = client.post("/api/v1/issues/pallets/flask/1/check", headers=csrf(client))
    assert again.json()["live"]["checked_at"] == live["checked_at"]
    assert len(github.requests) == calls + 1
    assert client.post("/api/v1/issues/pallets/flask/1/check").status_code == 403
    assert (
        client.post("/api/v1/issues/pallets/flask/9/check", headers=csrf(client)).status_code == 404
    )


def test_similar_issues_are_alike_and_open_to_take(client: TestClient, sync_db: OrmSession) -> None:
    add_card(sync_db, "pallets/flask", 1, issue_type="docs")
    add_card(sync_db, "pallets/flask", 2, issue_type="docs")  # same repo and kind
    add_card(sync_db, "pallets/click", 3, issue_type="docs")  # same language and kind
    add_card(sync_db, "pallets/click", 4, issue_type="bug", labels=[])  # only the language
    add_card(
        sync_db,
        "vitejs/vite",
        5,
        issue_type="feature",
        labels=[],
        language="TypeScript",
        languages=["typescript"],
    )  # nothing alike
    add_card(sync_db, "pallets/flask", 6, availability="claimed")  # taken
    sign_in(client)
    onboard(client)
    similar = client.get("/api/v1/issues/pallets/flask/1/similar").json()
    assert [(s["repo"], s["number"]) for s in similar] == [
        ("pallets/flask", 2),
        ("pallets/click", 3),
        ("pallets/click", 4),
    ]
