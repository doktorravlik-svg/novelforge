"""Behavioral runner must load the complete production field registry."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from run_behavioral_tests import load_registry, ADAPTER_VERSION

class BehavioralRunnerRegistryTests(unittest.TestCase):
    def test_loads_full_repository_registry(self):
        registry = load_registry(str(ROOT / "novelforge_fields.registry.json"))
        self.assertGreaterEqual(len(registry["fields"]), 20)
        patterns = {x["pattern"] for x in registry.get("dynamic_path_rules", [])}
        self.assertIn("character.knows.<fact_id>", patterns)
        self.assertIn("relationship.trust.<entity_id>", patterns)

    def test_runner_uses_current_adapter_release(self):
        self.assertEqual(ADAPTER_VERSION, "0.1.10.0-rc1")

if __name__ == "__main__":
    unittest.main()
