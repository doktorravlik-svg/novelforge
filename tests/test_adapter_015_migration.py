"""Deterministic schema 0.1.10 migration tests.

Run from repository root:
    python tests/test_adapter_015_migration.py
"""
import os
import sqlite3
import tempfile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter import Adapter, SCHEMA_VERSION, StorageError

ROOT = Path(__file__).resolve().parents[1]
LEGACY_SQL = ROOT / "tests" / "fixtures" / "novelforge_adapter_0.1.4.sql"
REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [],
    "fields": {"item.owner": "mutable"},
}


def temp_db():
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    f.close()
    return f.name


def cleanup(path):
    for suffix in ("", "-wal", "-shm"):
        try:
            os.unlink(path + suffix)
        except OSError:
            pass


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print("PASS", message)


def test_fresh_schema():
    path = temp_db()
    try:
        adapter = Adapter(path, REGISTRY)
        try:
            check(SCHEMA_VERSION == "0.1.15", "adapter schema version is 0.1.12")
            check(adapter.db.query(
                "SELECT value FROM meta WHERE key='schema_version'"
            )[0]["value"] == "0.1.15", "fresh database version marker")
            adapter._verify_structure()
            check(True, "fresh schema structural and foreign-key verification")
            tables = {r["name"] for r in adapter.db.query(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )}
            check("message_revisions" in tables and "scene_state" in tables,
                  "source registry, scene_state and manuscript structure exist")
            check({"writing_freeform_documents","writing_freeform_drafts","writing_freeform_state",
                   "writing_freeform_audit"}.issubset(tables),
                  "freeform manuscript schema migrated")
        finally:
            adapter.close()
    finally:
        cleanup(path)


def test_upgrade_014_preserves_rows():
    path = temp_db()
    try:
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(LEGACY_SQL.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO meta(key,value) VALUES('schema_version','0.1.4')")
        conn.execute("INSERT INTO branches(branch_uid,story_uid,chat_uid,created_at,state_version) "
                     "VALUES('b1','story1','chat1',1,7)")
        conn.execute("INSERT INTO messages(message_uid,branch_uid,current_revision) "
                     "VALUES('m1','b1',2)")
        conn.execute(
            "INSERT INTO events(event_uid,branch_uid,seq,actors,action,outcome,consequence,priority,"
            "source_message_uid,content_hash,lifecycle_state) "
            "VALUES('evt-legacy','b1',3,'[]','legacy action','legacy outcome','legacy consequence',"
            "'P2','m1','legacy-hash','active')"
        )
        conn.commit()
        conn.close()

        adapter = Adapter(path, REGISTRY)
        try:
            check(adapter.db.query(
                "SELECT value FROM meta WHERE key='schema_version'"
            )[0]["value"] == "0.1.15", "0.1.4 database upgrades to 0.1.12")
            event = adapter.db.query(
                "SELECT event_uid,content_hash,source_swipe_uid,source_revision "
                "FROM events WHERE event_uid='evt-legacy'"
            )[0]
            check(event["event_uid"] == "evt-legacy" and event["content_hash"] == "legacy-hash",
                  "legacy event identity and payload hash preserved")
            check(event["source_swipe_uid"] is None and event["source_revision"] is None,
                  "unknown historical swipe and revision remain unknown")
            check(adapter.get_state_version("b1") == 7, "branch state_version preserved")
            check(adapter.db.query(
                "SELECT current_revision FROM messages WHERE message_uid='m1'"
            )[0]["current_revision"] == 2, "message revision preserved")
            adapter._migrate()
            adapter._verify_structure()
            check(True, "second migration call is idempotent")
        finally:
            adapter.close()
    finally:
        cleanup(path)


def test_structure_fails_closed():
    path = temp_db()
    try:
        adapter = Adapter(path, REGISTRY)
        try:
            adapter.db.exec("DROP TABLE scene_state")
            failed = False
            try:
                adapter._verify_structure()
            except StorageError as exc:
                failed = "scene_state" in str(exc)
            check(failed, "missing scene_state fails structural verification")
        finally:
            adapter.close()
    finally:
        cleanup(path)


if __name__ == "__main__":
    test_fresh_schema()
    test_upgrade_014_preserves_rows()
    test_structure_fails_closed()
    print("All Adapter 0.1.12 migration tests passed.")

load_tests = __import__("helpers").make_load_tests()