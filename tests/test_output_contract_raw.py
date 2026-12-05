import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from novelforge_output_contract import validate_raw_output

REGISTRY = {
    "fields": {
        "item.owner": "mutable",
        "item.condition": "mutable",
        "character.current_location": "mutable",
        "secret.known_by": "mutable",
        "character.history.injury_event": "immutable",
    },
    "dynamic_path_rules": [
        {"pattern": "relationship.trust.<entity_id>", "scope": "mutable"},
        {"pattern": "character.knows.<fact_id>", "scope": "mutable"},
    ],
}

class RawOutputContractTests(unittest.TestCase):
    def validate(self, raw, **kwargs):
        return validate_raw_output(raw, registry=REGISTRY, **kwargs)

    def test_result_includes_raw_hash_context_and_prose_ranges(self):
        raw = "До блока.\n[EVENT|E1|Day 1, 10:00|chr_1|действие|результат|последствие|P1]\nПосле блока."
        result = self.validate(raw, mode="Novel", task="scene")
        self.assertEqual(result["raw_sha256"], hashlib.sha256(raw.encode("utf-8")).hexdigest())
        self.assertEqual(result["core_version"], "2.2.4")
        self.assertEqual(result["schema_version"], "0.1.9")
        self.assertEqual(result["validator_version"], "0.1.0")
        self.assertEqual(result["context"], {"mode": "Novel", "task": "scene", "allow_no_state_change": True})
        self.assertEqual(len(result["prose_ranges"]), 2)
        first = result["prose_ranges"][0]
        self.assertEqual(raw[first["start"]:first["end"]], "До блока.\n")

    def test_no_state_change_can_be_disallowed_explicitly(self):
        result = self.validate("Только проза.", allow_no_state_change=False)
        self.assertEqual(result["status"], "invalid")
        self.assertTrue(any(x["code"] == "no_state_change_disallowed" for x in result["diagnostics"]))

    def test_tracker_update_whitespace_variant_is_detected(self):
        result = self.validate("[TRACKER UPDATE]x[/TRACKER_UPDATE]")
        self.assertTrue(result["diagnostics"])

    def test_prose_only_is_valid_no_state_change(self):
        result = self.validate("Она закрыла дверь и прислушалась к шагам за стеной.")
        self.assertEqual(result["status"], "valid_no_state_change")
        self.assertTrue(result["valid"])

    def test_valid_event_and_update(self):
        raw = """Торговец передал ключ стражнику.
[EVENT|E12|Day 7, 14:20|chr_01, chr_02|передал ключ|ключ перешёл стражнику|стражник получил доступ|P1]
[TRACKER_UPDATE]
type: item
id: key_01
field: owner
scope: mutable
ref: E12
was: chr_01
now: chr_02
cause: передача ключа
when: Day 7, 14:20
certainty: confirmed
status: active
[/TRACKER_UPDATE]"""
        result = self.validate(raw, known_event_ids={"E11"}, last_event_seq=11)
        self.assertEqual(result["status"], "valid")
        self.assertEqual(result["blocks"]["events"][0]["actors"], ["chr_01", "chr_02"])
        self.assertEqual(result["blocks"]["updates"][0]["ref"], "E12")

    def test_rejects_unknown_registry_field(self):
        raw = """[TRACKER_UPDATE]
type: character
id: chr_01
field: current_mood
scope: mutable
ref: E1
was: calm
now: afraid
cause: threat
when: Day 1, 10:00
certainty: confirmed
status: active
[/TRACKER_UPDATE]"""
        result = self.validate(raw)
        self.assertEqual(result["status"], "invalid")
        self.assertTrue(any(x["code"] == "registry" for x in result["diagnostics"]))

    def test_rejects_invalid_time_and_empty_event_actor(self):
        raw = "[EVENT|E1|Day 1 10:00||открыл дверь|дверь открылась|путь свободен|P1]"
        result = self.validate(raw)
        codes = {x["code"] for x in result["diagnostics"]}
        self.assertIn("pattern", codes)
        self.assertIn("required_field", codes)

    def test_rejects_unbracketed_array(self):
        raw = """[TRACKER_UPDATE]
type: secret
id: secret_1
field: known_by
scope: mutable
ref: E1
was: nobody
now: chr_01
cause: признался
when: Day 1, 10:00
certainty: confirmed
status: active
source: письмо
reveal_condition: признание
known_by: chr_01, chr_02
[/TRACKER_UPDATE]"""
        result = self.validate(raw)
        self.assertTrue(any(x["code"] == "array" for x in result["diagnostics"]))

    def test_rejects_malformed_control_tag(self):
        result = self.validate("[TRACKER_UPDATE ]oops[/TRACKER_UPDATE]")
        self.assertEqual(result["status"], "invalid")
        self.assertTrue(result["diagnostics"])

    def test_rejects_event_nested_inside_tracker_update(self):
        raw = """[TRACKER_UPDATE]
[EVENT|E1|Day 1, 10:00|chr_1|действие|результат|последствие|P1]
[/TRACKER_UPDATE]"""
        result = self.validate(raw)
        self.assertTrue(any(x["code"] == "nested_control_block" for x in result["diagnostics"]))

    def test_rejects_duplicate_tracker_blocks(self):
        result = self.validate("[TRACKER_UPDATE]x[/TRACKER_UPDATE][TRACKER_UPDATE]y[/TRACKER_UPDATE]")
        self.assertTrue(any(x["code"] == "block_count" for x in result["diagnostics"]))

    def test_valid_location_init(self):
        raw = """[INIT:LOCATION]
identity: Старая башня
appearance: каменная башня с обрушенной крышей
atmosphere: сыро и тихо
[/INIT:LOCATION]"""
        result = self.validate(raw)
        self.assertEqual(result["status"], "valid")
        self.assertEqual(result["blocks"]["inits"][0]["card_type"], "location")

    def test_valid_offscreen_event(self):
        raw = "[EVENT|E1|Day 1, 10:00|chr_1|услышал выстрел|выстрел подтверждён|герой узнал об угрозе|P2|offscreen|channel:свидетель сообщил]"
        result = self.validate(raw)
        self.assertEqual(result["status"], "valid", result["diagnostics"])
        self.assertEqual(result["blocks"]["events"][0]["channel"], "свидетель сообщил")

    def test_valid_chapter_and_arc_summaries(self):
        raw = """[SUMMARY:CHAPTER|1|E1-E2|2|герой прибыл|получил ключ|долг аптекарю|тайна башни]
[SUMMARY:ARC|Поиск ключа|главы 1-2|2|ключ найден|долг остаётся]"""
        result = self.validate(raw, known_event_ids={"E1", "E2"}, last_event_seq=2)
        self.assertEqual(result["status"], "valid", result["diagnostics"])
        self.assertEqual([x["kind"] for x in result["blocks"]["summaries"]], ["chapter", "arc"])

    def test_multiple_update_records_use_only_triple_hyphen_separator(self):
        raw = """[TRACKER_UPDATE]
type: item
id: key_1
field: owner
scope: mutable
ref: E1
was: nobody
now: chr_1
cause: герой поднял ключ
when: Day 1, 10:00
certainty: confirmed
status: active
---
type: item
id: key_1
field: condition
scope: mutable
ref: E1
was: hidden
now: visible
cause: герой поднял ключ
when: Day 1, 10:00
certainty: confirmed
status: active
[/TRACKER_UPDATE]"""
        result = self.validate(raw, known_event_ids={"E1"})
        self.assertEqual(result["status"], "valid", result["diagnostics"])
        self.assertEqual(len(result["blocks"]["updates"]), 2)

    def test_crossed_paired_tags_are_rejected(self):
        raw = "[TRACKER_UPDATE][SCENE]North / Inn / Day 1, 10:00 / rain\npresent: hero\ngoal: leave[/TRACKER_UPDATE][/SCENE]"
        result = self.validate(raw)
        self.assertEqual(result["status"], "invalid")
        self.assertTrue(any(x["code"] == "misnested_tag" for x in result["diagnostics"]))

    def test_duplicate_current_scene_blocks_are_rejected(self):
        scene = "[SCENE]\nNorth / Inn / Day 1, 10:00 / rain\npresent: hero\ngoal: leave\n[/SCENE]"
        result = self.validate(scene + "\n" + scene)
        self.assertTrue(any(x["code"] == "block_count" for x in result["diagnostics"]))

    def test_duplicate_summary_kind_is_rejected(self):
        raw = "[SUMMARY:GLOBAL|one|stakes|threads|0]\n[SUMMARY:GLOBAL|two|stakes|threads|0]"
        result = self.validate(raw)
        self.assertTrue(any(x["code"] == "block_count" for x in result["diagnostics"]))

    def test_valid_scene(self):
        raw = """[SCENE]
Север / таверна / Day 2, 09:15 / дождь
present: герой у окна
goal: выяснить, кто оставил письмо
[/SCENE]"""
        result = self.validate(raw)
        self.assertEqual(result["status"], "valid")
        self.assertEqual(result["blocks"]["scenes"][0]["location"], "таверна")

    def test_valid_init_and_summary(self):
        raw = """[INIT:CHARACTER]
identity: Лиан
voice: тихий, сдержанный
[/INIT:CHARACTER]
[SUMMARY:GLOBAL|Лиан прибыл в город|найти лекаря|долг аптекарю|3]"""
        result = self.validate(raw)
        self.assertEqual(result["status"], "valid")

    def test_summary_last_event_id_must_match_branch_head(self):
        raw = "[SUMMARY:GLOBAL|synopsis|stakes|thread_1|0]"
        result = self.validate(raw, known_event_ids={"E1"}, last_event_seq=1)
        self.assertTrue(any(x["code"] == "summary_event_ref" for x in result["diagnostics"]))

    def test_summary_with_branch_head_reference_is_valid(self):
        raw = "[SUMMARY:GLOBAL|synopsis|stakes|thread_1|1]"
        result = self.validate(raw, known_event_ids={"E1"}, last_event_seq=1)
        self.assertEqual(result["status"], "valid", result["diagnostics"])

    def test_event_actor_list_rejects_empty_entries(self):
        raw = "[EVENT|E1|Day 1, 10:00|chr_1,,chr_2|действие|результат|последствие|P1]"
        result = self.validate(raw)
        self.assertTrue(any(x["code"] == "required_field" for x in result["diagnostics"]))

    def test_dynamic_fact_id_registry_placeholder_is_resolved(self):
        raw = """[TRACKER_UPDATE]
type: character
id: chr_01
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
        result = self.validate(raw, known_event_ids={"E1"})
        self.assertEqual(result["status"], "valid", result["diagnostics"])

    def test_immutable_field_requires_explicit_user_correction(self):
        raw = """[TRACKER_UPDATE]
type: character
id: chr_01
field: history.injury_event
scope: immutable
ref: E1
was: none
now: E1
cause: correction
when: Day 1, 10:00
certainty: confirmed
status: active
[/TRACKER_UPDATE]"""
        self.assertEqual(self.validate(raw, known_event_ids={"E1"})["status"], "invalid")
        self.assertEqual(self.validate(raw, known_event_ids={"E1"}, user_correction=True)["status"], "valid")

    def test_rejects_unresolved_branch_event_reference(self):
        raw = """[TRACKER_UPDATE]
type: item
id: key_01
field: owner
scope: mutable
ref: E99
was: a
now: b
cause: передача
when: Day 1, 10:00
certainty: confirmed
status: active
[/TRACKER_UPDATE]"""
        result = self.validate(raw, known_event_ids={"E1"})
        self.assertTrue(any(x["code"] == "unresolved_event_ref" for x in result["diagnostics"]))

if __name__ == "__main__":
    unittest.main()
