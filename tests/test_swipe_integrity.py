"""Regression tests for swipe integrity in LifecycleMixin and LedgerMixin.

1. on_swipe / on_swipe_delete must not null out messages.content_hash when the
   selected swipe has no message_revisions row (COALESCE keeps the old hash).
2. Content deduplication in LedgerMixin._stage must be scoped to the same
   swipe_uid, otherwise an identical fact generated under a different swipe is
   skipped and disappears from canon when the user switches to that swipe.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter import Adapter
from helpers import make_load_tests

REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [],
    "fields": {"item.owner": "mutable"},
}


def new_adapter():
    handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    handle.close()
    adapter = Adapter(handle.name, REGISTRY)
    adapter.ensure_branch("b1", "story", "chat")
    return adapter, handle.name


def cleanup(adapter, path):
    try:
        adapter.close()
    finally:
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(path + suffix)
            except OSError:
                pass


def test_on_swipe_without_revision_preserves_content_hash():
    adapter, path = new_adapter()
    try:
        text = (
            "[EVENT|E1|Day 1, 10:00|chr_a|opens door|door opens|guard hears|P1]"
        )
        assert adapter.orchestrate("b1", "m1", "swipe-a", 0, text)["commit"] == "committed"
        before = adapter.db.query(
            "SELECT content_hash FROM messages WHERE message_uid='m1'")[0]["content_hash"]
        assert before

        adapter.on_swipe("m1", "swipe-c")  # no message_revisions row for swipe-c

        after = adapter.db.query(
            "SELECT content_hash,current_swipe_uid FROM messages WHERE message_uid='m1'")[0]
        assert after["current_swipe_uid"] == "swipe-c"
        assert after["content_hash"] == before, after["content_hash"]
    finally:
        cleanup(adapter, path)


def test_identical_fact_across_swipes_survives_switch():
    adapter, path = new_adapter()
    try:
        base = "[EVENT|E1|Day 1, 10:00|chr_a|opens door|door opens|guard hears|P1]"
        assert adapter.orchestrate("b1", "m0", "swipe-x", 0, base)["commit"] == "committed"

        update = (
            "[TRACKER_UPDATE]\n"
            "type: item\nid: key_1\nfield: owner\nscope: mutable\n"
            "ref: E1\nwas: none\nnow: chr_a\ncause: found\n"
            "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n"
            "[/TRACKER_UPDATE]"
        )
        assert adapter.orchestrate("b1", "m1", "swipe-a", 1, update)["commit"] == "committed"
        assert adapter.orchestrate("b1", "m1", "swipe-b", 2, update)["commit"] == "committed"

        # Both swipes must own their own ledger record.
        rows = adapter.db.query(
            "SELECT source_swipe_uid FROM ledger WHERE source_message_uid='m1' ORDER BY source_swipe_uid")
        swipes = [r["source_swipe_uid"] for r in rows]
        assert swipes == ["swipe-a", "swipe-b"], swipes

        adapter.on_swipe("m1", "swipe-b")
        active = adapter.db.query(
            "SELECT lifecycle_state FROM ledger WHERE source_message_uid='m1' "
            "AND source_swipe_uid='swipe-b'")
        assert active and active[0]["lifecycle_state"] == "active", active
    finally:
        cleanup(adapter, path)


load_tests = make_load_tests()


if __name__ == "__main__":
    unittest.main()