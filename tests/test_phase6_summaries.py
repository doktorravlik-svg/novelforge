"""Phase 6 slice 6: hierarchical chapter/scene summaries of accepted text.

Contract (Plan.md p. 298): summaries are stored in existing
``writing_object_state.metadata`` (``scene_summary`` / ``chapter_summary``)
with the accepted draft provenance (``draft_uid``/``content_hash``/role/date),
saved only after explicit author confirmation with ``expected_version`` +
audit ``reason``, and injected into ``build_writing_context`` only while
they still match the accepted draft (stale -> skipped with a `dropped`
reason, falling back to the ordinary truncation). No schema migration.
"""

import hashlib
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter import Adapter
from novelforge_adapter.common import VersionConflict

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
        self.adapter.ensure_branch("b1", "story-1", "chat-1")
        self.project = self.adapter.create_writing_object("b1", "project", "Novel")
        self.book = self.adapter.create_writing_object(
            "b1", "book", "Book 1", parent_uid=self.project["project_uid"])
        self.chapter = self.adapter.create_writing_object(
            "b1", "chapter", "Chapter 1", parent_uid=self.book["book_uid"])
        self.scene = self.adapter.create_writing_object(
            "b1", "scene", "Scene 1", parent_uid=self.chapter["chapter_uid"])
        self.scene2 = self.adapter.create_writing_object(
            "b1", "scene", "Scene 2", parent_uid=self.chapter["chapter_uid"])

    def accept(self, object_type, object_uid, body):
        a = self.adapter
        draft = a.create_draft("b1", object_type, object_uid, body,
                               a.get_state_version("b1"), source_type="manual")
        a.accept_draft("b1", object_type, object_uid, draft["draft_uid"],
                       a.get_state_version("b1"))
        return draft

    def close(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass


class SummaryStorageTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_save_resolve_clear_exactly_one_version_bump(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        draft = self.fx.accept("scene", scene_uid, "Alice entered the tower.")
        version = a.get_state_version("b1")
        a.save_summary("b1", "scene", scene_uid,
                       {"text": "Alice enters the tower.", "role": "planner",
                        "draft_uid": draft["draft_uid"]},
                       version, reason="author confirmed summary")
        self.assertEqual(a.get_state_version("b1"), version + 1)
        summary = a.resolve_summary("b1", "scene", scene_uid)
        self.assertEqual(summary["text"], "Alice enters the tower.")
        self.assertEqual(summary["draft_uid"], draft["draft_uid"])
        self.assertEqual(summary["content_hash"],
                         hashlib.sha256(b"Alice entered the tower.").hexdigest())
        self.assertEqual(summary["role"], "planner")
        self.assertEqual(summary["summary_reason"], "author confirmed summary")
        self.assertGreater(summary["created_at"], 0)

        version = a.get_state_version("b1")
        a.save_summary("b1", "scene", scene_uid, None, version,
                       reason="author cleared summary")
        self.assertEqual(a.get_state_version("b1"), version + 1)
        self.assertIsNone(a.resolve_summary("b1", "scene", scene_uid))

    def test_save_requires_reason_and_accepted_draft(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        draft = self.fx.accept("scene", scene_uid, "Body.")
        version = a.get_state_version("b1")
        for bad_summary, reason in (
                ({"text": "x", "draft_uid": draft["draft_uid"]}, ""),
                ({"text": "x", "draft_uid": "wrong-uid"}, "stale reference"),
                ({"text": "y" * 12001, "draft_uid": draft["draft_uid"]}, "too long")):
            with self.assertRaises(Exception):
                a.save_summary("b1", "scene", scene_uid, bad_summary,
                               version, reason=reason)
        self.assertIsNone(a.resolve_summary("b1", "scene", scene_uid))
        self.assertEqual(a.get_state_version("b1"), version)

    def test_version_conflict_writes_nothing(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        draft = self.fx.accept("scene", scene_uid, "Body.")
        before = a.get_state_version("b1")
        with self.assertRaises(VersionConflict):
            a.save_summary("b1", "scene", scene_uid,
                           {"text": "x", "draft_uid": draft["draft_uid"]},
                           before + 9, reason="conflict")
        self.assertIsNone(a.resolve_summary("b1", "scene", scene_uid))
        self.assertEqual(a.get_state_version("b1"), before)

    def test_reason_stored_in_summary_metadata(self):
        # writing_audit is CHECK-closed to draft lifecycle actions, so this
        # slice (no schema migration) keeps the audit reason inside the
        # summary metadata itself, like other metadata-only saves.
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        draft = self.fx.accept("scene", scene_uid, "Body text.")
        version = a.get_state_version("b1")
        a.save_summary("b1", "scene", scene_uid,
                       {"text": "Body summary.", "role": "line_editor",
                        "draft_uid": draft["draft_uid"]},
                       version, reason="save for context")
        summary = a.resolve_summary("b1", "scene", scene_uid)
        self.assertEqual(summary["summary_reason"], "save for context")
        self.assertEqual(summary["content_hash"],
                         hashlib.sha256(b"Body text.").hexdigest())


class SummaryContextTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def _save_scene_summary(self, scene_uid, body):
        a = self.fx.adapter
        draft = self.fx.accept("scene", scene_uid, body)
        a.save_summary("b1", "scene", scene_uid,
                       {"text": "SUM: " + body, "role": "planner",
                        "draft_uid": draft["draft_uid"]},
                       a.get_state_version("b1"), reason="ctx test")
        return draft

    def test_fresh_summary_injected_for_scene_target(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        self._save_scene_summary(scene_uid, "Alice entered the tower.")
        ctx = a.build_writing_context("b1", object_type="scene",
                                      object_uid=scene_uid, budget=6000)
        texts = [b.get("now_value", "") for b in ctx["blocks"]
                 if b.get("rec_type") == "scene_summary"]
        self.assertEqual(texts, ["SUM: Alice entered the tower."])

    def test_stale_summary_skipped_after_new_accept(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        self._save_scene_summary(scene_uid, "Alice entered the tower.")
        self.fx.accept("scene", scene_uid, "Alice left the tower at dawn.")
        ctx = a.build_writing_context("b1", object_type="scene",
                                      object_uid=scene_uid, budget=6000)
        self.assertFalse(any(b.get("rec_type") == "scene_summary"
                             for b in ctx["blocks"]))
        self.assertIn((scene_uid + ":summary", "stale_scene_summary"),
                      [tuple(x) for x in ctx["dropped"]])

    def test_parent_chapter_summary_injected_for_scene_target(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        chapter_uid = self.fx.chapter["chapter_uid"]
        self.fx.accept("scene", scene_uid, "Scene body.")
        chapter_draft = self.fx.accept("chapter", chapter_uid, "Chapter body.")
        a.save_summary("b1", "chapter", chapter_uid,
                       {"text": "CHSUM: chapter arc.", "role": "planner",
                        "draft_uid": chapter_draft["draft_uid"]},
                       a.get_state_version("b1"), reason="chapter summary")
        ctx = a.build_writing_context("b1", object_type="scene",
                                      object_uid=scene_uid, budget=6000)
        texts = [b.get("now_value", "") for b in ctx["blocks"]
                 if b.get("rec_type") == "chapter_summary"]
        self.assertEqual(texts, ["CHSUM: chapter arc."])

    def test_rp_mode_never_injects_summaries(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        self._save_scene_summary(scene_uid, "Alice entered the tower.")
        ctx = a.build_writing_context("b1", object_type="scene",
                                      object_uid=scene_uid, budget=6000,
                                      mode="rp")
        self.assertFalse(any(b.get("rec_type") in ("scene_summary", "chapter_summary")
                             for b in ctx["blocks"]))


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


class SummaryHttpTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()
        from novelforge_runtime.web import create_server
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
        req = Request(self.base + "/api/writing/save",
                      data=json.dumps(payload).encode("utf-8"),
                      headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            if expect_error:
                return exc.code, json.loads(
                    exc.read().decode("utf-8", errors="replace") or "{}")
            raise

    def _payload(self, summary, **extra):
        payload = {
            "branch_uid": "b1", "target_type": "scene",
            "target_uid": self.fx.scene["scene_uid"],
            "expected_version": self.fx.adapter.get_state_version("b1"),
            "action": "summary", "summary": summary,
            "reason": "author confirmed summary",
        }
        payload.update(extra)
        return payload

    def test_save_and_clear_over_http(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        draft = self.fx.accept("scene", scene_uid, "Alice entered the tower.")
        before = a.get_state_version("b1")
        status, data = self._post(self._payload(
            {"text": "Alice enters the tower.", "role": "planner",
             "draft_uid": draft["draft_uid"]}))
        self.assertEqual(status, 200)
        self.assertEqual(data["state_version"], before + 1)
        summary = a.resolve_summary("b1", "scene", scene_uid)
        self.assertEqual(summary["text"], "Alice enters the tower.")
        status, data = self._post(self._payload(None))
        self.assertEqual(status, 200)
        self.assertIsNone(a.resolve_summary("b1", "scene", scene_uid))

    def test_http_requires_reason(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        draft = self.fx.accept("scene", scene_uid, "Body.")
        status, _ = self._post(self._payload(
            {"text": "x", "draft_uid": draft["draft_uid"]}, reason=""),
            expect_error=True)
        self.assertEqual(status, 400)
        self.assertIsNone(a.resolve_summary("b1", "scene", scene_uid))

    def test_http_rejects_client_content_hash_key(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        draft = self.fx.accept("scene", scene_uid, "Body.")
        status, _ = self._post(self._payload(
            {"text": "x", "draft_uid": draft["draft_uid"],
             "content_hash": "forged"}), expect_error=True)
        self.assertEqual(status, 400)

    def test_http_rejects_wrong_draft_uid(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        self.fx.accept("scene", scene_uid, "Body.")
        status, _ = self._post(self._payload(
            {"text": "x", "draft_uid": "not-the-accepted"}),
            expect_error=True)
        self.assertEqual(status, 422)
        self.assertIsNone(a.resolve_summary("b1", "scene", scene_uid))


if __name__ == "__main__":
    unittest.main()
