"""What a refresh changed: one shared way to compare a list before and after.

Every button that refreshes data reports the same thing: what was added, what went away,
what changed, and how many there were before and after. Items are compared by a key
(for example "pallets/flask#12") and a fingerprint (anything that changes when the item
does, such as its status and last update).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

# Keys listed in an answer, per kind. The counts are always exact.
MAX_KEYS = 50


@dataclass(frozen=True)
class Diff:
    before: int
    after: int
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    added_count: int = 0
    removed_count: int = 0
    changed_count: int = 0

    @property
    def nothing(self) -> bool:
        return not (self.added_count or self.removed_count or self.changed_count)


def compare(before: Mapping[str, str], after: Mapping[str, str]) -> Diff:
    """Compare two snapshots, each a mapping of key to fingerprint."""
    added = sorted(after.keys() - before.keys())
    removed = sorted(before.keys() - after.keys())
    changed = sorted(k for k in after.keys() & before.keys() if after[k] != before[k])
    return Diff(
        before=len(before),
        after=len(after),
        added=added[:MAX_KEYS],
        removed=removed[:MAX_KEYS],
        changed=changed[:MAX_KEYS],
        added_count=len(added),
        removed_count=len(removed),
        changed_count=len(changed),
    )
