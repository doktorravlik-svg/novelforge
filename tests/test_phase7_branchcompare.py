"""Phase 7 slice 6: Cross-Branch Compare backend contract (Plan.md p. 335).

The feature itself is client-side (web/diff.js token diff + modules/
branchcompare.js rendering), so this file pins the backend invariants it
relies on — no new endpoint, no schema change:

* a fork copies accepted drafts into the child branch under the SAME
  scene_uid (only draft_uids are remapped), so matching accepted texts by
  target_uid across branches is exact;
* the two branches then diverge independently: accepting new text in the
  child never touches the parent branch;
* the pick-merge apply path creates ONE new child Candidate in the current
  branch via POST /api/drafts/manual (parent = current accepted draft):
  the accepted pointer does not move, both source versions stay immutable,
  and a parent draft from the other branch is refused.
"""
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter import Adapter
from novelforge_adapter.common import StorageError

REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [],
    "fields": {"character.name": "mutable", "location.name": "mutable"},
}

TEXT_A = "Opening.\nBrave knight enters.\nMiddle stays.\nOld ending."
TEXT_B = "Opening.\nNew knight enters.\nMiddle stays.\nFresh ending."
MERGED = "Opening.\nNew knight enters.\nMiddle stays.\nOld ending."


class _Fixture:
    def __init__(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.adapter = Adapter(self.path, REGISTRY)
        a = self.adapter
        a.ensure_branch("b1", "story-1", "chat-1")
        self.project = a.create_writing_object("b1", "project", "Novel")
        self.book = a.create_writing_object(
            "b1", "book", "Book 1", parent_uid=self.project["project_uid"])
        self.chapter = a.create_writing_object(
            "b1", "chapter", "Chapter 1", parent_uid=self.book["book_uid"])
        self.scene = a.create_writing_object(
            "b1", "scene", "Opening", parent_uid=self.chapter["chapter_uid"])
        self.scene_uid = self.scene["scene_uid"]

    def accept(self, branch, body, parent=None):
        a = self.adapter
        draft = a.create_draft(branch, "scene", self.scene_uid, body,
                               a.get_state_version(branch),
                               source_type="manual", parent_draft_uid=parent)
        a.accept_draft(branch, "scene", self.scene_uid, draft["draft_uid"],
                       a.get_state_version(branch))
        return draft

    def accepted(self, branch):
        rows = [d for d in self.adapter.list_drafts(branch, "scene", self.scene_uid)
                if d["status"] == "accepted"]
        return rows[0] if rows else None

    def fork_with_divergence(self):
        """b1 accepts TEXT_A; fork b2 inherits it; b2 then accepts TEXT_B."""
        a = self.adapter
        base = self.accept("b1", TEXT_A)
        a.ensure_branch("b2", "story-1", "chat-2", parent="b1")
        diverged = self.accept("b2", TEXT_B, parent=self.accepted("b2")["draft_uid"])
        return base, diverged

    def close(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass
class ForkDivergenceTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_fork_copies_accepted_under_same_scene_uid_and_branches_diverge(self):
        fx = self.fx
        base, diverged = fx.fork_with_divergence()
        a_acc = fx.accepted("b1")
        b_acc = fx.accepted("b2")
        self.assertEqual(a_acc["draft_uid"], base["draft_uid"])
        self.assertEqual(a_acc["content"], TEXT_A)
        self.assertEqual(a_acc["scene_uid"], fx.scene_uid)
        self.assertEqual(b_acc["draft_uid"], diverged["draft_uid"])
        self.assertEqual(b_acc["content"], TEXT_B)
        self.assertEqual(b_acc["scene_uid"], fx.scene_uid)
        # Fork remapped draft UIDs; the child baseline is a distinct row.
        self.assertNotEqual(b_acc["parent_draft_uid"], base["draft_uid"])
        child_baseline = [d for d in fx.adapter.list_drafts("b2", "scene", fx.scene_uid)
                          if d["content"] == TEXT_A]
        self.assertEqual(len(child_baseline), 1)
        self.assertEqual(child_baseline[0]["status"], "archived")
        # Parent branch was not touched by the child divergence.
        self.assertEqual(fx.accepted("b1")["content"], TEXT_A)

    def test_pick_merge_creates_child_candidate_without_moving_accepted(self):
        fx = self.fx
        fx.fork_with_divergence()
        a = fx.adapter
        acc_b1 = fx.accepted("b1")
        before_version = a.get_state_version("b1")
        candidate = a.create_draft(
            "b1", "scene", fx.scene_uid, MERGED, before_version,
            source_type="revision", parent_draft_uid=acc_b1["draft_uid"],
            reason="picked theirs paragraph 2 from b2")
        # Accepted pointer and both source texts are unchanged.
        self.assertEqual(fx.accepted("b1")["draft_uid"], acc_b1["draft_uid"])
        self.assertEqual(fx.accepted("b1")["content"], TEXT_A)
        self.assertEqual(fx.accepted("b2")["content"], TEXT_B)
        self.assertEqual(candidate["status"], "candidate")
        self.assertEqual(candidate["parent_draft_uid"], acc_b1["draft_uid"])
        self.assertEqual(candidate["content"], MERGED)
        self.assertEqual(a.get_state_version("b1"), before_version + 1)
        audits = a.db.query(
            "SELECT action FROM writing_audit WHERE branch_uid='b1' "
            "AND draft_uid=? AND action='patch_created'", (candidate["draft_uid"],))
        self.assertEqual(len(audits), 1)

    def test_cross_branch_parent_draft_is_refused(self):
        fx = self.fx
        fx.fork_with_divergence()
        a = fx.adapter
        foreign_parent = fx.accepted("b2")["draft_uid"]
        before_version = a.get_state_version("b1")
        with self.assertRaises(StorageError):
            a.create_draft("b1", "scene", fx.scene_uid, MERGED, before_version,
                           source_type="revision",
                           parent_draft_uid=foreign_parent)
        self.assertEqual(a.get_state_version("b1"), before_version)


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
class BranchCompareHttpTests(unittest.TestCase):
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

    def _get(self, path):
        with urlopen(self.base + path, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def _post(self, path, payload, expect_error=False):
        req = Request(self.base + path,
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

    def test_accepted_texts_match_by_target_uid_across_branches(self):
        fx = self.fx
        fx.fork_with_divergence()
        found = {}
        for branch in ("b1", "b2"):
            qs = urlencode({"branch_uid": branch, "target_type": "scene",
                            "target_uid": fx.scene_uid})
            status, data = self._get("/api/drafts?" + qs)
            self.assertEqual(status, 200)
            accepted = [d for d in data["drafts"] if d["status"] == "accepted"]
            self.assertEqual(len(accepted), 1, (branch, data["drafts"]))
            found[branch] = accepted[0]
            self.assertEqual(accepted[0]["scene_uid"], fx.scene_uid)
        self.assertEqual(found["b1"]["content"], TEXT_A)
        self.assertEqual(found["b2"]["content"], TEXT_B)

    def test_manual_child_candidate_over_http_keeps_accepted_pointer(self):
        fx = self.fx
        fx.fork_with_divergence()
        acc_b1 = fx.accepted("b1")
        payload = {
            "branch_uid": "b1", "target_type": "scene",
            "target_uid": fx.scene_uid, "content": MERGED,
            "parent_draft_uid": acc_b1["draft_uid"],
            "reason": "picked theirs paragraph 2 from b2",
        }
        status, data = self._post("/api/drafts/manual", payload)
        self.assertEqual(status, 201, data)
        draft = data["draft"]
        self.assertEqual(draft["status"], "candidate")
        self.assertEqual(draft["source_type"], "revision")
        self.assertEqual(draft["parent_draft_uid"], acc_b1["draft_uid"])
        self.assertEqual(draft["content"], MERGED)
        # The accepted manuscript and the other branch did not move.
        self.assertEqual(fx.accepted("b1")["draft_uid"], acc_b1["draft_uid"])
        self.assertEqual(fx.accepted("b1")["content"], TEXT_A)
        self.assertEqual(fx.accepted("b2")["content"], TEXT_B)

    def test_static_module_delivery(self):
        with urlopen(self.base + "/modules/branchcompare.js", timeout=3) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("createBranchCompareFeature",
                          resp.read().decode("utf-8"))


if __name__ == "__main__":
    unittest.main()


