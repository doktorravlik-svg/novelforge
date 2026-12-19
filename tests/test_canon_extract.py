"""Phase 5: post-Accept Canon Extract (deterministic + LLM), opt-in only."""
import json
import os
import tempfile
import unittest

from novelforge_adapter import Adapter, StorageError
from novelforge_runtime.canon_extract import (
    extract_after_accept,
    run_llm_canon_extract,
)

REGISTRY = {"default_scope_policy": "quarantine", "dynamic_path_rules": [],
            "fields": {"item.owner": "mutable"}}

RECORD = {"type": "item", "id": "key_a", "field": "owner", "scope": "mutable",
          "ref": "E1", "was": "nobody", "now": "chr_a",
          "cause": "hero picked up key", "when": "Day 1, 10:01",
          "certainty": "confirmed", "status": "active"}
BAD_RECORD = dict(RECORD, scope="immutable")


class _Client:
    provider_name = "mock"
    def __init__(self, reply):
        self.reply = reply
        self.calls = []
    def chat(self, messages, model=None, profile=None, stream=False,
             on_update=None, cancel_event=None, request_uid=None):
        self.calls.append(messages)
        return self.reply


class _Runtime:
    def __init__(self, reply):
        self.client = _Client(reply)
        self.model = "mock-model"
        self.profile = {"temperature": 0.9}


class CanonExtractTests(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        handle.close()
        self.path = handle.name
        self.adapter = Adapter(self.path, REGISTRY)
        self.adapter.ensure_branch("branch-a", "story-a", "chat-a")
        self.adapter.ingest_events("branch-a", [{
            "seq": 1, "when": "Day 1, 10:00", "actors": ["chr_a"],
            "action": "found a key", "outcome": "key found",
            "consequence": "key is with hero", "priority": "P1",
        }], None)
        self.adapter.create_writing_object("branch-a", "project", "Novel")
        self.doc = self.adapter.create_freeform_document("branch-a", title="Novel")
        version = self.adapter.get_state_version("branch-a")
        self.draft = self.adapter.create_freeform_draft(
            "branch-a", self.doc["document_uid"], "The hero picked up the key.",
            version, metadata={"proposed_state": [RECORD]})

    def tearDown(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def _set_flag(self, on):
        version = self.adapter.get_state_version("branch-a")
        self.adapter.update_project_metadata(
            "branch-a", {"canon_extract_after_accept": on}, version)

    def _proposals(self):
        return self.adapter.list_canon_proposals("branch-a")

    def _extract(self, draft_uid):
        return extract_after_accept(
            self.adapter, "branch-a", "freeform", self.doc["document_uid"],
            draft_uid, self.adapter.get_state_version("branch-a"))

    def test_post_accept_disabled_by_default(self):
        version = self.adapter.get_state_version("branch-a")
        self.adapter.accept_freeform_draft(
            "branch-a", self.doc["document_uid"], self.draft["draft_uid"], version)
        status = self._extract(self.draft["draft_uid"])
        self.assertFalse(status["enabled"])
        self.assertEqual(self._proposals(), [])

    def test_post_accept_enabled_creates_pending_and_idempotent(self):
        self._set_flag(True)
        version = self.adapter.get_state_version("branch-a")
        self.adapter.accept_freeform_draft(
            "branch-a", self.doc["document_uid"], self.draft["draft_uid"], version)
        first = self._extract(self.draft["draft_uid"])
        self.assertTrue(first["enabled"])
        self.assertEqual(first["count"], 1)
        self.assertEqual(len(self._proposals()), 1)
        self.assertEqual(self._proposals()[0]["status"], "pending")
        self.assertEqual(
            self.adapter.db.query("SELECT COUNT(*) AS n FROM ledger")[0]["n"], 0)
        second = self._extract(self.draft["draft_uid"])
        self.assertEqual(second["count"], 0)
        self.assertEqual(second["existing"], 1)
        self.assertEqual(len(self._proposals()), 1)


    def test_post_accept_parse_error_keeps_accept(self):
        bad = self.adapter.create_freeform_draft(
            "branch-a", self.doc["document_uid"], "Bad proposed_state.",
            self.adapter.get_state_version("branch-a"),
            metadata={"proposed_state": [BAD_RECORD]})
        self._set_flag(True)
        version = self.adapter.get_state_version("branch-a")
        self.adapter.accept_freeform_draft(
            "branch-a", self.doc["document_uid"], bad["draft_uid"], version)
        status = self._extract(bad["draft_uid"])
        self.assertTrue(status["enabled"])
        self.assertFalse(status["ok"])
        self.assertIn("error", status)
        self.assertEqual(self._proposals(), [])
        rows = self.adapter.list_freeform_drafts(
            "branch-a", self.doc["document_uid"])
        accepted = [r for r in rows if r["status"] == "accepted"]
        self.assertEqual([r["draft_uid"] for r in accepted], [bad["draft_uid"]])

    def test_records_path_validates_and_dedups(self):
        result = self.adapter.create_canon_proposals_from_records(
            "branch-a", "freeform", self.doc["document_uid"],
            self.draft["draft_uid"], [RECORD],
            self.adapter.get_state_version("branch-a"))
        self.assertEqual(result["count"], 1)
        again = self.adapter.create_canon_proposals_from_records(
            "branch-a", "freeform", self.doc["document_uid"],
            self.draft["draft_uid"], [RECORD],
            self.adapter.get_state_version("branch-a"))
        self.assertEqual(again["count"], 0)
        self.assertEqual(again["existing"], 1)
        with self.assertRaises(StorageError):
            self.adapter.create_canon_proposals_from_records(
                "branch-a", "freeform", self.doc["document_uid"],
                self.draft["draft_uid"], [BAD_RECORD],
                self.adapter.get_state_version("branch-a"))

    def test_llm_extract_validates_and_creates_proposals(self):
        reply = "```json\n" + json.dumps([RECORD, BAD_RECORD]) + "\n```"
        runtime = _Runtime(reply)
        result = run_llm_canon_extract(
            runtime, self.adapter, "branch-a", "freeform",
            self.doc["document_uid"], self.draft["draft_uid"])
        self.assertEqual(result["count"], 1)
        self.assertEqual(len(result["rejected"]), 1)
        self.assertEqual(result["rejected"][0]["index"], 1)
        self.assertEqual(len(self._proposals()), 1)
        self.assertEqual(
            self.adapter.db.query("SELECT COUNT(*) AS n FROM ledger")[0]["n"], 0)
        self.assertEqual(runtime.client.calls[0][0]["role"], "system")
        self.assertIn("JSON array", runtime.client.calls[0][0]["content"])

    def test_llm_extract_rejects_non_json_reply(self):
        runtime = _Runtime("no json here")
        result = run_llm_canon_extract(
            runtime, self.adapter, "branch-a", "freeform",
            self.doc["document_uid"], self.draft["draft_uid"])
        self.assertEqual(result["count"], 0)
        self.assertIn("parse_error", result)
        self.assertEqual(self._proposals(), [])

    def test_project_metadata_flag_roundtrip(self):
        self.assertFalse(
            self.adapter.resolve_canon_extract_after_accept("branch-a"))
        self._set_flag(True)
        self.assertTrue(
            self.adapter.resolve_canon_extract_after_accept("branch-a"))
        hierarchy = self.adapter.get_writing_hierarchy("branch-a")
        metadata = hierarchy["project"]["metadata"]
        if isinstance(metadata, str):
            metadata = json.loads(metadata or "{}")
        self.assertIs(metadata.get("canon_extract_after_accept"), True)


if __name__ == "__main__":
    unittest.main()

