"""Phase 6 slice 14: cherry-pick between branches (Plan.md p. 307).

Contract: move the selected accepted draft / scene chain / ledger record
from one branch to another in ONE transaction with ``expected_version``
of both branches and an audit ``reason``. Fail-closed by the fork pattern
(``branches.py``): unresolved target references refuse the whole move,
nothing is written partially, and the source branch is never mutated.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter import Adapter
from novelforge_adapter.common import StorageError, VersionConflict

REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [],
    "fields": {"character.name": "mutable", "location.name": "mutable"},
}


class _Fixture:
    def __init__(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.adapter = Adapter(self.path, REGISTRY)
        a = self.adapter
        a.ensure_branch("main", "story-1", "chat-1")
        a.ensure_branch("exp", "story-1", "chat-exp", parent="main")
        self.project = a.create_writing_object("main", "project", "Novel")
        self.book = a.create_writing_object(
            "main", "book", "Book 1", parent_uid=self.project["project_uid"])
        self.chapter = a.create_writing_object(
            "main", "chapter", "Chapter 1", parent_uid=self.book["book_uid"])
        self.scene = a.create_writing_object(
            "main", "scene", "Scene 1", parent_uid=self.chapter["chapter_uid"])

    def accept(self, branch, object_type, object_uid, body):
        a = self.adapter
        draft = a.create_draft(branch, object_type, object_uid, body,
                               a.get_state_version(branch), source_type="manual")
        a.accept_draft(branch, object_type, object_uid, draft["draft_uid"],
                       a.get_state_version(branch))
        return draft

    def versions(self):
        a = self.adapter
        return a.get_state_version("exp"), a.get_state_version("main")

    def close(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass


class CherryPickDraftTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_accepted_draft_moves_as_new_accepted_child(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        main_draft = self.fx.accept("main", "scene", scene_uid, "Main body.")
        exp_draft = self.fx.accept("exp", "scene", scene_uid, "Experiment body.")
        sv, tv = self.fx.versions()
        result = a.cherry_pick_accepted_draft(
            "exp", "main", "scene", scene_uid, exp_draft["draft_uid"],
            sv, tv, reason="keep the experiment ending")
        exp_after, main_after = self.fx.versions()
        self.assertEqual(exp_after, sv)          # source untouched
        self.assertEqual(main_after, tv + 1)     # exactly one bump
        drafts = a.list_drafts("main", "scene", scene_uid)
        self.assertEqual(len(drafts), 2)
        accepted = [d for d in drafts if d["status"] == "accepted"]
        self.assertEqual(len(accepted), 1)
        self.assertEqual(accepted[0]["draft_uid"], result["draft_uid"])
        self.assertEqual(accepted[0]["content"], "Experiment body.")
        self.assertEqual(accepted[0]["parent_draft_uid"], main_draft["draft_uid"])
        archived = [d for d in drafts if d["status"] == "archived"]
        self.assertEqual([d["draft_uid"] for d in archived],
                         [main_draft["draft_uid"]])
        audit = a.db.query(
            "SELECT action,reason FROM writing_audit WHERE branch_uid='main' "
            "AND action='accepted' ORDER BY created_at DESC LIMIT 1")
        self.assertIn("cherry-picked from exp", audit[0]["reason"])

    def test_non_accepted_or_stale_versions_refused_without_writes(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        candidate = a.create_draft("exp", "scene", scene_uid, "Draft only.",
                                   a.get_state_version("exp"),
                                   source_type="manual")
        sv, tv = self.fx.versions()
        with self.assertRaises(StorageError):
            a.cherry_pick_accepted_draft(
                "exp", "main", "scene", scene_uid, candidate["draft_uid"],
                sv, tv, reason="not accepted")
        with self.assertRaises(VersionConflict):
            a.cherry_pick_accepted_draft(
                "exp", "main", "scene", scene_uid, candidate["draft_uid"],
                sv + 5, tv, reason="stale source")
        self.assertEqual(self.fx.versions(), (sv, tv))
        self.assertEqual(a.list_drafts("main", "scene", scene_uid), [])

    def test_missing_reason_refused(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        draft = self.fx.accept("exp", "scene", scene_uid, "Body.")
        sv, tv = self.fx.versions()
        with self.assertRaises(StorageError):
            a.cherry_pick_accepted_draft(
                "exp", "main", "scene", scene_uid, draft["draft_uid"],
                sv, tv, reason="")

    def test_same_branch_and_foreign_stories_refused(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        draft = self.fx.accept("exp", "scene", scene_uid, "Body.")
        sv = a.get_state_version("exp")
        with self.assertRaises(StorageError):
            a.cherry_pick_accepted_draft(
                "exp", "exp", "scene", scene_uid, draft["draft_uid"],
                sv, sv, reason="same branch")
        a.ensure_branch("other", "story-2", "chat-2")
        with self.assertRaises(StorageError):
            a.cherry_pick_accepted_draft(
                "exp", "other", "scene", scene_uid, draft["draft_uid"],
                sv, a.get_state_version("other"), reason="foreign story")


class CherryPickSceneTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_scene_chain_moves_atomically(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        first = self.fx.accept("exp", "scene", scene_uid, "V1 body.")
        second = a.create_draft("exp", "scene", scene_uid, "V2 body.",
                                a.get_state_version("exp"),
                                source_type="revision",
                                parent_draft_uid=first["draft_uid"])
        a.accept_draft("exp", "scene", scene_uid, second["draft_uid"],
                       a.get_state_version("exp"))
        a.add_scene_note("exp", scene_uid, "general", "Exp note",
                         a.get_state_version("exp"))
        a.add_scene_beat("exp", scene_uid, "hook", "Exp beat",
                         a.get_state_version("exp"))
        sv, tv = self.fx.versions()
        result = a.cherry_pick_scene("exp", "main", scene_uid, sv, tv,
                                     reason="take the whole scene")
        self.assertEqual(result["drafts"], 2)
        self.assertEqual(result["notes"], 1)
        self.assertEqual(result["beats"], 1)
        # Target version advances by the copied rows (trigger bumps); the
        # exact count is an implementation detail — assert progress only.
        self.assertGreater(self.fx.versions()[1], tv)
        drafts = a.list_drafts("main", "scene", scene_uid)
        self.assertEqual([d["content"] for d in drafts], ["V1 body.", "V2 body."])
        self.assertEqual(drafts[1]["parent_draft_uid"], drafts[0]["draft_uid"])
        accepted = [d for d in drafts if d["status"] == "accepted"]
        self.assertEqual(len(accepted), 1)
        self.assertEqual(accepted[0]["content"], "V2 body.")
        notes = a.db.query(
            "SELECT content FROM writing_scene_notes WHERE branch_uid='main' "
            "AND scene_uid=?", (scene_uid,))
        self.assertEqual([r["content"] for r in notes], ["Exp note"])

    def test_scene_without_drafts_refused(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        sv, tv = self.fx.versions()
        with self.assertRaises(StorageError):
            a.cherry_pick_scene("exp", "main", scene_uid, sv, tv,
                                reason="nothing to move")
        self.assertEqual(self.fx.versions(), (sv, tv))


class CherryPickLedgerTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def _ledger_row(self, branch, record_uid, key, entity=None, ref_event=None):
        self.fx.adapter.db.exec(
            "INSERT INTO ledger (record_uid,branch_uid,entity_uid,idempotency_key,"
            "rec_type,field_path,scope,cause,certainty,assertion_status,lifecycle_state,known_by,"
            "content_hash) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (record_uid, branch, entity, key, "character", "character.name",
             "immutable", "cause-" + record_uid, "certain",
             "active", "active", "[]", "hash-" + record_uid))

    def test_record_with_dependency_moves_together(self):
        a = self.fx.adapter
        self._ledger_row("exp", "rec-parent", "exp|parent")
        self._ledger_row("exp", "rec-child", "exp|child")
        # record_uid is globally unique: the target copy gets a remapped
        # uid, so the dep is created in source space only after the parent
        # has moved (fail-closed both ways: a dep endpoint missing in the
        # target refuses the whole move).
        sv, tv = self.fx.versions()
        parent_result = a.cherry_pick_ledger_record(
            "exp", "main", "rec-parent", sv, tv, reason="parent first")
        self.assertEqual(parent_result["dependencies_moved"], 0)
        a.db.exec("INSERT INTO record_deps VALUES (?, 'rec-child')",
                  (parent_result["record_uid"],))
        sv, tv = self.fx.versions()
        result = a.cherry_pick_ledger_record(
            "exp", "main", "rec-child", sv, tv, reason="keep the fact")
        self.assertEqual(result["dependencies_moved"], 1)
        self.assertEqual(self.fx.versions()[0], sv)
        self.assertGreater(self.fx.versions()[1], tv)
        moved = a.db.query(
            "SELECT * FROM ledger WHERE branch_uid='main' AND record_uid=?",
            (result["record_uid"],))
        self.assertEqual(len(moved), 1)
        self.assertEqual(moved[0]["idempotency_key"], "main|child")
        deps = a.db.query(
            "SELECT * FROM record_deps WHERE child_record_uid=?",
            (result["record_uid"],))
        self.assertEqual(len(deps), 1)
        self.assertEqual(deps[0]["parent_record_uid"], parent_result["record_uid"])

    def test_missing_dependency_refuses_without_writes(self):
        a = self.fx.adapter
        self._ledger_row("exp", "rec-parent", "exp|parent")
        self._ledger_row("exp", "rec-child", "exp|child")
        a.db.exec("INSERT INTO record_deps VALUES ('rec-parent','rec-child')")
        sv, tv = self.fx.versions()
        with self.assertRaises(StorageError):
            a.cherry_pick_ledger_record(
                "exp", "main", "rec-child", sv, tv, reason="dangling dep")
        self.assertEqual(self.fx.versions(), (sv, tv))
        self.assertEqual(a.db.query(
            "SELECT 1 FROM ledger WHERE branch_uid='main' AND record_uid='rec-child'"), [])

    def test_missing_entity_reference_refuses(self):
        a = self.fx.adapter
        # Entity exists only in the source branch (FK satisfied there);
        # the target has no such entity, so the move must refuse.
        a.db.exec(
            "INSERT INTO entities (entity_uid,branch_uid,entity_type,"
            "normalized_name) VALUES ('ent-exp-only','exp',"
            "'character','only-in-exp')")
        self._ledger_row("exp", "rec-lonely", "exp|lonely", entity="ent-exp-only")
        sv, tv = self.fx.versions()
        with self.assertRaises(StorageError):
            a.cherry_pick_ledger_record(
                "exp", "main", "rec-lonely", sv, tv, reason="ghost entity")
        self.assertEqual(self.fx.versions(), (sv, tv))


class CherryPickHttpTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()
        import threading
        from novelforge_runtime.web import create_server

        class _Client:
            provider_name = "mock-provider"

            def health(self):
                return {"model": "mock"}

            def chat(self, messages, model=None, profile=None, **kwargs):
                return "Mock prose."

        class _Runtime:
            def __init__(self):
                self.client = _Client()
                self.model = "mock-model"
                self.profile_name = "custom"

            def cancel_generation(self, request_uid):
                return False

        self.server = create_server(self.fx.adapter, _Runtime(), port=0)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.fx.close()

    def _post(self, payload, expect_error=False):
        import json
        from urllib.error import HTTPError
        from urllib.request import Request, urlopen
        req = Request(self.base + "/api/branches/cherry-pick",
                      data=json.dumps(payload).encode("utf-8"),
                      headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            if expect_error:
                return exc.code, json.loads(
                    exc.read().decode("utf-8", errors="replace") or "{}")
            raise

    def test_http_accepted_draft_and_rolling_backup_gate(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        draft = self.fx.accept("exp", "scene", scene_uid, "HTTP body.")
        sv, tv = self.fx.versions()
        status, data = self._post({
            "source_branch_uid": "exp", "target_branch_uid": "main",
            "kind": "accepted_draft", "object_type": "scene",
            "object_uid": scene_uid, "draft_uid": draft["draft_uid"],
            "source_version": sv, "target_version": tv,
            "reason": "http cherry-pick"})
        self.assertEqual(status, 200)
        self.assertEqual(data["source_version"], sv)
        self.assertGreater(data["target_version"], tv)
        # The destructive gate created a rolling snapshot beside the DB.
        from novelforge_runtime.rolling_backup import (
            backups_dir, list_snapshots)
        snapshots = list_snapshots(backups_dir(self.fx.path))
        self.assertTrue(any("cherry_pick" in p.name for p in snapshots))

    def test_http_validation(self):
        status, _ = self._post({"kind": "accepted_draft"}, expect_error=True)
        self.assertEqual(status, 400)
        status, _ = self._post({
            "source_branch_uid": "exp", "target_branch_uid": "main",
            "kind": "bogus", "source_version": 0, "target_version": 0,
            "reason": "x"}, expect_error=True)
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
