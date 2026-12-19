"""Standalone SQLite backup/restore tests with validation and rollback preservation."""
import os
import tempfile
import unittest
from pathlib import Path

from novelforge_adapter import Adapter
from novelforge_runtime.backup import BackupError, create_backup, restore_backup


REGISTRY = {"default_scope_policy": "quarantine", "dynamic_path_rules": [], "fields": {}}


class BackupTests(unittest.TestCase):
    def test_backup_restore_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "novelforge.db"
            backup = Path(directory) / "backups" / "snapshot.db"
            adapter = Adapter(str(db), REGISTRY)
            adapter.ensure_branch("main", "story-a", "local")
            adapter.close()
            result = create_backup(db, backup)
            self.assertEqual(result["integrity"], "ok")
            adapter = Adapter(str(db), REGISTRY)
            adapter.ensure_branch("later", "story-b", "local")
            adapter.close()
            restored = restore_backup(db, backup)
            self.assertEqual(restored["integrity"], "ok")
            self.assertTrue(restored["preserved_previous_database"])
            adapter = Adapter(str(db), REGISTRY)
            try:
                self.assertEqual([x["branch_uid"] for x in adapter.list_branches()], ["main"])
            finally:
                adapter.close()

    def test_invalid_backup_does_not_replace_database(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "novelforge.db"
            invalid = Path(directory) / "invalid.db"
            adapter = Adapter(str(db), REGISTRY)
            adapter.ensure_branch("main", "story-a", "local")
            adapter.close()
            invalid.write_text("not a sqlite database", encoding="utf-8")
            with self.assertRaises(BackupError):
                restore_backup(db, invalid)
            adapter = Adapter(str(db), REGISTRY)
            try:
                self.assertEqual([x["branch_uid"] for x in adapter.list_branches()], ["main"])
            finally:
                adapter.close()


if __name__ == "__main__":
    unittest.main()
