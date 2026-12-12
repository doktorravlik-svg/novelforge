"""Adapter 0.1.15 shared manuscript hierarchy tests.

Run from repository root:
    python tests/test_adapter_017_writing_hierarchy.py
"""
import os
import sqlite3
import tempfile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter import Adapter, SCHEMA_VERSION

REGISTRY = {"default_scope_policy": "quarantine", "dynamic_path_rules": [],
            "fields": {"item.owner": "mutable"}}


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


def expect_integrity_error(conn, sql, params, message):
    try:
        conn.execute(sql, params)
    except sqlite3.IntegrityError:
        check(True, message)
        return
    raise AssertionError(message + " (expected IntegrityError)")


def test_fresh_hierarchy_and_optional_levels():
    path = temp_db()
    try:
        adapter = Adapter(path, REGISTRY)
        try:
            check(SCHEMA_VERSION == "0.1.15", "adapter schema version is 0.1.15")
            check(adapter.db.query("SELECT value FROM meta WHERE key='schema_version'")[0]["value"] == "0.1.15",
                  "fresh database version marker is 0.1.15")
            adapter._verify_structure()
            conn = adapter.db.conn
            conn.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)",
                         ("p1", "story-1", "Project One", "", "{}", 1, 1))
            conn.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)",
                         ("p2", "story-2", "Project Two", "", "{}", 1, 1))
            conn.execute("INSERT INTO writing_series VALUES(?,?,?,?,?,?,?)",
                         ("s1", "p1", "Series One", 0, "{}", 1, 1))
            # A Book may be standalone (no Series) or belong to a Series.
            conn.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)",
                         ("b1", "p1", None, "Standalone", 0, "planned", "{}", 1, 1))
            conn.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)",
                         ("b2", "p1", "s1", "Series Book", 0, "planned", "{}", 1, 1))
            conn.execute("INSERT INTO writing_arcs VALUES(?,?,?,?,?,?,?,?)",
                         ("a1", "b2", "Arc One", 0, "planned", "{}", 1, 1))
            # A Chapter may omit Arc; both forms remain valid.
            conn.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         ("c1", "b1", None, 1, 0, "Chapter One", "planned", None, None, None, "{}", 1, 1))
            conn.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         ("c2", "b2", "a1", 1, 0, "Chapter Two", "planned", None, None, None, "{}", 1, 1))
            conn.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                         ("sc1", "c1", 1, 0, "Scene One", "planned", None, None, None, "{}", 1, 1))
            conn.commit()
            check(conn.execute("SELECT COUNT(*) FROM writing_scenes").fetchone()[0] == 1,
                  "standalone Book -> Chapter -> Scene is valid")
            check(conn.execute("SELECT COUNT(*) FROM writing_chapters WHERE arc_uid IS NOT NULL").fetchone()[0] == 1,
                  "Chapter linked to an Arc in the same Book is valid")
            check(conn.execute("SELECT chapter_uid FROM writing_chapters WHERE chapter_uid='c1'").fetchone()[0] == "c1",
                  "structural UIDs remain stable")
        finally:
            adapter.close()
    finally:
        cleanup(path)


def test_parent_ownership_and_order_constraints():
    path = temp_db()
    try:
        adapter = Adapter(path, REGISTRY)
        try:
            c = adapter.db.conn
            c.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)", ("p1","story-1","P1","","{}",1,1))
            c.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)", ("p2","story-2","P2","","{}",1,1))
            c.execute("INSERT INTO writing_series VALUES(?,?,?,?,?,?,?)", ("s1","p1","S1",0,"{}",1,1))
            c.execute("INSERT INTO writing_series VALUES(?,?,?,?,?,?,?)", ("s2","p2","S2",0,"{}",1,1))
            expect_integrity_error(c,
                "INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)",
                ("bad-book","p1","s2","Cross Project",0,"planned","{}",1,1),
                "Book cannot reference a Series from another Project")
            c.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)", ("b1","p1","s1","B1",0,"planned","{}",1,1))
            c.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)", ("b2","p2",None,"B2",0,"planned","{}",1,1))
            c.execute("INSERT INTO writing_arcs VALUES(?,?,?,?,?,?,?,?)", ("a1","b1","A1",0,"planned","{}",1,1))
            expect_integrity_error(c,
                "INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("bad-chapter","b2","a1",1,0,"Cross Book","planned",None,None,None,"{}",1,1),
                "Chapter cannot reference an Arc from another Book")
            c.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      ("c1","b1","a1",1,0,"C1","planned",None,None,None,"{}",1,1))
            c.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      ("sc1","c1",1,0,"SC1","planned",None,None,None,"{}",1,1))
            expect_integrity_error(c,
                "INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                ("sc2","c1",2,0,"SC2","planned",None,None,None,"{}",1,1),
                "Scene order index cannot collide within a Chapter")
            expect_integrity_error(c,
                "INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("c2","b1","a1",2,0,"C2","planned",None,None,None,"{}",1,1),
                "Chapter order index cannot collide within a Book")
            expect_integrity_error(c,
                "INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)",
                ("p3","story-1","Duplicate Story","","{}",1,1),
                "One story_uid cannot map to multiple Writing Projects")
        finally:
            adapter.close()
    finally:
        cleanup(path)


def test_016_to_017_migration_and_idempotency():
    path = temp_db()
    try:
        adapter = Adapter(path, REGISTRY)
        adapter.close()
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA foreign_keys=ON")
        for table in ("writing_scenes","writing_chapters","writing_arcs","writing_books","writing_series","writing_projects"):
            conn.execute("DROP TABLE " + table)
        conn.execute("UPDATE meta SET value='0.1.6' WHERE key='schema_version'")
        conn.commit()
        conn.close()

        adapter = Adapter(path, REGISTRY)
        try:
            check(adapter.db.query("SELECT value FROM meta WHERE key='schema_version'")[0]["value"] == "0.1.15",
                  "0.1.6 database upgrades to 0.1.15")
            adapter._migrate()
            adapter._verify_structure()
            check(True, "0.1.15 migration is idempotent and structurally verified")
        finally:
            adapter.close()
    finally:
        cleanup(path)


if __name__ == "__main__":
    test_fresh_hierarchy_and_optional_levels()
    test_parent_ownership_and_order_constraints()
    test_016_to_017_migration_and_idempotency()
    print("All Adapter 0.1.15 hierarchy tests passed.")

load_tests = __import__("helpers").make_load_tests()