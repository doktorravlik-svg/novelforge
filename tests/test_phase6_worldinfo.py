"""Phase 6 slice 5: SillyTavern World Info + Author's Note compatibility."""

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
from novelforge_runtime.worldinfo import (
    build_world_info_export, normalize_world_info, parse_world_info,
    preview_world_info)

REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [],
    "fields": {"character.name": "mutable", "location.name": "mutable"},
}

LOREBOOK = {
    "name": "Test Book", "scanDepth": 2, "tokenBudget": 300, "fooTop": 1,
    "entries": {
        "0": {"uid": 0, "key": ["Alice"], "content": "Alice guards the gate.",
              "constant": True, "customField": 42, "probability": 50},
        "1": {"uid": 1, "key": ["Bob"], "content": "Bob left the city.",
              "disable": True},
        "2": {"uid": 2, "key": ["Gate"], "keysecondary": ["night"],
              "content": "The gate closes at night.", "selective": True,
              "selectiveLogic": 0},
    },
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

    def close(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass


class MapperTests(unittest.TestCase):
    def test_roundtrip_preserves_unknown_and_ignored(self):
        normalized, report = parse_world_info(LOREBOOK)
        self.assertEqual(report["entry_count"], 3)
        self.assertEqual(report["unknown_top_level_fields"], ["fooTop"])
        self.assertIn("customField", report["entries"][0]["unknown_fields"])
        self.assertIn("probability", report["entries"][0]["ignored_fields"])
        exported = build_world_info_export(normalized)
        self.assertEqual(exported["entries"]["0"]["content"],
                         "Alice guards the gate.")
        self.assertEqual(exported["entries"]["0"]["customField"], 42)
        self.assertEqual(exported["entries"]["0"]["probability"], 50)
        self.assertEqual(exported["fooTop"], 1)
        self.assertEqual(exported["scanDepth"], 2)
        self.assertEqual(exported["tokenBudget"], 300)

    def test_duplicate_uid_renumbered(self):
        book = {"entries": [{"uid": 0, "content": "One."},
                            {"uid": 0, "content": "Two."}]}
        normalized, report = parse_world_info(book)
        self.assertEqual([e["uid"] for e in normalized["entries"]], [0, 1])
        self.assertTrue(any("duplicate" in w for w in report["warnings"]))

    def test_missing_content_rejected(self):
        with self.assertRaises(ValueError):
            normalize_world_info({"entries": {"0": {"uid": 0, "key": ["x"]}}})

    def test_bare_list_and_json_string_accepted(self):
        normalized = normalize_world_info([{"uid": 3, "content": "Solo."}])
        self.assertEqual(normalized["entries"][0]["uid"], 3)
        self.assertEqual(len(normalized["entries"]), 1)
        normalized2 = normalize_world_info(json.dumps(LOREBOOK))
        self.assertEqual(normalized2["name"], "Test Book")
        preview = preview_world_info(LOREBOOK)
        self.assertEqual(preview["entry_count"], 3)
        self.assertNotIn("Alice guards", json.dumps(preview))


class StorageActivationTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_store_via_project_metadata_once(self):
        a = self.fx.adapter
        before = a.get_state_version("b1")
        normalized = normalize_world_info(LOREBOOK)
        a.update_project_metadata("b1", {"world_info": normalized}, before)
        self.assertEqual(a.get_state_version("b1"), before + 1)
        stored = a.resolve_world_info("b1")
        self.assertIsNotNone(stored)
        self.assertEqual(stored["name"], "Test Book")
        self.assertEqual(len(stored["entries"]), 3)

    def test_version_conflict_writes_nothing(self):
        a = self.fx.adapter
        before = a.get_state_version("b1")
        normalized = normalize_world_info(LOREBOOK)
        with self.assertRaises(VersionConflict):
            a.update_project_metadata("b1", {"world_info": normalized}, before + 9)
        self.assertIsNone(a.resolve_world_info("b1"))
        self.assertEqual(a.get_state_version("b1"), before)

    def test_activation_constant_and_keywords(self):
        a = self.fx.adapter
        before = a.get_state_version("b1")
        a.update_project_metadata(
            "b1", {"world_info": normalize_world_info(LOREBOOK)}, before)
        a.db.exec(
            "INSERT INTO scene_state (scene_uid, branch_uid, region, location, when_day, "
            "goal, present, payload, updated_at, lifecycle_state) "
            "VALUES ('sc-1', 'b1', 'North', 'Gate', 'Day 1', 'watch', 'Alice', ?, 1, 'active')",
            (json.dumps({"location": "Gate", "note": "night watch"}),))
        ctx = a.build_context("b1", "Alice", ["Alice"], budget=5000)
        texts = [b.get("now_value", "") for b in ctx["blocks"]
                 if b.get("rec_type") == "world_info"]
        self.assertIn("Alice guards the gate.", texts)
        self.assertIn("The gate closes at night.", texts)
        self.assertNotIn("Bob left the city.", texts)

    def test_author_note_save_resolve_clear(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        version = a.get_state_version("b1")
        a.save_author_note("b1", "scene", scene_uid,
                           {"text": "Always past-tense.", "depth": 2,
                            "role": "user"}, version)
        self.assertEqual(a.get_state_version("b1"), version + 1)
        note = a.resolve_author_note("b1", "scene", scene_uid)
        self.assertEqual(note, {"text": "Always past-tense.", "depth": 2,
                                "role": "user"})
        version = a.get_state_version("b1")
        a.save_author_note("b1", "scene", scene_uid, None, version)
        self.assertIsNone(a.resolve_author_note("b1", "scene", scene_uid))

    def test_author_note_invalid_rejected(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        version = a.get_state_version("b1")
        for bad in ({"text": "  "}, {"text": "x", "depth": 9},
                    {"text": "x", "role": "assistant"},
                    {"text": "x" * 4001}):
            with self.assertRaises(Exception):
                a.save_author_note("b1", "scene", scene_uid, bad, version)
        self.assertIsNone(a.resolve_author_note("b1", "scene", scene_uid))



class _Client:
    provider_name = "mock-provider"

    def __init__(self):
        self.messages = None
        self.diagnostics = None

    def health(self):
        return {"model": "mock"}

    def chat(self, messages, model=None, profile=None, **kwargs):
        self.messages = messages
        return "Mock prose."


class _Runtime:
    def __init__(self):
        self.client = _Client()
        self.model = "mock-model"
        self.profile_name = "custom"

    def cancel_generation(self, request_uid):
        return False


class WorldInfoHttpTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()
        self.runtime = _Runtime()
        from novelforge_runtime.web import create_server
        self.server = create_server(self.fx.adapter, self.runtime, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.fx.close()

    def _post(self, payload, path="/api/world-info", expect_error=False):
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

    def _get(self, path):
        with urlopen(self.base + path, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_preview_is_read_only(self):
        before = self.fx.adapter.get_state_version("b1")
        status, data = self._post({
            "branch_uid": "b1", "action": "preview", "lorebook": LOREBOOK,
            "source_name": "book.json"})
        self.assertEqual(status, 200)
        self.assertEqual(data["preview"]["entry_count"], 3)
        self.assertEqual(self.fx.adapter.get_state_version("b1"), before)
        self.assertIsNone(self.fx.adapter.resolve_world_info("b1"))

    def test_confirm_stores_and_export_roundtrips(self):
        before = self.fx.adapter.get_state_version("b1")
        status, data = self._post({
            "branch_uid": "b1", "action": "confirm", "lorebook": LOREBOOK,
            "source_name": "book.json",
            "expected_version": before, "reason": "author import"})
        self.assertEqual(status, 200)
        self.assertEqual(data["state_version"], before + 1)
        self.assertEqual(len(data["world_info"]["entries"]), 3)
        status, data = self._get("/api/world-info?branch_uid=b1")
        self.assertEqual(status, 200)
        self.assertEqual(data["world_info"]["name"], "Test Book")
        status, data = self._post({"branch_uid": "b1", "action": "export"})
        self.assertEqual(status, 200)
        self.assertEqual(data["entries"]["0"]["customField"], 42)
        self.assertEqual(data["entries"]["0"]["content"],
                         "Alice guards the gate.")

    def test_confirm_requires_version_and_reason(self):
        bad = [
            {"branch_uid": "b1", "action": "confirm", "lorebook": LOREBOOK,
             "reason": "x"},
            {"branch_uid": "b1", "action": "confirm", "lorebook": LOREBOOK,
             "expected_version": 0},
            {"branch_uid": "b1", "action": "confirm", "lorebook": LOREBOOK,
             "expected_version": True, "reason": "x"},
            {"branch_uid": "b1", "action": "delete", "lorebook": LOREBOOK},
            {"branch_uid": "b1", "action": "preview"},
            {"action": "preview", "lorebook": LOREBOOK},
        ]
        for payload in bad:
            status, _ = self._post(payload, expect_error=True)
            self.assertEqual(status, 400, payload)

    def test_export_without_stored_is_404(self):
        status, _ = self._post({"branch_uid": "b1", "action": "export"},
                               expect_error=True)
        self.assertEqual(status, 404)

    def test_author_note_http_save_and_clear(self):
        scene_uid = self.fx.scene["scene_uid"]
        version = self.fx.adapter.get_state_version("b1")
        status, data = self._post({
            "branch_uid": "b1", "target_type": "scene",
            "target_uid": scene_uid, "expected_version": version,
            "action": "author_note",
            "author_note": {"text": "Never break POV.", "depth": 0,
                            "role": "system"}}, path="/api/writing/save")
        self.assertEqual(status, 200)
        note = self.fx.adapter.resolve_author_note("b1", "scene", scene_uid)
        self.assertEqual(note["text"], "Never break POV.")
        version = self.fx.adapter.get_state_version("b1")
        status, data = self._post({
            "branch_uid": "b1", "target_type": "scene",
            "target_uid": scene_uid, "expected_version": version,
            "action": "author_note", "author_note": None},
            path="/api/writing/save")
        self.assertEqual(status, 200)
        self.assertIsNone(
            self.fx.adapter.resolve_author_note("b1", "scene", scene_uid))

    def test_worldinfo_module_is_served(self):
        with urlopen(self.base + "/modules/worldinfo.js", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            body = resp.read().decode("utf-8")
        self.assertIn("createWorldInfoFeature", body)



class RuntimeAuthorNoteTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_author_note_injected_as_last_message(self):
        a = self.fx.adapter
        scene_uid = self.fx.scene["scene_uid"]
        version = a.get_state_version("b1")
        a.save_author_note("b1", "scene", scene_uid,
                           {"text": "Always past-tense.", "depth": 1,
                            "role": "user"}, version)
        from novelforge_runtime.runtime import NovelForgeRuntime
        client = _Client()
        core = {
            "prompts": [
                {"identifier": "base", "enabled": True, "content": "BASE"},
                {"identifier": "mode_novel_pure", "enabled": True, "content": "NOVEL"},
            ],
            "prompt_order": [
                {"identifier": "base", "enabled": True},
                {"identifier": "mode_novel_pure", "enabled": True},
            ],
        }
        runtime = NovelForgeRuntime(a, client, core, "mock-model",
                                    auto_repair_retries=0)
        try:
            runtime.generate("b1", "Write the next beat.", mode="Novel",
                             target_type="scene", target_uid=scene_uid,
                             auto_repair_retries=0)
        except Exception:
            pass
        self.assertIsNotNone(client.messages)
        last = client.messages[-1]
        self.assertEqual(last["role"], "user")
        self.assertEqual(last["content"], "Always past-tense.")


if __name__ == "__main__":
    unittest.main()

