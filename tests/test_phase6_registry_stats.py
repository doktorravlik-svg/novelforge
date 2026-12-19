"""Phase 6 tails of p. 304: entity registry + manuscript statistics.

Registry: a read-only table over the already-loaded continuity index
(no new table/backend fetch; names/aliases from index items).
Statistics: branch volume + compile gaps over ACCEPTED text only,
as a preview before Compile (read-only; never a separate page).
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
        a.ensure_branch("b1", "story-1", "chat-1")
        self.project = a.create_writing_object("b1", "project", "Novel")
        self.book = a.create_writing_object(
            "b1", "book", "Book 1", parent_uid=self.project["project_uid"])
        self.chapter = a.create_writing_object(
            "b1", "chapter", "Chapter 1", parent_uid=self.book["book_uid"])
        self.scene = a.create_writing_object(
            "b1", "scene", "Scene 1", parent_uid=self.chapter["chapter_uid"])
        self.scene2 = a.create_writing_object(
            "b1", "scene", "Scene 2", parent_uid=self.chapter["chapter_uid"])

    def accept(self, object_uid, body):
        a = self.adapter
        draft = a.create_draft("b1", "scene", object_uid, body,
                               a.get_state_version("b1"), source_type="manual")
        a.accept_draft("b1", "scene", object_uid, draft["draft_uid"],
                       a.get_state_version("b1"))
        return draft

    def close(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass


class ManuscriptStatsTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_totals_and_gaps_over_accepted_only(self):
        a = self.fx.adapter
        self.fx.accept(self.fx.scene["scene_uid"],
                       "Alice entered the tower. She looked around.")
        # Draft-only scene must count as a compile gap, never as volume.
        a.create_draft("b1", "scene", self.fx.scene2["scene_uid"],
                       "Unaccepted words here would inflate the totals.",
                       a.get_state_version("b1"), source_type="manual")
        before = a.get_state_version("b1")
        stats = a.get_branch_manuscript_stats("b1")
        self.assertEqual(a.get_state_version("b1"), before)
        totals = stats["totals"]
        self.assertEqual(totals["scenes"], 2)
        self.assertEqual(totals["accepted_scenes"], 1)
        self.assertEqual(totals["gap_scenes"], 1)
        self.assertGreater(totals["words"], 0)
        self.assertEqual(totals["sentences"], 2)
        chapter = stats["chapters"][0]
        self.assertEqual(chapter["chapter_uid"], self.fx.chapter["chapter_uid"])
        by_uid = {s["scene_uid"]: s for s in chapter["scenes"]}
        self.assertTrue(by_uid[self.fx.scene["scene_uid"]]["has_accepted"])
        self.assertFalse(by_uid[self.fx.scene2["scene_uid"]]["has_accepted"])

    def test_unknown_branch_is_empty_not_error(self):
        stats = self.fx.adapter.get_branch_manuscript_stats("ghost")
        self.assertEqual(stats["totals"]["scenes"], 2)
        self.assertEqual(stats["totals"]["gap_scenes"], 2)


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


class ManuscriptStatsHttpTests(unittest.TestCase):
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

    def test_stats_endpoint_requires_branch(self):
        try:
            with urlopen(self.base + "/api/stats/manuscript", timeout=5) as resp:
                self.fail("expected 400, got %s" % resp.status)
        except HTTPError as exc:
            self.assertEqual(exc.code, 400)

    def test_stats_endpoint_returns_totals(self):
        self.fx.accept(self.fx.scene["scene_uid"], "One accepted sentence.")
        with urlopen(self.base + "/api/stats/manuscript?branch_uid=b1",
                     timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(data["stats"]["totals"]["accepted_scenes"], 1)
        self.assertEqual(data["stats"]["totals"]["gap_scenes"], 1)


if __name__ == "__main__":
    unittest.main()
