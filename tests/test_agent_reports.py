import hashlib
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from novelforge_runtime.backup import create_backup, restore_backup

from novelforge_adapter import Adapter, StorageError, VersionConflict


REGISTRY = {"default_scope_policy": "quarantine", "dynamic_path_rules": [],
            "fields": {"item.owner": "mutable"}}


def make_report(adapter, branch_uid="branch-1", request_uid="request-1", source=None):
    prompt = "Check the story."
    report_text = "Evidence-backed review."
    return {
        "kind": "report", "role_id": "planner", "branch_uid": branch_uid,
        "branch_state_version": adapter.get_state_version(branch_uid),
        "provider": "mock-provider", "model": "mock-model",
        "request_uid": request_uid, "created_at": "2026-12-04T00:00:00+00:00",
        "source": source,
        "context": {"block_count": 1, "estimated_tokens": 20, "dropped_count": 0,
                    "source_refs": [{"ref": "scene-1", "field": "outline"}]},
        "prompt": prompt, "prompt_hash": hashlib.sha256(prompt.encode()).hexdigest(),
        "report": report_text, "report_hash": hashlib.sha256(report_text.encode()).hexdigest(),
    }


class AgentReportPersistenceTests(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        handle.close()
        self.path = handle.name
        self.adapter = Adapter(self.path, REGISTRY)
        self.adapter.ensure_branch("branch-1", "story-1", "standalone")

    def tearDown(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def test_schema_version_and_immutable_table_exist(self):
        self.assertEqual(self.adapter.db.query(
            "SELECT value FROM meta WHERE key='schema_version'")[0]["value"], "0.1.15")
        names = {row["name"] for row in self.adapter.db.query(
            "SELECT name FROM sqlite_master WHERE type='trigger'")}
        self.assertIn("trg_agent_reports_immutable_update", names)
        self.assertIn("trg_agent_reports_immutable_delete", names)

    def test_explicit_save_is_idempotent_and_does_not_change_branch_version(self):
        before = self.adapter.get_state_version("branch-1")
        report = make_report(self.adapter)
        saved = self.adapter.save_agent_report(report)
        repeated = self.adapter.save_agent_report(report)
        self.assertEqual(saved["report_uid"], repeated["report_uid"])
        self.assertEqual(self.adapter.get_state_version("branch-1"), before)
        self.assertEqual(saved["report_hash"], report["report_hash"])
        self.assertEqual(saved["prompt_hash"], report["prompt_hash"])
        self.assertEqual(saved["context_source_refs"][0]["ref"], "scene-1")
        self.assertFalse(saved["stale"])

    def test_same_request_uid_with_different_report_is_conflict(self):
        first = make_report(self.adapter, request_uid="same-request")
        self.adapter.save_agent_report(first)
        second = make_report(self.adapter, request_uid="same-request")
        second["report"] = "Different output"
        second["report_hash"] = hashlib.sha256(second["report"].encode()).hexdigest()
        with self.assertRaises(VersionConflict):
            self.adapter.save_agent_report(second)

    def test_rejects_writer_and_invalid_hash(self):
        report = make_report(self.adapter)
        report["role_id"] = "writer"
        with self.assertRaises(StorageError):
            self.adapter.save_agent_report(report)
        report = make_report(self.adapter, request_uid="bad-hash")
        report["report_hash"] = "0" * 64
        with self.assertRaises(StorageError):
            self.adapter.save_agent_report(report)

    def test_stale_branch_report_is_rejected_at_save(self):
        report = make_report(self.adapter)
        self.adapter.create_freeform_document("branch-1", title="New document")
        with self.assertRaises(VersionConflict):
            self.adapter.save_agent_report(report)

    def test_source_candidate_identity_and_hash_are_verified(self):
        doc = self.adapter.create_freeform_document("branch-1", title="Review target")
        version = self.adapter.get_state_version("branch-1")
        draft = self.adapter.create_freeform_draft(
            "branch-1", doc["document_uid"], "A short scene.", version)
        source = {"target_type": "freeform", "target_uid": doc["document_uid"],
                  "draft_uid": draft["draft_uid"], "version_no": draft["version_no"],
                  "content_hash": draft["content_hash"]}
        report = make_report(self.adapter, request_uid="source-request", source=source)
        saved = self.adapter.save_agent_report(report)
        self.assertEqual(saved["source_draft_uid"], draft["draft_uid"])
        self.assertFalse(saved["stale"])

    def test_saved_reports_are_immutable(self):
        saved = self.adapter.save_agent_report(make_report(self.adapter))
        with self.assertRaises(sqlite3.IntegrityError):
            self.adapter.db.exec("UPDATE agent_reports SET report_text='tampered' WHERE report_uid=?",
                                 (saved["report_uid"],))
        with self.assertRaises(sqlite3.IntegrityError):
            self.adapter.db.exec("DELETE FROM agent_reports WHERE report_uid=?", (saved["report_uid"],))

    def test_reports_stay_on_parent_branch_when_forked(self):
        self.adapter.save_agent_report(make_report(self.adapter))
        self.adapter.ensure_branch("branch-child", "story-1", "child-chat", parent="branch-1")
        self.assertEqual(len(self.adapter.list_agent_reports("branch-1")), 1)
        self.assertEqual(self.adapter.list_agent_reports("branch-child"), [])

    def test_0111_database_upgrades_additively_to_0115(self):
        self.adapter.close()
        connection = sqlite3.connect(self.path)
        connection.execute("DROP TRIGGER trg_agent_reports_immutable_update")
        connection.execute("DROP TRIGGER trg_agent_reports_immutable_delete")
        connection.execute("DROP INDEX idx_agent_reports_branch_created")
        connection.execute("DROP INDEX idx_agent_reports_branch_role_created")
        connection.execute("DROP TABLE agent_reports")
        connection.execute("UPDATE meta SET value='0.1.11' WHERE key='schema_version'")
        connection.commit()
        connection.close()
        self.adapter = Adapter(self.path, REGISTRY)
        self.assertEqual(self.adapter.db.query(
            "SELECT value FROM meta WHERE key='schema_version'")[0]["value"], "0.1.15")
        self.assertIn("agent_reports", {row["name"] for row in self.adapter.db.query(
            "SELECT name FROM sqlite_master WHERE type='table'")})

    def test_backup_restore_retains_agent_reports(self):
        self.adapter.save_agent_report(make_report(self.adapter))
        with tempfile.TemporaryDirectory() as folder:
            backup = str(Path(folder) / "backup.db")
            restored = str(Path(folder) / "restored.db")
            create_backup(self.path, backup)
            restore_backup(restored, backup, keep_current=False)
            other = Adapter(restored, REGISTRY)
            try:
                reports = other.list_agent_reports("branch-1")
                self.assertEqual(len(reports), 1)
                self.assertEqual(reports[0]["report_text"], "Evidence-backed review.")
            finally:
                other.close()

    def test_list_limit_is_bounded(self):
        with self.assertRaises(StorageError):
            self.adapter.list_agent_reports("branch-1", limit=201)


if __name__ == "__main__":
    unittest.main()
