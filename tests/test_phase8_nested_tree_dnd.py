"""Phase 8 slice 8.1: Nested Tree DnD — chapter/scene reorder & move.

Contract: ``move_writing_object`` relocates a chapter (Book -> Chapter) or a
scene (Chapter -> Scene) inside the story-shared hierarchy in ONE transaction
with ``expected_version`` (VersionConflict leaves nothing written) and an audit
reason. The server is the authority: it validates the parent pairing and that
BOTH source and destination belong to the branch's story. ``new_index`` is the
author-visible position; every physical row of the affected parent(s) —
tombstoned (merged-away) scenes included, because the
UNIQUE(parent, order_index/number) indexes are not partial — is renumbered to
a dense physical sequence, so hidden rows keep their relative order, are
never made visible/hidden by a move, and other branches see the new shared
position. A same-visible-position move is a no-op (no bump, no audit).
HTTP goes through POST /api/writing/save action "move" (400 on bad input
shape, 409 on version conflict, 422 on adapter refusal).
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
        self.adapter.ensure_branch("alien", "story-2", "chat-3")
        self.project = self.adapter.create_writing_object("b1", "project", "Novel")
        self.book = self.adapter.create_writing_object(
            "b1", "book", "Book 1", parent_uid=self.project["project_uid"])
        self.book2 = self.adapter.create_writing_object(
            "b1", "book", "Book 2", parent_uid=self.project["project_uid"])
        self.chapter = self.adapter.create_writing_object(
            "b1", "chapter", "Chapter 1", parent_uid=self.book["book_uid"])
        self.chapter2 = self.adapter.create_writing_object(
            "b1", "chapter", "Chapter 2", parent_uid=self.book["book_uid"])
        self.scene = self.adapter.create_writing_object(
            "b1", "scene", "Opening", parent_uid=self.chapter["chapter_uid"])
        self.scene2 = self.adapter.create_writing_object(
            "b1", "scene", "Second", parent_uid=self.chapter["chapter_uid"])
        self.scene3 = self.adapter.create_writing_object(
            "b1", "scene", "Third", parent_uid=self.chapter["chapter_uid"])
        self.scene_in2 = self.adapter.create_writing_object(
            "b1", "scene", "Other chapter opening",
            parent_uid=self.chapter2["chapter_uid"])
        # A second story (foreign branch story): moves into it must be refused.
        self.alien_project = self.adapter.create_writing_object(
            "alien", "project", "Other Novel")
        self.alien_book = self.adapter.create_writing_object(
            "alien", "book", "Foreign Book",
            parent_uid=self.alien_project["project_uid"])
        self.alien_chapter = self.adapter.create_writing_object(
            "alien", "chapter", "Foreign Chapter",
            parent_uid=self.alien_book["book_uid"])

    def accept(self, scene_uid, body, branch="b1"):
        a = self.adapter
        draft = a.create_draft(branch, "scene", scene_uid, body,
                               a.get_state_version(branch), source_type="manual")
        a.accept_draft(branch, "scene", scene_uid, draft["draft_uid"],
                       a.get_state_version(branch))
        return draft

    def visible_scenes(self, branch="b1"):
        return self.adapter.get_writing_hierarchy(branch)["scenes"]

    def visible_chapters(self, branch="b1"):
        return self.adapter.get_writing_hierarchy(branch)["chapters"]

    def audit_rows(self, action):
        return self.adapter.db.query(
            "SELECT object_uid,action,before_hash,after_hash,reason,actor "
            "FROM writing_audit WHERE branch_uid='b1' AND action=? ORDER BY created_at",
            (action,))

    def close(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass


def _in_chapter(rows, chapter_uid):
    return [s for s in rows if s["chapter_uid"] == chapter_uid]


def _scene_uids(rows):
    return [s["scene_uid"] for s in rows]


class MoveObjectTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_same_parent_reorder_renumbers_and_audits(self):
        a, fx = self.fx.adapter, self.fx
        before = a.get_state_version("b1")
        result = a.move_writing_object(
            "b1", "scene", fx.scene["scene_uid"], "chapter",
            fx.chapter["chapter_uid"], 2, before, reason="restructure")
        self.assertTrue(result["moved"])
        self.assertEqual(result["old_index"], 0)
        self.assertEqual(result["new_index"], 2)
        self.assertEqual(a.get_state_version("b1"), before + 1)
        in_ch = _in_chapter(fx.visible_scenes(), fx.chapter["chapter_uid"])
        self.assertEqual(_scene_uids(in_ch),
                         [fx.scene2["scene_uid"], fx.scene3["scene_uid"],
                          fx.scene["scene_uid"]])
        self.assertEqual([s["order_index"] for s in in_ch], [0, 1, 2])
        self.assertEqual([s["scene_number"] for s in in_ch], [1, 2, 3])
        audits = fx.audit_rows("scene_moved")
        self.assertEqual(len(audits), 1)
        self.assertEqual(audits[0]["object_uid"], fx.scene["scene_uid"])
        self.assertEqual(json.loads(audits[0]["before_hash"])["index"], 0)
        self.assertEqual(json.loads(audits[0]["after_hash"])["index"], 2)
        self.assertEqual(audits[0]["reason"], "restructure")

    def test_cross_parent_scene_move_detaches_and_inserts(self):
        a, fx = self.fx.adapter, self.fx
        before = a.get_state_version("b1")
        result = a.move_writing_object(
            "b1", "scene", fx.scene["scene_uid"], "chapter",
            fx.chapter2["chapter_uid"], 0, before, reason="bridge")
        self.assertTrue(result["moved"])
        self.assertEqual(a.get_state_version("b1"), before + 1)
        visible = fx.visible_scenes()
        self.assertEqual(_scene_uids(_in_chapter(visible, fx.chapter["chapter_uid"])),
                         [fx.scene2["scene_uid"], fx.scene3["scene_uid"]])
        self.assertEqual(_scene_uids(_in_chapter(visible, fx.chapter2["chapter_uid"])),
                         [fx.scene["scene_uid"], fx.scene_in2["scene_uid"]])
        moved = [s for s in visible if s["scene_uid"] == fx.scene["scene_uid"]][0]
        self.assertEqual(moved["chapter_uid"], fx.chapter2["chapter_uid"])
        self.assertEqual(moved["order_index"], 0)
        self.assertEqual(moved["scene_number"], 1)
        audits = fx.audit_rows("scene_moved")
        self.assertEqual(json.loads(audits[0]["before_hash"])["parent_uid"],
                         fx.chapter["chapter_uid"])
        self.assertEqual(json.loads(audits[0]["after_hash"])["parent_uid"],
                         fx.chapter2["chapter_uid"])

    def test_cross_book_chapter_move(self):
        a, fx = self.fx.adapter, self.fx
        before = a.get_state_version("b1")
        result = a.move_writing_object(
            "b1", "chapter", fx.chapter["chapter_uid"], "book",
            fx.book2["book_uid"], 0, before, reason="rehome chapter")
        self.assertTrue(result["moved"])
        self.assertEqual(a.get_state_version("b1"), before + 1)
        chapters = fx.visible_chapters()
        self.assertEqual([c["chapter_uid"] for c in chapters if
                          c["book_uid"] == fx.book2["book_uid"]],
                         [fx.chapter["chapter_uid"]])
        self.assertEqual([c["chapter_uid"] for c in chapters if
                          c["book_uid"] == fx.book["book_uid"]],
                         [fx.chapter2["chapter_uid"]])
        audits = fx.audit_rows("chapter_moved")
        self.assertEqual(len(audits), 1)
        self.assertEqual(audits[0]["object_uid"], fx.chapter["chapter_uid"])

    def test_same_position_is_noop_without_bump_or_audit(self):
        a, fx = self.fx.adapter, self.fx
        before = a.get_state_version("b1")
        result = a.move_writing_object(
            "b1", "scene", fx.scene2["scene_uid"], "chapter",
            fx.chapter["chapter_uid"], 1, before, reason="restructure")
        self.assertFalse(result["moved"])
        self.assertEqual(a.get_state_version("b1"), before)
        self.assertEqual(fx.audit_rows("scene_moved"), [])
        self.assertEqual(_scene_uids(_in_chapter(fx.visible_scenes(),
                         fx.chapter["chapter_uid"])),
                         [fx.scene["scene_uid"], fx.scene2["scene_uid"],
                          fx.scene3["scene_uid"]])

    def test_refuses_bad_shape_and_foreign_story_without_writing(self):
        a, fx = self.fx.adapter, self.fx
        before = a.get_state_version("b1")
        ch = fx.chapter["chapter_uid"]
        cases = [
            ("scene", fx.scene["scene_uid"], "book", fx.book["book_uid"], 0),
            ("chapter", fx.chapter["chapter_uid"], "chapter", ch, 0),
            ("scene", fx.scene["scene_uid"], "chapter", ch, -1),
            ("scene", fx.scene["scene_uid"], "chapter", ch, True),
            ("scene", fx.scene["scene_uid"], "chapter",
             fx.alien_chapter["chapter_uid"], 0),
            ("chapter", fx.chapter["chapter_uid"], "book",
             fx.alien_book["book_uid"], 0),
            ("scene", fx.scene["scene_uid"], "chapter", "no-such-chapter", 0),
            ("scene", "no-such-scene", "chapter", ch, 0),
        ]
        for obj_type, obj_uid, parent_type, parent_uid, index in cases:
            with self.assertRaises(StorageError):
                a.move_writing_object("b1", obj_type, obj_uid, parent_type,
                                      parent_uid, index, before, reason="x")
        with self.assertRaises(StorageError):
            a.move_writing_object("b1", "scene", fx.scene["scene_uid"],
                                  "chapter", ch, 0, before, reason="  ")
        self.assertEqual(a.get_state_version("b1"), before)
        self.assertEqual(fx.audit_rows("scene_moved"), [])
        self.assertEqual(fx.audit_rows("chapter_moved"), [])
        self.assertEqual(_scene_uids(_in_chapter(fx.visible_scenes(),
                         fx.chapter["chapter_uid"])),
                         [fx.scene["scene_uid"], fx.scene2["scene_uid"],
                          fx.scene3["scene_uid"]])

    def test_version_conflict_writes_nothing(self):
        a, fx = self.fx.adapter, self.fx
        before = a.get_state_version("b1")
        with self.assertRaises(VersionConflict):
            a.move_writing_object(
                "b1", "scene", fx.scene["scene_uid"], "chapter",
                fx.chapter["chapter_uid"], 2, before + 3, reason="conflict")
        self.assertEqual(a.get_state_version("b1"), before)
        self.assertEqual(_scene_uids(_in_chapter(fx.visible_scenes(),
                         fx.chapter["chapter_uid"])),
                         [fx.scene["scene_uid"], fx.scene2["scene_uid"],
                          fx.scene3["scene_uid"]])
        self.assertEqual(fx.audit_rows("scene_moved"), [])

    def test_tombstoned_scene_stays_hidden_but_physically_renumbered(self):
        a, fx = self.fx.adapter, self.fx
        fx.accept(fx.scene["scene_uid"], "First part.")
        fx.accept(fx.scene2["scene_uid"], "Second part.")
        # Merge hides scene (first) in b1 only. Physical rows: scene(0,
        # tomb), scene2(1), scene3(2); scene3 is visible index 1 in b1.
        a.merge_scene_with_previous("b1", fx.scene2["scene_uid"],
                                    a.get_state_version("b1"), reason="join")
        before = a.get_state_version("b1")
        # Moving the hidden (tombstoned) scene itself must be refused.
        with self.assertRaises(StorageError):
            a.move_writing_object(
                "b1", "scene", fx.scene["scene_uid"], "chapter",
                fx.chapter["chapter_uid"], 0, before, reason="x")
        # No-op at the current visible position must not bump/audit even
        # though a hidden row sits before the visible sibling.
        result = a.move_writing_object(
            "b1", "scene", fx.scene3["scene_uid"], "chapter",
            fx.chapter["chapter_uid"], 1, before, reason="x")
        self.assertFalse(result["moved"])
        self.assertEqual(a.get_state_version("b1"), before)
        # Real reorder: scene3 to the front. The tombstoned row keeps its
        # relative physical order among hidden rows; it stays hidden in b1
        # and visible in the sibling branch "other".
        result = a.move_writing_object(
            "b1", "scene", fx.scene3["scene_uid"], "chapter",
            fx.chapter["chapter_uid"], 0, before, reason="promote")
        self.assertTrue(result["moved"])
        self.assertEqual(a.get_state_version("b1"), before + 1)
        self.assertEqual(_scene_uids(_in_chapter(fx.visible_scenes("b1"),
                         fx.chapter["chapter_uid"])),
                         [fx.scene3["scene_uid"], fx.scene2["scene_uid"]])
        # In the sibling branch the tombstoned row is still visible, right
        # after the promoted scene (the mover lands before the first visible
        # sibling in b1, which is scene2).
        self.assertEqual(_scene_uids(_in_chapter(fx.visible_scenes("other"),
                         fx.chapter["chapter_uid"])),
                         [fx.scene["scene_uid"], fx.scene3["scene_uid"],
                          fx.scene2["scene_uid"]])
        rows = a.db.query(
            "SELECT scene_uid,order_index,scene_number FROM writing_scenes "
            "WHERE chapter_uid=? ORDER BY order_index",
            (fx.chapter["chapter_uid"],))
        self.assertEqual([r["order_index"] for r in rows], [0, 1, 2])
        self.assertEqual([r["scene_number"] for r in rows], [1, 2, 3])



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


class MoveHttpTests(unittest.TestCase):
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

    def _payload(self, target_type, target_uid, **extra):
        payload = {
            "branch_uid": "b1", "target_type": target_type,
            "target_uid": target_uid,
            "expected_version": self.fx.adapter.get_state_version("b1"),
            "action": "move", "reason": "author restructure",
        }
        payload.update(extra)
        return payload

    def test_move_over_http(self):
        a, fx = self.fx.adapter, self.fx
        before = a.get_state_version("b1")
        status, data = self._post(self._payload(
            "scene", fx.scene["scene_uid"],
            new_parent_uid=fx.chapter["chapter_uid"], new_index=2))
        self.assertEqual(status, 200)
        self.assertEqual(data["state_version"], before + 1)
        self.assertTrue(data["result"]["moved"])

    def test_move_http_validation_and_conflict(self):
        a, fx = self.fx.adapter, self.fx
        before = a.get_state_version("b1")
        ch = fx.chapter["chapter_uid"]
        for payload in (
                self._payload("scene", fx.scene["scene_uid"], reason=""),
                self._payload("scene", fx.scene["scene_uid"],
                              new_parent_uid=ch, new_index=-1),
                self._payload("scene", fx.scene["scene_uid"],
                              new_parent_uid=ch, new_index=True),
                self._payload("scene", fx.scene["scene_uid"],
                              new_parent_uid=ch, new_index="first"),
                self._payload("scene", fx.scene["scene_uid"], new_index=0),
                self._payload("scene", fx.scene["scene_uid"],
                              new_parent_uid="  ", new_index=0)):
            status, _ = self._post(payload, expect_error=True)
            self.assertEqual(status, 400, payload)
        # Version conflict -> 409, nothing written.
        payload = self._payload("scene", fx.scene["scene_uid"],
                                new_parent_uid=ch, new_index=2)
        payload["expected_version"] = before + 9
        status, _ = self._post(payload, expect_error=True)
        self.assertEqual(status, 409)
        # Foreign destination -> adapter refusal 422.
        status, _ = self._post(self._payload(
            "scene", fx.scene["scene_uid"],
            new_parent_uid=fx.alien_chapter["chapter_uid"], new_index=0),
            expect_error=True)
        self.assertEqual(status, 422)
        self.assertEqual(a.get_state_version("b1"), before)
        self.assertEqual(fx.audit_rows("scene_moved"), [])


if __name__ == "__main__":
    unittest.main()

