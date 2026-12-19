"""Phase 7 slice 5: Split/Merge Scene (Plan.md p. 333 tail).

Contract: split_scene_at / merge_scene_with_previous run in ONE transaction
with expected_version + audit reason. Split keeps the head on the original
scene and creates a new scene right after it with the tail; both halves
become NEW accepted Candidates (parent = previously accepted draft), so
history stays append-only. Merge concatenates the accepted texts of this
scene and the previous branch-visible sibling into ONE new accepted
Candidate here, and hides the previous scene for THIS branch only
(writing_object_state.lifecycle_state='tombstoned') — the physical row and
its drafts survive and other branches keep seeing it. Audit actions
scene_split/scene_merge ride the 0.1.16 CHECK widening. HTTP goes through
POST /api/writing/save actions split_scene/merge_scene (existing route,
validation before adapter).
"""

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
        self.adapter.ensure_branch("b1", "story-1", "chat-1")
        self.adapter.ensure_branch("other", "story-1", "chat-2")
        self.project = self.adapter.create_writing_object("b1", "project", "Novel")
        self.book = self.adapter.create_writing_object(
            "b1", "book", "Book 1", parent_uid=self.project["project_uid"])
        self.chapter = self.adapter.create_writing_object(
            "b1", "chapter", "Chapter 1", parent_uid=self.book["book_uid"])
        self.scene = self.adapter.create_writing_object(
            "b1", "scene", "Opening", parent_uid=self.chapter["chapter_uid"])
        self.scene2 = self.adapter.create_writing_object(
            "b1", "scene", "Second", parent_uid=self.chapter["chapter_uid"])
        self.scene3 = self.adapter.create_writing_object(
            "b1", "scene", "Third", parent_uid=self.chapter["chapter_uid"])

    def accept(self, scene_uid, body, branch="b1"):
        a = self.adapter
        draft = a.create_draft(branch, "scene", scene_uid, body,
                               a.get_state_version(branch), source_type="manual")
        a.accept_draft(branch, "scene", scene_uid, draft["draft_uid"],
                       a.get_state_version(branch))
        return draft

    def accepted_content(self, scene_uid, branch="b1"):
        rows = [d for d in self.adapter.list_drafts(branch, "scene", scene_uid)
                if d["status"] == "accepted"]
        return rows[0]["content"] if rows else None

    def visible_scenes(self, branch="b1"):
        return self.adapter.get_writing_hierarchy(branch)["scenes"]

    def close(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass


class SplitSceneTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_split_moves_tail_to_new_scene_and_accepts_both_halves(self):
        a, fx = self.fx.adapter, self.fx
        text = "Alpha one.\n\nBeta two tailword."
        draft = fx.accept(fx.scene["scene_uid"], text)
        offset = text.index("Beta") + len("Beta ")
        before = a.get_state_version("b1")
        result = a.split_scene_at("b1", fx.scene["scene_uid"], offset, before,
                                  reason="split at paragraph")
        self.assertEqual(a.get_state_version("b1"), before + 2)
        visible = fx.visible_scenes()
        self.assertEqual([s["scene_uid"] for s in visible],
                         [fx.scene["scene_uid"], result["new_scene_uid"],
                          fx.scene2["scene_uid"], fx.scene3["scene_uid"]])
        self.assertEqual([s["scene_number"] for s in visible], [1, 2, 3, 4])
        self.assertEqual([s["order_index"] for s in visible], [0, 1, 2, 3])
        self.assertEqual(fx.accepted_content(fx.scene["scene_uid"]),
                         "Alpha one.\n\nBeta")
        self.assertEqual(fx.accepted_content(result["new_scene_uid"]),
                         "two tailword.")
        head = [d for d in a.list_drafts("b1", "scene", fx.scene["scene_uid"])
                if d["draft_uid"] == result["head_draft_uid"]][0]
        self.assertEqual(head["parent_draft_uid"], draft["draft_uid"])
        self.assertEqual(head["status"], "accepted")
        tail = [d for d in a.list_drafts("b1", "scene", result["new_scene_uid"])
                if d["draft_uid"] == result["tail_draft_uid"]][0]
        self.assertIsNone(tail["parent_draft_uid"])
        self.assertEqual(tail["status"], "accepted")
        old = [d for d in a.list_drafts("b1", "scene", fx.scene["scene_uid"])
               if d["draft_uid"] == draft["draft_uid"]][0]
        self.assertEqual(old["status"], "archived")
        self.assertEqual(old["content"], text)
        audits = a.db.query(
            "SELECT object_uid,action,reason FROM writing_audit "
            "WHERE branch_uid='b1' AND action='scene_split' ORDER BY created_at")
        self.assertEqual(len(audits), 2)
        self.assertEqual({r["object_uid"] for r in audits},
                         {fx.scene["scene_uid"], result["new_scene_uid"]})
        self.assertTrue(all(r["reason"] == "split at paragraph" for r in audits))

    def test_split_title_override_and_inherited_pov(self):
        a, fx = self.fx.adapter, self.fx
        text = "Head part. Tail part."
        fx.accept(fx.scene["scene_uid"], text)
        a.update_writing_metadata("b1", "scene", fx.scene["scene_uid"],
                                  {"pov_uid": "chr_mara"}, a.get_state_version("b1"))
        result = a.split_scene_at("b1", fx.scene["scene_uid"], text.index("Tail"),
                                  a.get_state_version("b1"), reason="split",
                                  title="Climax")
        self.assertEqual(result["scene"]["title"], "Climax")
        self.assertEqual(result["scene"]["pov_uid"], "chr_mara")

    def test_split_refuses_bad_inputs_without_writing(self):
        a, fx = self.fx.adapter, self.fx
        text = "Alpha one.\n\nBeta two."
        fx.accept(fx.scene["scene_uid"], text)
        before = a.get_state_version("b1")
        for kwargs in (
                dict(split_offset=0, reason="x"),
                dict(split_offset=len(text), reason="x"),
                dict(split_offset=3.5, reason="x"),
                dict(split_offset=True, reason="x"),
                dict(split_offset=text.index("Beta"), reason=""),
                dict(split_offset=text.index("Beta"), reason="  ")):
            with self.assertRaises(StorageError):
                a.split_scene_at("b1", fx.scene["scene_uid"],
                                 expected_version=before, **kwargs)
        with self.assertRaises(StorageError):
            a.split_scene_at("b1", fx.scene2["scene_uid"], 5, before, reason="x")
        with self.assertRaises(StorageError):
            a.split_scene_at("b1", "no-such-scene", 5, before, reason="x")
        self.assertEqual(a.get_state_version("b1"), before)
        self.assertEqual(len(fx.visible_scenes()), 3)
        self.assertEqual(fx.accepted_content(fx.scene["scene_uid"]), text)
        self.assertEqual(
            a.db.query("SELECT COUNT(*) AS n FROM writing_audit "
                       "WHERE action='scene_split'")[0]["n"], 0)

    def test_split_version_conflict_writes_nothing(self):
        a, fx = self.fx.adapter, self.fx
        text = "Alpha one. Beta two."
        fx.accept(fx.scene["scene_uid"], text)
        before = a.get_state_version("b1")
        with self.assertRaises(VersionConflict):
            a.split_scene_at("b1", fx.scene["scene_uid"], text.index("Beta"),
                             before + 3, reason="conflict")
        self.assertEqual(a.get_state_version("b1"), before)
        self.assertEqual(len(fx.visible_scenes()), 3)
        self.assertEqual(fx.accepted_content(fx.scene["scene_uid"]), text)
        self.assertEqual(
            a.db.query("SELECT COUNT(*) AS n FROM writing_audit "
                       "WHERE action='scene_split'")[0]["n"], 0)


class MergeSceneTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_merge_concatenates_and_hides_previous_in_this_branch_only(self):
        a, fx = self.fx.adapter, self.fx
        fx.accept(fx.scene["scene_uid"], "First part.")
        second = fx.accept(fx.scene2["scene_uid"], "Second part.")
        before = a.get_state_version("b1")
        result = a.merge_scene_with_previous(
            "b1", fx.scene2["scene_uid"], before, reason="join scenes")
        self.assertEqual(a.get_state_version("b1"), before + 2)
        self.assertEqual(result["previous_scene_uid"], fx.scene["scene_uid"])
        self.assertEqual(fx.accepted_content(fx.scene2["scene_uid"]),
                         "First part.\n\nSecond part.")
        merged = [d for d in a.list_drafts("b1", "scene", fx.scene2["scene_uid"])
                  if d["draft_uid"] == result["merged_draft_uid"]][0]
        self.assertEqual(merged["parent_draft_uid"], second["draft_uid"])
        self.assertEqual(merged["status"], "accepted")
        self.assertEqual([s["scene_uid"] for s in fx.visible_scenes("b1")],
                         [fx.scene2["scene_uid"], fx.scene3["scene_uid"]])
        self.assertEqual([s["scene_uid"] for s in fx.visible_scenes("other")],
                         [fx.scene["scene_uid"], fx.scene2["scene_uid"],
                          fx.scene3["scene_uid"]])
        row = a.db.query("SELECT COUNT(*) AS n FROM writing_scenes WHERE scene_uid=?",
                         (fx.scene["scene_uid"],))[0]
        self.assertEqual(row["n"], 1)
        audits = a.db.query(
            "SELECT object_uid,action,reason FROM writing_audit "
            "WHERE branch_uid='b1' AND action='scene_merge' ORDER BY created_at")
        self.assertEqual(len(audits), 2)
        self.assertEqual({r["object_uid"] for r in audits},
                         {fx.scene["scene_uid"], fx.scene2["scene_uid"]})
        self.assertTrue(all(r["reason"] == "join scenes" for r in audits))

    def test_merge_first_scene_and_missing_accepted_refused(self):
        a, fx = self.fx.adapter, self.fx
        fx.accept(fx.scene["scene_uid"], "First part.")
        before = a.get_state_version("b1")
        with self.assertRaises(StorageError):
            a.merge_scene_with_previous("b1", fx.scene["scene_uid"], before, reason="x")
        with self.assertRaises(StorageError):
            a.merge_scene_with_previous("b1", fx.scene2["scene_uid"], before, reason="x")
        fx.accept(fx.scene2["scene_uid"], "Second part.")
        with self.assertRaises(StorageError):
            a.merge_scene_with_previous(
                "b1", fx.scene2["scene_uid"], a.get_state_version("b1"), reason="")
        self.assertEqual(len(fx.visible_scenes()), 3)

    def test_merge_version_conflict_writes_nothing(self):
        a, fx = self.fx.adapter, self.fx
        fx.accept(fx.scene["scene_uid"], "First part.")
        fx.accept(fx.scene2["scene_uid"], "Second part.")
        before = a.get_state_version("b1")
        with self.assertRaises(VersionConflict):
            a.merge_scene_with_previous("b1", fx.scene2["scene_uid"], before + 3,
                                        reason="conflict")
        self.assertEqual(a.get_state_version("b1"), before)
        self.assertEqual(len(fx.visible_scenes()), 3)
        self.assertEqual(fx.accepted_content(fx.scene2["scene_uid"]), "Second part.")

    def test_merged_scene_disappears_from_timeline_context_and_compile(self):
        a, fx = self.fx.adapter, self.fx
        fx.accept(fx.scene["scene_uid"], "First part.")
        fx.accept(fx.scene2["scene_uid"], "Second part tailword.")
        fx.accept(fx.scene3["scene_uid"], "Third part.")
        a.merge_scene_with_previous("b1", fx.scene2["scene_uid"],
                                    a.get_state_version("b1"), reason="join")
        timeline = a.get_scene_timeline("b1", fx.chapter["chapter_uid"])
        self.assertEqual([s["scene_uid"] for s in timeline["scenes"]],
                         [fx.scene2["scene_uid"], fx.scene3["scene_uid"]])
        ctx = a.build_writing_context("b1", object_type="scene",
                                      object_uid=fx.scene3["scene_uid"],
                                      budget=6000, scene_window=3)
        window_blocks = [b for b in ctx["blocks"]
                         if b.get("rec_type") == "writing_scene_index"]
        self.assertTrue(window_blocks)
        self.assertNotIn(fx.scene["scene_uid"], window_blocks[0]["now_value"])
        model = a.compile_branch("b1")
        scene_texts = [(s["scene_uid"], s["content"])
                       for book in model["books"] for ch in book["chapters"]
                       for s in ch["scenes"]]
        self.assertEqual([u for u, _ in scene_texts],
                         [fx.scene2["scene_uid"], fx.scene3["scene_uid"]])
        self.assertEqual(scene_texts[0][1], "First part.\n\nSecond part tailword.")
        # FTS: the hidden scene's accepted draft was archived in this branch,
        # so its text matches only through the merged draft (this scene),
        # never as a hit attributed to the hidden scene itself.
        hits = a.search_narrative("b1", "First")
        self.assertEqual([h["parent_uid"] for h in hits], [fx.scene2["scene_uid"]])
        self.assertTrue(a.search_narrative("b1", "tailword"))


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


class SplitMergeHttpTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()
        from novelforge_runtime.web import create_server
        self.server = create_server(self.fx.adapter, _Runtime(), port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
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

    def _payload(self, action, scene_uid, **extra):
        payload = {
            "branch_uid": "b1", "target_type": "scene",
            "target_uid": scene_uid,
            "expected_version": self.fx.adapter.get_state_version("b1"),
            "action": action, "reason": "author split/merge",
        }
        payload.update(extra)
        return payload

    def test_split_over_http(self):
        a, fx = self.fx.adapter, self.fx
        text = "Alpha one. Beta two."
        fx.accept(fx.scene["scene_uid"], text)
        before = a.get_state_version("b1")
        status, data = self._post(self._payload(
            "split_scene", fx.scene["scene_uid"],
            split_offset=text.index("Beta")))
        self.assertEqual(status, 200)
        self.assertEqual(data["state_version"], before + 2)
        self.assertTrue(data["result"]["new_scene_uid"])
        self.assertEqual(fx.accepted_content(fx.scene["scene_uid"]), "Alpha one.")
        self.assertEqual(
            fx.accepted_content(data["result"]["new_scene_uid"]), "Beta two.")

    def test_merge_over_http(self):
        a, fx = self.fx.adapter, self.fx
        fx.accept(fx.scene["scene_uid"], "First part.")
        fx.accept(fx.scene2["scene_uid"], "Second part.")
        before = a.get_state_version("b1")
        status, data = self._post(self._payload(
            "merge_scene", fx.scene2["scene_uid"]))
        self.assertEqual(status, 200)
        self.assertEqual(data["state_version"], before + 2)
        self.assertEqual(fx.accepted_content(fx.scene2["scene_uid"]),
                         "First part.\n\nSecond part.")

    def test_http_requires_reason_and_valid_offset(self):
        a, fx = self.fx.adapter, self.fx
        text = "Alpha one. Beta two."
        fx.accept(fx.scene["scene_uid"], text)
        before = a.get_state_version("b1")
        for payload in (
                self._payload("split_scene", fx.scene["scene_uid"],
                              split_offset=text.index("Beta"), reason=""),
                self._payload("split_scene", fx.scene["scene_uid"],
                              split_offset=0),
                self._payload("split_scene", fx.scene["scene_uid"],
                              split_offset="soon"),
                self._payload("split_scene", fx.scene["scene_uid"],
                              split_offset=True),
                self._payload("merge_scene", fx.scene2["scene_uid"], reason="")):
            status, _ = self._post(payload, expect_error=True)
            self.assertEqual(status, 400, payload)
        # Merging the first scene is refused by the adapter (422), still a
        # clean rejection with nothing written.
        status, _ = self._post(self._payload("merge_scene", fx.scene["scene_uid"]),
                               expect_error=True)
        self.assertEqual(status, 422)
        self.assertEqual(a.get_state_version("b1"), before)
        self.assertEqual(len(fx.visible_scenes()), 3)

    def test_static_module_delivery(self):
        with urlopen(self.base + "/modules/scenesplitmerge.js", timeout=3) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("createSceneSplitMergeFeature",
                          resp.read().decode("utf-8"))


if __name__ == "__main__":
    unittest.main()

