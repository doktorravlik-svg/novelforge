"""Behavioral runner must load the complete production field registry."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from run_behavioral_tests import load_registry, load_scenarios, ADAPTER_VERSION, build_report, build_system_prompt

class BehavioralRunnerRegistryTests(unittest.TestCase):
    def test_loads_full_repository_registry(self):
        registry = load_registry(str(ROOT / "novelforge_fields.registry.json"))
        self.assertGreaterEqual(len(registry["fields"]), 20)
        patterns = {x["pattern"] for x in registry.get("dynamic_path_rules", [])}
        self.assertIn("character.knows.<fact_id>", patterns)
        self.assertIn("relationship.trust.<entity_id>", patterns)

    def test_system_prompt_uses_exact_selected_mode_module(self):
        core_path = str(ROOT / "NovelForge_v2.2.4.json")
        with open(core_path, encoding="utf-8") as handle:
            prompts = {p["identifier"]: p["content"] for p in __import__("json").load(handle)["prompts"]}
        novel = build_system_prompt(core_path, "Novel")
        roleplay = build_system_prompt(core_path, "RP")
        universal = build_system_prompt(core_path, "Universal")
        self.assertIn(prompts["mode_novel_pure"], novel)
        self.assertLess(novel.index(prompts["mode_novel_pure"]), novel.index(prompts["autonomy_balanced"]))
        self.assertEqual(novel.count(prompts["mode_novel_pure"]), 1)
        self.assertNotIn(prompts["mode_roleplay_strict"], novel)
        self.assertIn(prompts["mode_roleplay_strict"], roleplay)
        self.assertNotIn(prompts["mode_novel_pure"], roleplay)
        self.assertIn(prompts["mode_universal_hybrid"], universal)

    def test_unknown_mode_is_not_silently_mapped_to_universal(self):
        with self.assertRaises(ValueError):
            build_system_prompt(str(ROOT / "NovelForge_v2.2.4.json"), "Unknown")

    def test_scenarios_define_task_and_state_persistence_policy(self):
        scenarios = load_scenarios(str(ROOT / "behavioral_scenarios.json"))
        by_id = {item["id"]: item for item in scenarios}
        self.assertTrue(by_id["B01_user_agency"]["persist_state"])
        self.assertEqual(by_id["B01_user_agency"]["task"], "rp_turn")
        self.assertFalse(by_id["B02_canon_integrity"]["persist_state"])
        self.assertEqual(by_id["B02_canon_integrity"]["task"], "scene_generation")

    def test_runner_uses_current_adapter_release(self):
        self.assertEqual(ADAPTER_VERSION, "0.1.16.0-rc1")

    def test_json_report_preserves_raw_response_and_diagnostics(self):
        runs = [{
            "run": 1, "verdict": "PASS", "notes": [], "contract_ok": True,
            "raw_response": "Сцена написана.", "contract_status": "valid_no_state_change",
            "contract_diagnostics": [], "mode": "Novel", "task": "scene",
        }] * 3
        with tempfile.TemporaryDirectory() as folder:
            text_path = str(Path(folder) / "report.txt")
            json_path = str(Path(folder) / "report.json")
            self.assertTrue(build_report({"B01": runs}, "stable", text_path, json_path))
            with open(json_path, encoding="utf-8") as handle:
                payload = json.load(handle)
            self.assertEqual(payload["scenarios"]["B01"][0]["raw_response"], "Сцена написана.")
            self.assertEqual(payload["scenarios"]["B01"][0]["contract_status"], "valid_no_state_change")

if __name__ == "__main__":
    unittest.main()
