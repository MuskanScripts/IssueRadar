"""Before-and-after for refreshes that finish in the background.

When someone presses Refresh or Check now, the API saves what they can see at that
moment. Once the worker has synced, the page asks what changed and gets a diff
(firstpr_platform.changes) between that snapshot and the stored data now.
"""

from __future__ import annotations

import json
from datetime import datetime

from pydantic import BaseModel
from redis.asyncio import Redis

from firstpr_platform import changes

PREFIX = "firstpr:snapshot:"
# Long enough for a slow sync to land; short enough not to pile up.
TTL_SECONDS = 6 * 3600


class DiffOut(BaseModel):
    before: int
    after: int
    # Keys such as "pallets/flask#12", at most changes.MAX_KEYS each; the counts are exact.
    added: list[str]
    removed: list[str]
    changed: list[str]
    added_count: int
    removed_count: int
    changed_count: int
    nothing: bool


def diff_out(diff: changes.Diff) -> DiffOut:
    return DiffOut(
        before=diff.before,
        after=diff.after,
        added=diff.added,
        removed=diff.removed,
        changed=diff.changed,
        added_count=diff.added_count,
        removed_count=diff.removed_count,
        changed_count=diff.changed_count,
        nothing=diff.nothing,
    )


def _key(name: str, user_id: int) -> str:
    return f"{PREFIX}{name}:{user_id}"


async def save(redis: Redis, name: str, user_id: int, at: datetime, items: dict[str, str]) -> None:
    body = json.dumps({"at": at.isoformat(), "items": items})
    await redis.set(_key(name, user_id), body, ex=TTL_SECONDS)


async def load(redis: Redis, name: str, user_id: int) -> tuple[datetime, dict[str, str]] | None:
    raw = await redis.get(_key(name, user_id))
    if not raw:
        return None
    stored = json.loads(raw)
    return datetime.fromisoformat(stored["at"]), dict(stored["items"])
