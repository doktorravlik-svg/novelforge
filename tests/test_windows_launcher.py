"""Static safety checks for the Windows double-click launcher."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class WindowsLauncherTests(unittest.TestCase):
    def test_launcher_files_exist(self):
        for name in ("novelforge_menu.bat", "setup_novelforge.bat", "novelforge.local.bat.example"):
            self.assertTrue((ROOT / name).is_file(), name)

    def test_menu_uses_cli_and_loopback_only(self):
        menu = (ROOT / "novelforge_menu.bat").read_text(encoding="utf-8")
        self.assertIn("serve", menu)
        self.assertIn("health", menu)
        self.assertIn("backup", menu)
        self.assertIn("restore", menu)
        self.assertIn("127.0.0.1", menu)
        self.assertIn("NOVELFORGE_DB_PATH", menu)
        self.assertIn("NOVELFORGE_PROVIDER", menu)
        self.assertIn("NOVELFORGE_PROVIDERS_PATH", menu)
        self.assertNotIn('--api "%KOBOLDCPP_API%"', menu)

    def test_example_config_has_no_secrets_and_uses_environment(self):
        config = (ROOT / "novelforge.local.bat.example").read_text(encoding="utf-8")
        self.assertIn("KOBOLDCPP_API", config)
        self.assertIn("NOVELFORGE_CORE_PATH", config)
        self.assertNotIn("password=", config.lower())
        self.assertNotIn("api_key=", config.lower())


if __name__ == "__main__":
    unittest.main()
