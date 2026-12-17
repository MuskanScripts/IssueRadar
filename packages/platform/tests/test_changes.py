"""The shared before/after comparison behind every "what changed" note."""

from __future__ import annotations

from firstpr_platform import changes


def test_added_removed_and_changed() -> None:
    before = {"a#1": "free|1", "a#2": "free|1", "a#3": "free|1"}
    after = {"a#1": "free|1", "a#2": "claimed|2", "a#4": "free|2"}
    diff = changes.compare(before, after)
    assert diff.added == ["a#4"]
    assert diff.removed == ["a#3"]
    assert diff.changed == ["a#2"]
    assert (diff.before, diff.after) == (3, 3)
    assert (diff.added_count, diff.removed_count, diff.changed_count) == (1, 1, 1)
    assert not diff.nothing


def test_nothing_changed() -> None:
    same = {"a#1": "x", "b#2": "y"}
    diff = changes.compare(same, dict(same))
    assert diff.nothing
    assert diff.added == diff.removed == diff.changed == []
    assert (diff.before, diff.after) == (2, 2)


def test_from_empty_and_to_empty() -> None:
    first = changes.compare({}, {"a#1": "x"})
    assert first.added == ["a#1"] and first.before == 0 and first.after == 1
    gone = changes.compare({"a#1": "x"}, {})
    assert gone.removed == ["a#1"] and gone.after == 0
    assert changes.compare({}, {}).nothing


def test_long_lists_are_cut_but_counts_stay_exact() -> None:
    after = {f"r#{i:03}": "x" for i in range(changes.MAX_KEYS + 25)}
    diff = changes.compare({}, after)
    assert len(diff.added) == changes.MAX_KEYS
    assert diff.added_count == changes.MAX_KEYS + 25
    assert diff.added == sorted(after)[: changes.MAX_KEYS]
