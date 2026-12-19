"""Phase 6 slice 4: manuscript Import (/api/import, importer, adapter batch)."""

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
from novelforge_runtime.importer import (
    parse_manuscript, preview_manuscript)
from novelforge_runtime.web import create_server

REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [],
    "fields": {"character.name": "mutable", "location.name": "mutable"},
}

SAMPLE = ("Preamble text.\n\n# Глава 1\nIntro body.\n\n***\n\n"
          "## Сцена 1\nScene body.\n")


class _Fixture:
    def __init__(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.adapter = Adapter(self.path, REGISTRY)
        self.adapter.ensure_branch("b1", "story-1", "chat-1")

    def close(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass


class ParserTests(unittest.TestCase):
    def test_headings_split_and_separator(self):
        parts = parse_manuscript(SAMPLE)
        self.assertEqual([p["title"] for p in parts],
                         ["", "Глава 1", "Сцена 1"])
        self.assertEqual(parts[1]["heading_level"], 1)
        self.assertEqual(parts[2]["heading_level"], 2)
        self.assertIn("# Глава 1", parts[1]["content"])
        self.assertIn("Preamble text.", parts[0]["content"])
        # Text after a separator without a heading starts a new part too.
        split = parse_manuscript("# Глава\nBody one.\n\n***\n\nBody two.\n")
        self.assertEqual(len(split), 2)
        self.assertEqual(split[1]["title"], "")
        self.assertIn("Body two.", split[1]["content"])

    def test_whole_mode_single_part(self):
        parts = parse_manuscript(SAMPLE, mode="whole")
        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0]["title"], "Глава 1")
        self.assertIn("Сцена 1", parts[0]["content"])

    def test_empty_and_oversize(self):
        self.assertEqual(parse_manuscript("  \n\n "), [])
        with self.assertRaises(ValueError):
            parse_manuscript("x" * (2 * 1024 * 1024 + 1))
        with self.assertRaises(ValueError):
            parse_manuscript(SAMPLE, mode="bogus")

    def test_preview_structure_only(self):
        preview = preview_manuscript(SAMPLE)
        self.assertEqual(preview["part_count"], 3)
        self.assertEqual(preview["parts"][1]["title"], "Глава 1")
        self.assertEqual(preview["parts"][1]["first_line"], "# Глава 1")
        self.assertGreater(preview["total_chars"], 0)


class AdapterImportTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()

    def tearDown(self):
        self.fx.close()

    def test_atomic_batch_creates_import_candidates(self):
        a = self.fx.adapter
        before = a.get_state_version("b1")
        parts = parse_manuscript(SAMPLE)
        result = a.import_freeform_manuscript(
            "b1", parts, before, reason="test import",
            source_name="novel.md")
        self.assertEqual(len(result["documents"]), 3)
        self.assertEqual(len(result["drafts"]), 3)
        self.assertEqual(a.get_state_version("b1"), before + 1)
        for draft in result["drafts"]:
            self.assertEqual(draft["source_type"], "import")
            self.assertEqual(draft["status"], "candidate")
            self.assertEqual(draft["version_no"], 1)
            self.assertIsNone(draft["parent_draft_uid"])
            self.assertEqual(draft["reason"], "test import")
        docs = {d["document_uid"]: d for d in result["documents"]}
        self.assertEqual(docs[result["drafts"][1]["document_uid"]]["title"],
                         "Глава 1")
        # Mode isolation: no Scene/Chapter drafts were created.
        self.assertEqual(a.db.query(
            "SELECT COUNT(*) n FROM writing_scene_drafts")[0]["n"], 0)
        # Audit rows landed in the same transaction.
        self.assertEqual(a.db.query(
            "SELECT COUNT(*) n FROM writing_freeform_audit "
            "WHERE action='candidate_created'")[0]["n"], 3)

    def test_version_conflict_writes_nothing(self):
        a = self.fx.adapter
        parts = parse_manuscript(SAMPLE)
        before = a.get_state_version("b1")
        with self.assertRaises(VersionConflict):
            a.import_freeform_manuscript("b1", parts, before + 5,
                                         reason="stale")
        self.assertEqual(a.get_state_version("b1"), before)
        self.assertEqual(a.db.query(
            "SELECT COUNT(*) n FROM writing_freeform_documents")[0]["n"], 0)

    def test_empty_part_rejected(self):
        a = self.fx.adapter
        with self.assertRaises(Exception):
            a.import_freeform_manuscript(
                "b1", [{"title": "x", "content": "  "}],
                a.get_state_version("b1"), reason="x")


class _Runtime:
    def __init__(self):
        self.client = _Client()
        self.model = "mock-model"
        self.profile_name = "custom"

    def cancel_generation(self, request_uid):
        return False


class _Client:
    provider_name = "mock-provider"

    def health(self):
        return {"model": "mock"}


class ImportHttpTests(unittest.TestCase):
    def setUp(self):
        self.fx = _Fixture()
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

    def _post(self, payload, path="/api/import", expect_error=False):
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

    def test_preview_is_read_only(self):
        before = self.fx.adapter.get_state_version("b1")
        status, data = self._post({
            "branch_uid": "b1", "action": "preview", "mode": "headings",
            "text": SAMPLE, "source_name": "novel.md"})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["preview"]["part_count"], 3)
        self.assertEqual(data["state_version"], before)
        self.assertEqual(self.fx.adapter.get_state_version("b1"), before)
        self.assertEqual(self.fx.adapter.db.query(
            "SELECT COUNT(*) n FROM writing_freeform_documents")[0]["n"], 0)

    def test_confirm_creates_candidates_and_advances_once(self):
        before = self.fx.adapter.get_state_version("b1")
        status, data = self._post({
            "branch_uid": "b1", "action": "confirm", "mode": "headings",
            "text": SAMPLE, "source_name": "novel.md",
            "expected_version": before, "reason": "author import"})
        self.assertEqual(status, 201)
        self.assertEqual(len(data["import"]["drafts"]), 3)
        self.assertEqual(data["state_version"], before + 1)
        self.assertEqual(self.fx.adapter.get_state_version("b1"), before + 1)
        docs = self.fx.adapter.list_freeform_documents("b1")
        self.assertEqual(len(docs), 3)

    def test_confirm_requires_version_and_reason(self):
        bad = [
            {"branch_uid": "b1", "action": "confirm", "text": SAMPLE,
             "reason": "x"},
            {"branch_uid": "b1", "action": "confirm", "text": SAMPLE,
             "expected_version": 0},
            {"branch_uid": "b1", "action": "confirm", "text": SAMPLE,
             "expected_version": True, "reason": "x"},
            {"branch_uid": "b1", "action": "delete", "text": SAMPLE},
            {"branch_uid": "b1", "action": "preview", "mode": "bogus",
             "text": SAMPLE},
            {"branch_uid": "b1", "action": "preview", "text": "   "},
            {"action": "preview", "text": SAMPLE},
        ]
        for payload in bad:
            status, _ = self._post(payload, expect_error=True)
            self.assertEqual(status, 400, payload)

    def test_unknown_branch_preview_is_422(self):
        status, _ = self._post({
            "branch_uid": "no-such-branch", "action": "preview",
            "text": SAMPLE}, expect_error=True)
        self.assertEqual(status, 422)

    def test_import_module_is_served(self):
        with urlopen(self.base + "/modules/import.js", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            body = resp.read().decode("utf-8")
        self.assertIn("createImportFeature", body)


if __name__ == "__main__":
    unittest.main()

