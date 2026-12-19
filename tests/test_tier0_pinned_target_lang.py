"""Tier-0 normalization, pinned facts and extractor target_lang (2026-12-13)."""
import json
import os
import tempfile
import unittest

from novelforge_adapter import Adapter
from novelforge_adapter.morphology import fold_diacritics
from novelforge_runtime.canon_extract import run_llm_canon_extract

REGISTRY = {"default_scope_policy": "quarantine", "dynamic_path_rules": [],
            "fields": {"item.owner": "mutable", "character.name": "mutable",
                       "location.name": "mutable", "secret.known_by": "mutable"}}

BASE_RECORD = {"type": "item", "id": "key_a", "field": "owner", "scope": "mutable",
               "ref": "E1", "was": "nobody", "now": "chr_a",
               "cause": "hero picked up key", "when": "Day 1, 10:01",
               "certainty": "confirmed", "status": "active"}


class _Client:
    provider_name = "mock"

    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def chat(self, messages, model=None, profile=None, stream=False,
             on_update=None, cancel_event=None, request_uid=None):
        self.calls.append((messages, dict(profile or {})))
        return self.reply


class _Runtime:
    def __init__(self, reply, **profile):
        self.client = _Client(reply)
        self.model = "mock-model"
        self.profile = {"temperature": 0.2, "max_tokens": 8192}
        self.profile.update(profile)


def _fresh_adapter():
    handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    handle.close()
    adapter = Adapter(handle.name, REGISTRY)
    adapter.ensure_branch("branch-a", "story-a", "chat-a")
    adapter.ingest_events("branch-a", [{
        "seq": 1, "when": "Day 1, 10:00", "actors": ["chr_a"],
        "action": "found a key", "outcome": "key found",
        "consequence": "key is with hero", "priority": "P1",
    }], None)
    adapter.create_writing_object("branch-a", "project", "Novel")
    return adapter, handle.name


def _cleanup(adapter, path):
    adapter.close()
    for suffix in ("", "-wal", "-shm"):
        try:
            os.unlink(path + suffix)
        except OSError:
            pass


class FoldDiacriticsTests(unittest.TestCase):
    def test_casefold_and_diacritic_strip(self):
        self.assertEqual(fold_diacritics("Café"), "cafe")
        self.assertEqual(fold_diacritics("CAFE\u0301"), "cafe")
        self.assertEqual(fold_diacritics("  Café  "), "cafe")

    def test_scripts_stay_distinct(self):
        self.assertNotEqual(fold_diacritics("Артем"), fold_diacritics("Artem"))
        self.assertEqual(fold_diacritics("Ёлка"), fold_diacritics("ЁЛКА"))

    def test_empty_and_none(self):
        self.assertEqual(fold_diacritics(""), "")
        self.assertEqual(fold_diacritics(None), "")


class PinnedFactsTests(unittest.TestCase):
    def setUp(self):
        self.adapter, self.path = _fresh_adapter()

    def tearDown(self):
        _cleanup(self.adapter, self.path)

    def _pin(self, keys):
        version = self.adapter.get_state_version("branch-a")
        self.adapter.update_project_metadata(
            "branch-a", {"pinned_facts": keys}, version)

    def test_resolve_defaults_empty_and_dedups(self):
        self.assertEqual(self.adapter.resolve_pinned_facts("branch-a"), [])
        self._pin(["item:key_a:owner", "item:key_a:owner", "character:chr_a:name"])
        self.assertEqual(self.adapter.resolve_pinned_facts("branch-a"),
                         ["item:key_a:owner", "character:chr_a:name"])

    def test_pinned_fact_survives_tiny_budget(self):
        version = self.adapter.get_state_version("branch-a")
        result = self.adapter.commit("branch-a", [BASE_RECORD], "m1", "swipe-a",
                                     version, source_revision=1)
        self.assertEqual(result, "committed")
        dropped_pack = self.adapter.build_context(
            "branch-a", pov_char=None, participants=[], budget=1)
        self.assertFalse(any(b.get("rec_type") == "item"
                             for b in dropped_pack["blocks"]),
                         dropped_pack["blocks"])
        self._pin(["item:key_a:owner"])
        kept_pack = self.adapter.build_context(
            "branch-a", pov_char=None, participants=[], budget=1)
        item_blocks = [b for b in kept_pack["blocks"] if b.get("rec_type") == "item"]
        self.assertEqual(len(item_blocks), 1, kept_pack["blocks"])

    def test_pinned_secret_still_pov_filtered(self):
        secret = {"type": "secret", "id": "vault_code", "field": "known_by",
                  "scope": "mutable", "ref": "E1", "was": "nobody",
                  "now": "chr_a", "cause": "whispered", "when": "Day 1, 10:02",
                  "certainty": "confirmed", "status": "active",
                  "source": "overheard", "reveal_condition": "chapter 9",
                  "known_by": ["chr_a"]}
        version = self.adapter.get_state_version("branch-a")
        self.assertEqual(self.adapter.commit(
            "branch-a", [secret], "m2", "swipe-a", version,
            source_revision=1), "committed")
        self._pin(["secret:vault_code:known_by"])
        pack = self.adapter.build_context(
            "branch-a", pov_char="chr_b", participants=["chr_b"], budget=6000)
        self.assertFalse(any(b.get("rec_type") == "secret" for b in pack["blocks"]),
                         pack["blocks"])


class TargetLangTests(unittest.TestCase):
    def setUp(self):
        self.adapter, self.path = _fresh_adapter()
        self.doc = self.adapter.create_freeform_document("branch-a", title="Novel")
        version = self.adapter.get_state_version("branch-a")
        self.draft = self.adapter.create_freeform_draft(
            "branch-a", self.doc["document_uid"],
            "Герой поднял ключ со стола.", version)

    def tearDown(self):
        _cleanup(self.adapter, self.path)

    def _extract(self, runtime, **kwargs):
        return run_llm_canon_extract(
            runtime, self.adapter, "branch-a", "freeform",
            self.doc["document_uid"], self.draft["draft_uid"], **kwargs)

    def test_target_lang_reaches_instruction(self):
        reply = json.dumps([dict(BASE_RECORD, now="Герой")])
        runtime = _Runtime(reply)
        result = self._extract(runtime, target_lang="ru")
        system = runtime.client.calls[0][0][0]["content"]
        self.assertIn("ISO ru", system)
        self.assertEqual(result["target_lang"], "ru")
        self.assertIsNone(result["lang_mismatch"])

    def test_invalid_target_lang_rejected_before_provider(self):
        runtime = _Runtime("[]")
        with self.assertRaises(ValueError):
            self._extract(runtime, target_lang="klingon")
        self.assertEqual(runtime.client.calls, [])

    def test_lang_mismatch_is_fail_soft_and_keeps_proposals(self):
        reply = json.dumps([BASE_RECORD])
        runtime = _Runtime(reply)
        result = self._extract(runtime, target_lang="ru")
        self.assertIsNotNone(result["lang_mismatch"])
        self.assertEqual(result["count"], 1)

    def test_short_max_tokens_refuses_provider_call(self):
        runtime = _Runtime("[]", max_tokens=500)
        with self.assertRaises(ValueError):
            self._extract(runtime)
        self.assertEqual(runtime.client.calls, [])

    def test_alias_name_record_validates_against_registry(self):
        record = {"type": "character", "id": "chr_a", "field": "name",
                  "scope": "mutable", "ref": "E1", "was": "Artem",
                  "now": "Артём", "cause": "Lore audit alias candidate: chr_artem",
                  "when": "Day 1, 00:00", "certainty": "inferred",
                  "status": "active"}
        verdict, detail = self.adapter.validator.validate_update(record, False)
        self.assertEqual(verdict, "accept", detail)


if __name__ == "__main__":
    unittest.main()

