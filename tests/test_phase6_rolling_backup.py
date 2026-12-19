"""Phase 6 slice 7: rolling backups (Plan.md p. 299).

Contract: keep the last 5 verified snapshots in ``data/backups/`` beside
the live database; a first-run-of-the-day snapshot at startup (fail-soft,
background); before destructive operations (cherry-pick p. 307 / mass
replace) a snapshot is mandatory — its absence is a hard-stop warning the
caller must surface with a cancel option. Rotation and the live database /
``.pre-restore`` files are never touched by rotation.
"""

import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_runtime.backup import BackupError
from novelforge_runtime.diagnostics import RuntimeDiagnostics
from novelforge_runtime.rolling_backup import (
    KEEP, RollingBackupUnavailable, backups_dir, create_rolling_snapshot,
    ensure_daily_snapshot, ensure_rolling_backup_for, list_snapshots,
    snapshot_name, start_daily_snapshot_thread)


def _make_db(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(
            "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);"
            "CREATE TABLE branches(branch_uid TEXT PRIMARY KEY);"
            "INSERT INTO meta VALUES('schema_version','0.1.15');"
            "INSERT INTO branches VALUES('b1');")
        conn.commit()
    finally:
        conn.close()
    return path


class _Tmp:
    def __init__(self, case):
        self.case = case
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = _make_db(self.root / "data" / "novelforge.db")

    def cleanup(self):
        self.tmp.cleanup()


class _FakeDiagnostics:
    def __init__(self):
        self.events = []

    def record(self, event, **fields):
        self.events.append((event, fields))


class RollingBackupTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Tmp(self)

    def tearDown(self):
        self.fx.cleanup()

    def test_rotation_keeps_last_five_and_spares_foreign_files(self):
        base = datetime(2026, 12, 1, 10, 0, 0)
        foreign = self.fx.root / "data" / "backups" / "keep-me.txt"
        foreign.parent.mkdir(parents=True, exist_ok=True)
        foreign.write_text("not a snapshot", encoding="utf-8")
        pre_restore = self.fx.root / "data" / "novelforge.db.pre-restore"
        pre_restore.write_text("preserved", encoding="utf-8")
        for index in range(KEEP + 2):
            when = base + timedelta(hours=index)
            result = create_rolling_snapshot(
                self.fx.db, "first_run_of_day", when=when)
            self.assertEqual(result["integrity"], "ok")
        snapshots = list_snapshots(backups_dir(self.fx.db))
        self.assertEqual(len(snapshots), KEEP)
        self.assertTrue(foreign.is_file())
        self.assertTrue(pre_restore.is_file())
        self.assertTrue(self.fx.db.is_file())

    def test_name_contains_trigger_and_branch(self):
        name = snapshot_name("cherry_pick", "branch-1",
                             when=datetime(2026, 12, 13, 19, 30, 5))
        self.assertEqual(
            name, "novelforge-20261213-193005-cherry_pick-branch-1.db")

    def test_daily_snapshot_once_per_day_and_fail_soft(self):
        diag = _FakeDiagnostics()
        when = datetime(2026, 12, 13, 9, 0, 0)
        first = ensure_daily_snapshot(self.fx.db, diagnostics=diag, when=when)
        self.assertTrue(first["created"])
        second = ensure_daily_snapshot(
            self.fx.db, diagnostics=diag,
            when=datetime(2026, 12, 13, 18, 0, 0))
        self.assertFalse(second["created"])
        self.assertEqual(second["reason"], "daily_snapshot_exists")
        next_day = ensure_daily_snapshot(
            self.fx.db, diagnostics=diag,
            when=datetime(2026, 12, 14, 9, 0, 0))
        self.assertTrue(next_day["created"])
        # Missing database: reported, never raised, diagnostics recorded.
        missing = self.fx.root / "data" / "missing.db"
        failed = ensure_daily_snapshot(missing, diagnostics=diag)
        self.assertFalse(failed["created"])
        self.assertEqual(failed["reason"], "snapshot_failed")
        self.assertTrue(any(event == "rolling_backup_failed"
                            for event, _fields in diag.events))

    def test_destructive_gate_creates_or_refuses(self):
        result = ensure_rolling_backup_for(
            self.fx.db, "cherry_pick", branch_uid="b1")
        self.assertTrue(Path(result["path"]).is_file())
        missing = self.fx.root / "data" / "missing.db"
        with self.assertRaises(RollingBackupUnavailable):
            ensure_rolling_backup_for(missing, "cherry_pick")

    def test_background_thread_creates_snapshot(self):
        thread = start_daily_snapshot_thread(self.fx.db)
        thread.join(timeout=10)
        snapshots = list_snapshots(backups_dir(self.fx.db))
        self.assertEqual(len(snapshots), 1)
        self.assertIn("first_run_of_day", snapshots[0].name)

    def test_create_backup_still_rejects_same_destination(self):
        # The underlying create_backup guard stays intact (snapshot name
        # colliding with the live DB path must fail, not overwrite it).
        from novelforge_runtime.backup import create_backup
        with self.assertRaises(BackupError):
            create_backup(self.fx.db, self.fx.db)


if __name__ == "__main__":
    unittest.main()
