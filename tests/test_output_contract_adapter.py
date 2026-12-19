"""Adapter-facing, branch-aware and side-effect-free raw contract validation tests."""
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter import Adapter, StorageError

REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [
        {"pattern": "character.knows.<fact_id>", "scope": "mutable"},
    ],
    "fields": {"item.owner": "mutable"},
}

class AdapterOutputContractTests(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        handle.close()
        self.db_path = handle.name
        self.adapter = Adapter(self.db_path, REGISTRY)
        self.adapter.ensure_branch("branch-a", "story-a", "chat-a")
        self.adapter.ingest_events("branch-a", [{
            "seq": 1, "when": "Day 1, 10:00", "actors": ["chr_a"],
            "action": "нашёл ключ", "outcome": "ключ найден",
            "consequence": "ключ у героя", "priority": "P1",
        }], None)

    def seed_scene_target(self):
        conn = self.adapter.db.conn
        conn.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)",
                     ("p1", "story-a", "Project", "", "{}", 1, 1))
        conn.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)",
                     ("b1", "p1", None, "Book", 0, "planned", "{}", 1, 1))
        conn.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     ("c1", "b1", None, 1, 0, "Chapter", "planned", None, None, None, "{}", 1, 1))
        conn.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                     ("sc1", "c1", 1, 0, "Scene", "planned", None, None, None, "{}", 1, 1))
        conn.commit()

    def tearDown(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.db_path + suffix)
            except OSError:
                pass

    def test_validates_against_branch_events_and_registry(self):
        raw = """[TRACKER_UPDATE]
type: item
id: key_a
field: owner
scope: mutable
ref: E1
was: nobody
now: chr_a
cause: герой поднял ключ
when: Day 1, 10:01
certainty: confirmed
status: active
[/TRACKER_UPDATE]"""
        result = self.adapter.validate_output_contract("branch-a", raw)
        self.assertEqual(result["status"], "valid")
        self.assertEqual(result["blocks"]["updates"][0]["ref"], "E1")

    def test_mode_and_task_are_preserved_in_validation_context(self):
        result = self.adapter.validate_output_contract(
            "branch-a", "Обычный ответ.", mode="RP", task="reply"
        )
        self.assertEqual(result["context"]["mode"], "RP")
        self.assertEqual(result["context"]["task"], "reply")
        self.assertEqual(result["status"], "valid_no_state_change")

    def test_adapter_resolves_fact_id_dynamic_registry_rule(self):
        raw = """[TRACKER_UPDATE]
type: character
id: chr_a
field: knows.fact_01
scope: mutable
ref: E1
was: false
now: true
cause: прочитал записку
when: Day 1, 10:00
certainty: confirmed
status: active
[/TRACKER_UPDATE]"""
        result = self.adapter.validate_output_contract("branch-a", raw)
        self.assertEqual(result["status"], "valid", result["diagnostics"])

    def test_rejects_reference_absent_from_branch(self):
        raw = """[TRACKER_UPDATE]
type: item
id: key_a
field: owner
scope: mutable
ref: E9
was: nobody
now: chr_a
cause: герой поднял ключ
when: Day 1, 10:01
certainty: confirmed
status: active
[/TRACKER_UPDATE]"""
        result = self.adapter.validate_output_contract("branch-a", raw)
        self.assertEqual(result["status"], "invalid")
        self.assertTrue(any(x["code"] == "unresolved_event_ref" for x in result["diagnostics"]))

    def test_mixed_valid_and_invalid_blocks_cause_zero_partial_persistence(self):
        table_counts = ("events", "ledger", "init_cards", "summaries", "scene_state", "message_revisions", "quarantine")
        before = {table: self.adapter.db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
                  for table in table_counts}
        before_version = self.adapter.get_state_version("branch-a")
        raw = """Текст сцены.
[EVENT|E2|Day 1, 10:05|chr_a|нашёл башню|башня найдена|появилась новая цель|P1]
[INIT:LOCATION]
identity: Старая башня
appearance: каменная башня
[/INIT:LOCATION]
[SCENE]
Север / старая башня / Day 1, 10:05 / туман
present: герой у входа
goal: осмотреть башню
[/SCENE]
[SUMMARY:GLOBAL|герой нашёл башню|выяснить тайну|тайна башни|2]
[TRACKER_UPDATE]
type: item
id: key_a
field: unregistered_field
scope: mutable
ref: E2
was: nobody
now: chr_a
cause: неизвестное изменение
when: Day 1, 10:05
certainty: confirmed
status: active
[/TRACKER_UPDATE]"""
        result = self.adapter.orchestrate_strict("branch-a", "m-mixed-invalid", "s1", 0, raw)
        self.assertEqual(result["commit"], "rejected")
        self.assertEqual(result["validation"]["status"], "invalid")
        after = {table: self.adapter.db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
                 for table in table_counts}
        self.assertEqual(after, before)
        self.assertEqual(self.adapter.get_state_version("branch-a"), before_version)

    def test_state_bearing_output_requires_existing_branch_even_when_not_persisted(self):
        raw = "[EVENT|E1|Day 1, 10:00|chr_a|действие|результат|последствие|P1]"
        result = self.adapter.orchestrate_strict("missing-branch", "m-x", "s1", 0, raw)
        self.assertEqual(result["commit"], "rejected")
        self.assertTrue(any(x["code"] == "branch_required" for x in result["errors"]))

    def test_freeform_document_and_candidate_need_no_book_or_chapter(self):
        document = self.adapter.create_freeform_document(
            "branch-a", title="Standalone manuscript", document_uid="freeform-a")
        self.assertEqual(document["title"], "Standalone manuscript")
        expected = self.adapter.get_state_version("branch-a")
        result = self.adapter.create_candidate_from_raw(
            "branch-a", "freeform", "freeform-a",
            "Ветер ударил в ставни. Путник остановился у ворот.",
            expected_version=expected, mode="Novel", task="freeform_generation",
            source_message_uid="m-freeform", source_swipe_uid="sw1", source_revision=1,
        )
        self.assertEqual(result["status"], "candidate_created")
        self.assertEqual(result["candidate"]["document_uid"], "freeform-a")
        self.assertEqual(result["candidate"]["status"], "candidate")
        self.assertIn("Путник остановился", result["candidate"]["content"])
        self.assertEqual(self.adapter.db.query(
            "SELECT COUNT(*) AS n FROM writing_freeform_drafts WHERE branch_uid='branch-a'")[0]["n"], 1)
        self.assertEqual(self.adapter.db.query(
            "SELECT accepted_draft_uid FROM writing_freeform_state WHERE branch_uid='branch-a' "
            "AND document_uid='freeform-a'")[0]["accepted_draft_uid"], None)

    def test_freeform_document_creation_is_idempotent_within_branch(self):
        first = self.adapter.create_freeform_document(
            "branch-a", title="One document", document_uid="freeform-idempotent")
        version = self.adapter.get_state_version("branch-a")
        second = self.adapter.create_freeform_document(
            "branch-a", title="Ignored replacement title", document_uid="freeform-idempotent")
        self.assertEqual(first["document_uid"], second["document_uid"])
        self.assertEqual(second["title"], "One document")
        self.assertEqual(self.adapter.get_state_version("branch-a"), version)
        self.assertEqual(self.adapter.db.query(
            "SELECT COUNT(*) AS n FROM writing_freeform_audit WHERE branch_uid='branch-a' "
            "AND document_uid='freeform-idempotent'")[0]["n"], 1)

    def test_freeform_review_and_reject_preserve_accepted_pointer(self):
        doc = self.adapter.create_freeform_document("branch-a", title="Review")
        first = self.adapter.create_freeform_draft(
            "branch-a", doc["document_uid"], "Accepted baseline.",
            expected_version=self.adapter.get_state_version("branch-a"))
        self.adapter.accept_freeform_draft(
            "branch-a", doc["document_uid"], first["draft_uid"],
            expected_version=self.adapter.get_state_version("branch-a"))
        candidate = self.adapter.create_freeform_draft(
            "branch-a", doc["document_uid"], "Alternative version.",
            expected_version=self.adapter.get_state_version("branch-a"))
        reviewed = self.adapter.review_freeform_draft(
            "branch-a", doc["document_uid"], candidate["draft_uid"],
            expected_version=self.adapter.get_state_version("branch-a"))
        self.assertEqual(reviewed["status"], "review")
        second_candidate = self.adapter.create_freeform_draft(
            "branch-a", doc["document_uid"], "Another alternative.",
            expected_version=self.adapter.get_state_version("branch-a"))
        self.adapter.review_freeform_draft(
            "branch-a", doc["document_uid"], second_candidate["draft_uid"],
            expected_version=self.adapter.get_state_version("branch-a"))
        rejected = self.adapter.reject_freeform_draft(
            "branch-a", doc["document_uid"], candidate["draft_uid"],
            expected_version=self.adapter.get_state_version("branch-a"),
            reason="not selected")
        self.assertEqual(rejected["status"], "rejected")
        state = self.adapter.db.query(
            "SELECT accepted_draft_uid,status FROM writing_freeform_state "
            "WHERE branch_uid='branch-a' AND document_uid=?",(doc["document_uid"],))[0]
        self.assertEqual(state["accepted_draft_uid"], first["draft_uid"])
        self.assertEqual(state["status"], "review")
        self.adapter.reject_freeform_draft(
            "branch-a", doc["document_uid"], second_candidate["draft_uid"],
            expected_version=self.adapter.get_state_version("branch-a"),
            reason="also not selected")
        state = self.adapter.db.query(
            "SELECT accepted_draft_uid,status FROM writing_freeform_state "
            "WHERE branch_uid='branch-a' AND document_uid=?",(doc["document_uid"],))[0]
        self.assertEqual(state["accepted_draft_uid"], first["draft_uid"])
        self.assertEqual(state["status"], "accepted")
        audit_times = [r["created_at"] for r in self.adapter.db.query(
            "SELECT created_at FROM writing_freeform_audit WHERE branch_uid='branch-a' "
            "AND document_uid=? ORDER BY created_at",(doc["document_uid"],))]
        self.assertEqual(audit_times, sorted(set(audit_times)))

    def test_freeform_candidate_can_be_explicitly_accepted(self):
        doc = self.adapter.create_freeform_document("branch-a", title="Freeform")
        expected = self.adapter.get_state_version("branch-a")
        candidate = self.adapter.create_freeform_draft(
            "branch-a", doc["document_uid"], "Первая законченная версия.",
            expected_version=expected)
        accepted = self.adapter.accept_freeform_draft(
            "branch-a", doc["document_uid"], candidate["draft_uid"],
            expected_version=self.adapter.get_state_version("branch-a"))
        self.assertEqual(accepted["status"], "accepted")
        state = self.adapter.db.query(
            "SELECT accepted_draft_uid,status FROM writing_freeform_state "
            "WHERE branch_uid='branch-a' AND document_uid=?",(doc["document_uid"],))[0]
        self.assertEqual(state["accepted_draft_uid"], candidate["draft_uid"])
        self.assertEqual(state["status"], "accepted")

    def test_freeform_fork_snapshot_isolated_and_remaps_candidate_ids(self):
        doc = self.adapter.create_freeform_document(
            "branch-a", title="Branchable", document_uid="freeform-fork")
        parent_candidate = self.adapter.create_freeform_draft(
            "branch-a", doc["document_uid"], "Родительская версия.",
            expected_version=self.adapter.get_state_version("branch-a"))
        parent_candidate = self.adapter.accept_freeform_draft(
            "branch-a", doc["document_uid"], parent_candidate["draft_uid"],
            expected_version=self.adapter.get_state_version("branch-a"))
        self.adapter.ensure_branch("branch-child", "story-a", "chat-child", parent="branch-a")
        child_rows = self.adapter.list_freeform_drafts("branch-child", doc["document_uid"])
        self.assertEqual(len(child_rows), 1)
        self.assertNotEqual(child_rows[0]["draft_uid"], parent_candidate["draft_uid"])
        self.assertEqual(child_rows[0]["content"], "Родительская версия.")
        child_state = self.adapter.db.query(
            "SELECT accepted_draft_uid,status FROM writing_freeform_state "
            "WHERE branch_uid='branch-child' AND document_uid=?",(doc["document_uid"],))[0]
        self.assertEqual(child_state["accepted_draft_uid"], child_rows[0]["draft_uid"])
        self.assertEqual(child_state["status"], "accepted")
        self.assertEqual(self.adapter.get_state_version("branch-child"), 0)
        self.adapter.create_freeform_draft(
            "branch-a", doc["document_uid"], "Позднее изменение родителя.",
            expected_version=self.adapter.get_state_version("branch-a"),
            parent_draft_uid=parent_candidate["draft_uid"])
        self.assertEqual(len(self.adapter.list_freeform_drafts("branch-child", doc["document_uid"])), 1)
        child_candidate = self.adapter.create_freeform_draft(
            "branch-child", doc["document_uid"], "Только дочерняя версия.",
            expected_version=0, parent_draft_uid=child_rows[0]["draft_uid"])
        self.assertEqual(len(self.adapter.list_freeform_drafts("branch-a", doc["document_uid"])), 2)
        self.assertEqual(len(self.adapter.list_freeform_drafts("branch-child", doc["document_uid"])), 2)
        self.assertNotEqual(child_candidate["draft_uid"], parent_candidate["draft_uid"])

    def test_freeform_generation_is_idempotent_by_source_identity(self):
        doc = self.adapter.create_freeform_document("branch-a", title="Retry")
        expected = self.adapter.get_state_version("branch-a")
        args = ("branch-a", "freeform", doc["document_uid"], "Один и тот же текст.")
        kwargs = dict(expected_version=expected, mode="Novel", source_message_uid="m-retry",
                      source_swipe_uid="sw1", source_revision=1)
        first = self.adapter.create_candidate_from_raw(*args, **kwargs)
        second = self.adapter.create_candidate_from_raw(*args, **kwargs)
        self.assertEqual(first["status"], "candidate_created")
        self.assertEqual(second["status"], "existing")
        self.assertEqual(first["candidate"]["draft_uid"], second["candidate"]["draft_uid"])
        self.assertEqual(len(self.adapter.list_freeform_drafts("branch-a", doc["document_uid"])), 1)

    def test_raw_generation_creates_candidate_without_canon_mutation(self):
        self.seed_scene_target()
        tables = ("events", "ledger", "init_cards", "summaries", "scene_state")
        before = {table: self.adapter.db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
                  for table in tables}
        raw = """Кай поднял ключ со стола и убрал его в карман.
[EVENT|E2|Day 1, 10:05|chr_a|поднял ключ|ключ оказался у Кая|Кай получил доступ к башне|P1]
[TRACKER_UPDATE]
type: item
id: key_a
field: owner
scope: mutable
ref: E2
was: nobody
now: chr_a
cause: Кай поднял ключ
when: Day 1, 10:05
certainty: confirmed
status: active
[/TRACKER_UPDATE]"""
        result = self.adapter.create_candidate_from_raw(
            "branch-a", "scene", "sc1", raw, expected_version=0,
            mode="Novel", task="scene_generation",
            source_message_uid="m-candidate", source_swipe_uid="sw1", source_revision=1,
        )
        self.assertEqual(result["status"], "candidate_created")
        candidate = result["candidate"]
        self.assertEqual(candidate["status"], "candidate")
        self.assertEqual(candidate["source_type"], "generation")
        self.assertEqual(candidate["source_message_uid"], "m-candidate")
        self.assertEqual(candidate["source_swipe_uid"], "sw1")
        self.assertEqual(candidate["source_revision"], 1)
        self.assertIn("Кай поднял ключ", candidate["content"])
        self.assertNotIn("[EVENT", candidate["content"])
        self.assertNotIn("[TRACKER_UPDATE", candidate["content"])
        metadata = __import__("json").loads(candidate["metadata"])
        self.assertEqual(metadata["generation"]["raw_response"], raw)
        self.assertEqual(metadata["generation"]["capture_fidelity"], "raw_input")
        self.assertEqual(len(metadata["proposed_state"]["events"]), 1)
        self.assertEqual(len(metadata["proposed_state"]["updates"]), 1)
        after = {table: self.adapter.db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
                 for table in tables}
        self.assertEqual(after, before)
        self.assertEqual(self.adapter.get_state_version("branch-a"), 1)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM writing_scene_drafts")[0]["n"], 1)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM writing_audit")[0]["n"], 1)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM writing_object_state")[0]["n"], 0)

    def test_reasoning_block_is_stripped_from_content_and_kept_in_metadata(self):
        self.seed_scene_target()
        raw = ("<think>\nКай решает, что зайти в башню.\n"
               "Проверяю дверь и слушаю ответ.\n</think>\n"
               "Кай входит в башню и закрывает дверь.")
        result = self.adapter.create_candidate_from_raw(
            "branch-a", "scene", "sc1", raw, expected_version=0,
            mode="Novel", task="scene_generation",
            source_message_uid="m-reason", source_swipe_uid="sw1", source_revision=1,
        )
        self.assertEqual(result["status"], "candidate_created")
        candidate = result["candidate"]
        self.assertNotIn("<think>", candidate["content"])
        self.assertNotIn("Проверяю дверь", candidate["content"])
        self.assertIn("Кай входит в башню", candidate["content"])
        metadata = json.loads(candidate["metadata"])
        self.assertEqual(metadata["reasoning"], "Кай решает, что зайти в башню.\nПроверяю дверь и слушаю ответ.")
        self.assertEqual(metadata["reasoning_status"], "split")
        # Provenance: the untouched provider response stays in metadata.generation.
        self.assertEqual(metadata["generation"]["raw_response"], raw)
        self.assertEqual(metadata["generation"]["raw_response_sha256"],
                         hashlib.sha256(raw.encode("utf-8")).hexdigest())
        # Idempotency hash is over the cleaned prose, not the reasoning block.
        self.assertEqual(metadata["generation"]["raw_sha256"],
                         hashlib.sha256(candidate["content"].encode("utf-8")).hexdigest())
        self.assertEqual(metadata["reasoning_status"], "split")

    def test_reasoning_block_does_not_break_idempotency(self):
        self.seed_scene_target()
        raw = ("<think>internal plan</think>\nКай входит в башню.")
        first = self.adapter.create_candidate_from_raw(
            "branch-a", "scene", "sc1", raw, expected_version=0,
            mode="Novel", source_message_uid="m-reason-idem", source_swipe_uid="sw1", source_revision=1,
        )
        second = self.adapter.create_candidate_from_raw(
            "branch-a", "scene", "sc1", raw, expected_version=0,
            mode="Novel", source_message_uid="m-reason-idem", source_swipe_uid="sw1", source_revision=1,
        )
        self.assertEqual(first["status"], "candidate_created")
        self.assertEqual(second["status"], "existing")
        self.assertEqual(first["candidate"]["draft_uid"], second["candidate"]["draft_uid"])
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM writing_scene_drafts")[0]["n"], 1)

    def test_unbalanced_think_tag_is_not_cut_silently(self):
        self.seed_scene_target()
        raw = "<think>Кай думает о двери\nКай входит в башню."
        result = self.adapter.create_candidate_from_raw(
            "branch-a", "scene", "sc1", raw, expected_version=0,
            mode="Novel", source_message_uid="m-unbalanced", source_swipe_uid="sw1", source_revision=1,
        )
        self.assertEqual(result["status"], "candidate_created")
        candidate = result["candidate"]
        # Unbalanced tags stay in the prose — nothing is dropped silently.
        self.assertIn("<think>", candidate["content"])
        self.assertIn("Кай входит в башню", candidate["content"])
        metadata = json.loads(candidate["metadata"])
        self.assertIsNone(metadata["reasoning"])
        self.assertEqual(metadata["reasoning_status"], "unbalanced")
        self.assertEqual(metadata["generation"]["reasoning"], None)

    def test_plain_text_has_no_reasoning_and_keeps_provenance(self):
        self.seed_scene_target()
        raw = "Кай входит в башню и закрывает дверь."
        result = self.adapter.create_candidate_from_raw(
            "branch-a", "scene", "sc1", raw, expected_version=0,
            mode="Novel", source_message_uid="m-plain", source_swipe_uid="sw1", source_revision=1,
        )
        self.assertEqual(result["status"], "candidate_created")
        candidate = result["candidate"]
        self.assertEqual(candidate["content"], raw)
        metadata = json.loads(candidate["metadata"])
        self.assertIsNone(metadata["reasoning"])
        self.assertEqual(metadata["reasoning_status"], "none")
        self.assertEqual(metadata["generation"]["raw_response"], raw)
        self.assertEqual(metadata["generation"]["raw_response_sha256"],
                         hashlib.sha256(raw.encode("utf-8")).hexdigest())

    def test_reasoning_block_in_freeform_candidate(self):
        document = self.adapter.create_freeform_document(
            "branch-a", title="Reasoning freeform", document_uid="freeform-reason")
        expected = self.adapter.get_state_version("branch-a")
        raw = "<think>short plan</think>\nВетер ударил в ставни."
        result = self.adapter.create_candidate_from_raw(
            "branch-a", "freeform", "freeform-reason", raw, expected_version=expected,
            mode="Novel", task="freeform_generation",
            source_message_uid="m-freeform-reason", source_swipe_uid="sw1", source_revision=1,
        )
        self.assertEqual(result["status"], "candidate_created")
        candidate = result["candidate"]
        self.assertEqual(candidate["content"], "Ветер ударил в ставни.")
        metadata = json.loads(candidate["metadata"])
        self.assertEqual(metadata["reasoning"], "short plan")
        self.assertEqual(metadata["generation"]["raw_response"], raw)

    def test_raw_generation_candidate_is_idempotent_for_same_source(self):
        self.seed_scene_target()
        raw = "Сцена: Кай входит в башню и закрывает дверь."
        first = self.adapter.create_candidate_from_raw(
            "branch-a", "scene", "sc1", raw, expected_version=0,
            mode="Novel", source_message_uid="m-idem", source_swipe_uid="sw1", source_revision=1,
        )
        second = self.adapter.create_candidate_from_raw(
            "branch-a", "scene", "sc1", raw, expected_version=0,
            mode="Novel", source_message_uid="m-idem", source_swipe_uid="sw1", source_revision=1,
        )
        self.assertEqual(first["status"], "candidate_created")
        self.assertEqual(second["status"], "existing")
        self.assertEqual(first["candidate"]["draft_uid"], second["candidate"]["draft_uid"])
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM writing_scene_drafts")[0]["n"], 1)
        self.assertEqual(self.adapter.get_state_version("branch-a"), 1)

    def test_candidate_revision_keeps_parent_ancestry(self):
        self.seed_scene_target()
        first = self.adapter.create_candidate_from_raw(
            "branch-a", "scene", "sc1", "Первая версия сцены.",
            expected_version=0, mode="Novel",
            source_message_uid="m-revision", source_swipe_uid="sw1", source_revision=1,
        )
        second = self.adapter.create_candidate_from_raw(
            "branch-a", "scene", "sc1", "Вторая версия сцены.",
            expected_version=1, mode="Novel",
            source_message_uid="m-revision", source_swipe_uid="sw2", source_revision=2,
            parent_draft_uid=first["candidate"]["draft_uid"],
        )
        self.assertEqual(second["status"], "candidate_created")
        self.assertEqual(second["candidate"]["parent_draft_uid"], first["candidate"]["draft_uid"])
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM writing_scene_drafts")[0]["n"], 2)
        self.assertEqual(self.adapter.get_state_version("branch-a"), 2)

    def test_invalid_raw_generation_creates_no_candidate(self):
        self.seed_scene_target()
        result = self.adapter.create_candidate_from_raw(
            "branch-a", "scene", "sc1",
            "[EVENT|E1|Day 1 10:00|chr_a|action|outcome|consequence|P1]",
            expected_version=0, mode="Novel",
            source_message_uid="m-invalid", source_swipe_uid="sw1", source_revision=1,
        )
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM writing_scene_drafts")[0]["n"], 0)
        self.assertEqual(self.adapter.get_state_version("branch-a"), 0)

    def test_generation_candidate_requires_source_provenance(self):
        self.seed_scene_target()
        with self.assertRaises(StorageError):
            self.adapter.create_candidate_from_raw(
                "branch-a", "scene", "sc1", "Текст сцены.",
                expected_version=0, mode="Novel",
            )
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM writing_scene_drafts")[0]["n"], 0)

    def test_generation_candidate_rejects_boolean_revision_number(self):
        self.seed_scene_target()
        with self.assertRaises(StorageError):
            self.adapter.create_candidate_from_raw(
                "branch-a", "scene", "sc1", "Текст сцены.",
                expected_version=0, mode="Novel",
                source_message_uid="m-bool", source_swipe_uid="sw1", source_revision=True,
            )
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM writing_scene_drafts")[0]["n"], 0)

    def test_chapter_candidate_creation_is_supported(self):
        self.seed_scene_target()
        result = self.adapter.create_candidate_from_raw(
            "branch-a", "chapter", "c1", "Глава начинается с прибытия героя.",
            expected_version=0, mode="Novel",
            source_message_uid="m-chapter", source_swipe_uid="sw1", source_revision=1,
        )
        self.assertEqual(result["status"], "candidate_created")
        self.assertEqual(result["candidate"]["chapter_uid"], "c1")
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM writing_chapter_drafts")[0]["n"], 1)

    def test_rp_output_cannot_be_silently_stored_as_manuscript_candidate(self):
        self.seed_scene_target()
        with self.assertRaises(StorageError):
            self.adapter.create_candidate_from_raw(
                "branch-a", "scene", "sc1", "RP reply text",
                expected_version=0, mode="RP",
            )
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM writing_scene_drafts")[0]["n"], 0)

    def test_valid_state_blocks_are_not_persisted_without_explicit_opt_in(self):
        before_version = self.adapter.get_state_version("branch-a")
        before_events = self.adapter.db.query("SELECT COUNT(*) AS n FROM events WHERE branch_uid='branch-a'")[0]["n"]
        raw = "[EVENT|E2|Day 1, 10:05|chr_a|нашёл ключ|ключ найден|ключ у героя|P1]"
        result = self.adapter.orchestrate_strict("branch-a", "m-candidate", "s1", 0, raw, mode="Novel", task="scene")
        self.assertEqual(result["commit"], "validated_no_persist")
        self.assertEqual(len(result["proposed_state"]["events"]), 1)
        self.assertEqual(self.adapter.get_state_version("branch-a"), before_version)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM events WHERE branch_uid='branch-a'")[0]["n"], before_events)

    def test_strict_orchestration_rejects_invalid_response_without_any_writes(self):
        before_version = self.adapter.get_state_version("branch-a")
        before_events = self.adapter.db.query("SELECT COUNT(*) AS n FROM events WHERE branch_uid='branch-a'")[0]["n"]
        before_ledger = self.adapter.db.query("SELECT COUNT(*) AS n FROM ledger WHERE branch_uid='branch-a'")[0]["n"]
        before_quarantine = self.adapter.db.query("SELECT COUNT(*) AS n FROM quarantine")[0]["n"]
        before_revisions = self.adapter.db.query("SELECT COUNT(*) AS n FROM message_revisions")[0]["n"]
        raw = "[EVENT|E2|Day 1 10:05|chr_a|нашёл дверь|дверь найдена|путь открыт|P1]"
        result = self.adapter.orchestrate_strict("branch-a", "m-invalid", "s1", 0, raw)
        self.assertEqual(result["commit"], "rejected")
        self.assertEqual(self.adapter.get_state_version("branch-a"), before_version)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM events WHERE branch_uid='branch-a'")[0]["n"], before_events)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM ledger WHERE branch_uid='branch-a'")[0]["n"], before_ledger)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM quarantine")[0]["n"], before_quarantine)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM message_revisions")[0]["n"], before_revisions)

    def test_strict_orchestration_accepts_prose_only_as_noop(self):
        before_version = self.adapter.get_state_version("branch-a")
        result = self.adapter.orchestrate_strict("branch-a", "m-prose", "s1", 0, "Он посмотрел на дверь.")
        self.assertEqual(result["commit"], "noop")
        self.assertEqual(result["validation"]["status"], "valid_no_state_change")
        self.assertEqual(self.adapter.get_state_version("branch-a"), before_version)

    def test_late_scene_failure_rolls_back_events_ledger_init_and_summary(self):
        self.adapter.db.exec(
            "CREATE TRIGGER force_scene_abort BEFORE INSERT ON scene_state "
            "BEGIN SELECT RAISE(ABORT, 'forced scene failure'); END"
        )
        tables = ("events", "ledger", "init_cards", "summaries", "scene_state", "message_revisions", "quarantine")
        before = {table: self.adapter.db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
                  for table in tables}
        before_version = self.adapter.get_state_version("branch-a")
        raw = """[EVENT|E2|Day 1, 10:05|chr_a|нашёл башню|башня найдена|появилась новая цель|P1]
[TRACKER_UPDATE]
type: item
id: key_a
field: owner
scope: mutable
ref: E2
was: nobody
now: chr_a
cause: герой забрал ключ
when: Day 1, 10:05
certainty: confirmed
status: active
[/TRACKER_UPDATE]
[INIT:LOCATION]
identity: Старая башня
appearance: каменная башня
[/INIT:LOCATION]
[SUMMARY:GLOBAL|герой нашёл башню|выяснить тайну|тайна башни|2]
[SCENE]
Север / старая башня / Day 1, 10:05 / туман
present: герой у входа
goal: осмотреть башню
[/SCENE]"""
        with self.assertRaises(sqlite3.IntegrityError):
            self.adapter.orchestrate_strict("branch-a", "m-late-rollback", "s1", 0, raw, persist_state=True)
        after = {table: self.adapter.db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
                 for table in tables}
        self.assertEqual(after, before)
        self.assertEqual(self.adapter.get_state_version("branch-a"), before_version)

    def test_strict_orchestration_rolls_back_every_write_on_commit_failure(self):
        self.adapter.db.exec(
            "CREATE TRIGGER force_ledger_abort BEFORE INSERT ON ledger "
            "BEGIN SELECT RAISE(ABORT, 'forced ledger failure'); END"
        )
        before = {
            "version": self.adapter.get_state_version("branch-a"),
            "events": self.adapter.db.query("SELECT COUNT(*) AS n FROM events WHERE branch_uid='branch-a'")[0]["n"],
            "ledger": self.adapter.db.query("SELECT COUNT(*) AS n FROM ledger WHERE branch_uid='branch-a'")[0]["n"],
            "revisions": self.adapter.db.query("SELECT COUNT(*) AS n FROM message_revisions")[0]["n"],
            "quarantine": self.adapter.db.query("SELECT COUNT(*) AS n FROM quarantine")[0]["n"],
        }
        raw = """[EVENT|E2|Day 1, 10:05|chr_a|забрал ключ|ключ у героя|герой получил доступ|P1]
[TRACKER_UPDATE]
type: item
id: key_a
field: owner
scope: mutable
ref: E2
was: nobody
now: chr_a
cause: герой забрал ключ
when: Day 1, 10:05
certainty: confirmed
status: active
[/TRACKER_UPDATE]"""
        with self.assertRaises(sqlite3.IntegrityError):
            self.adapter.orchestrate_strict("branch-a", "m-rollback", "s1", 0, raw, persist_state=True)
        after = {
            "version": self.adapter.get_state_version("branch-a"),
            "events": self.adapter.db.query("SELECT COUNT(*) AS n FROM events WHERE branch_uid='branch-a'")[0]["n"],
            "ledger": self.adapter.db.query("SELECT COUNT(*) AS n FROM ledger WHERE branch_uid='branch-a'")[0]["n"],
            "revisions": self.adapter.db.query("SELECT COUNT(*) AS n FROM message_revisions")[0]["n"],
            "quarantine": self.adapter.db.query("SELECT COUNT(*) AS n FROM quarantine")[0]["n"],
        }
        self.assertEqual(after, before)

    def test_strict_orchestration_parser_parity_for_init_scene_summary(self):
        raw = """[INIT:LOCATION]
identity: Старая башня
appearance: каменная башня
[/INIT:LOCATION]
[SCENE]
Север / старая башня / Day 1, 10:05 / туман
present: герой у входа
goal: осмотреть башню
[/SCENE]
[SUMMARY:GLOBAL|герой нашёл башню|выяснить её тайну|тайна башни|1]"""
        result = self.adapter.orchestrate_strict("branch-a", "m-struct", "s1", 0, raw, mode="Novel", task="scene", persist_state=True)
        self.assertEqual(result["commit"], "committed", result.get("errors"))
        self.assertTrue(result["validation"]["valid"])
        self.assertEqual(result["inits"], 1)
        self.assertEqual(result["scenes"], 1)
        self.assertEqual(result["summaries"], 1)

    def test_strict_orchestration_persists_valid_event_and_delta(self):
        raw = """Он забрал ключ со стола.
[EVENT|E2|Day 1, 10:05|chr_a|забрал ключ|ключ оказался у героя|герой получил доступ|P1]
[TRACKER_UPDATE]
type: item
id: key_a
field: owner
scope: mutable
ref: E2
was: nobody
now: chr_a
cause: герой забрал ключ
when: Day 1, 10:05
certainty: confirmed
status: active
[/TRACKER_UPDATE]"""
        result = self.adapter.orchestrate_strict("branch-a", "m-valid", "s1", 0, raw, persist_state=True)
        self.assertEqual(result["commit"], "committed")
        self.assertTrue(result["validation"]["valid"])
        self.assertEqual(self.adapter.get_state_version("branch-a"), 1)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM events WHERE branch_uid='branch-a'")[0]["n"], 2)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM ledger WHERE branch_uid='branch-a'")[0]["n"], 1)

    def test_validation_does_not_write_or_increment_branch(self):
        before_version = self.adapter.get_state_version("branch-a")
        before_events = self.adapter.db.query("SELECT COUNT(*) AS n FROM events WHERE branch_uid='branch-a'")[0]["n"]
        before_ledger = self.adapter.db.query("SELECT COUNT(*) AS n FROM ledger WHERE branch_uid='branch-a'")[0]["n"]
        before_quarantine = self.adapter.db.query("SELECT COUNT(*) AS n FROM quarantine")[0]["n"]
        self.adapter.validate_output_contract("branch-a", "[TRACKER_UPDATE ]malformed[/TRACKER_UPDATE]")
        self.adapter.validate_output_contract("branch-a", "Просто проза без изменения состояния.")
        self.assertEqual(self.adapter.get_state_version("branch-a"), before_version)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM events WHERE branch_uid='branch-a'")[0]["n"], before_events)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM ledger WHERE branch_uid='branch-a'")[0]["n"], before_ledger)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM quarantine")[0]["n"], before_quarantine)

if __name__ == "__main__":
    unittest.main()
