"""Static safety checks for the Windows double-click launcher."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class WindowsLauncherTests(unittest.TestCase):
    def test_launcher_files_exist(self):
        for name in ("novelforge_menu.bat", "setup_novelforge.bat", "novelforge.local.bat.example", "local_test_runner.bat", "tools/local_test_runner.py", "build_portable_runtime.bat"):
            self.assertTrue((ROOT / name).is_file(), name)

    def test_menu_uses_cli_and_loopback_only(self):
        menu = (ROOT / "novelforge_menu.bat").read_text(encoding="utf-8")
        self.assertIn("serve", menu)
        self.assertIn("health", menu)
        self.assertIn("backup", menu)
        self.assertIn("restore", menu)
        self.assertIn("Local diagnostics and tests", menu)
        self.assertIn("choice /c 123456789A0", menu)
        self.assertIn('call "%CD%\\local_test_runner.bat"', menu)
        self.assertIn("127.0.0.1", menu)
        self.assertIn("NOVELFORGE_DB_PATH", menu)
        self.assertIn("NOVELFORGE_PROVIDER", menu)
        self.assertIn("NOVELFORGE_PROVIDERS_PATH", menu)
        self.assertNotIn('--api "%KOBOLDCPP_API%"', menu)

    def test_local_test_runner_offers_safe_and_opt_in_live_modes(self):
        launcher = (ROOT / "local_test_runner.bat").read_text(encoding="utf-8")
        runner = (ROOT / "tools" / "local_test_runner.py").read_text(encoding="utf-8")
        self.assertIn("--suite quick", launcher)
        self.assertIn("--suite full", launcher)
        self.assertIn("--live-generation", launcher)
        self.assertIn("--interactive-manual", launcher)
        self.assertIn("guided manual checklist", launcher)
        self.assertIn("temporary SQLite database", launcher)
        self.assertIn("GUIDED_MANUAL_CASES", runner)
        self.assertIn("manual_failed", runner)
        self.assertIn("runtime_diagnostics.jsonl", runner)
        self.assertIn("manuscript_database_modified", runner)
        self.assertIn("runtime_diagnostics_sanitized.jsonl", runner)
        self.assertIn('"--stream"', runner)
        cli = (ROOT / "novelforge_runtime" / "cli.py").read_text(encoding="utf-8")
        self.assertIn("--quiet-stream", cli)
        self.assertIn("args.stream and not args.quiet_stream", cli)

    def test_menu_prefers_portable_runtime_when_present(self):
        menu = (ROOT / "novelforge_menu.bat").read_text(encoding="utf-8")
        self.assertIn('if exist "runtime_py\\python.exe" set "PYTHON_EXE=%CD%\\runtime_py\\python.exe"', menu)
        self.assertIn('if not defined PYTHON_EXE set "PYTHON_EXE=python"', menu)
        self.assertIn('"%PYTHON_EXE%" -m novelforge_runtime', menu)
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("runtime_py/", gitignore)

    def test_example_config_has_no_secrets_and_uses_environment(self):
        config = (ROOT / "novelforge.local.bat.example").read_text(encoding="utf-8")
        self.assertIn("KOBOLDCPP_API", config)
        self.assertIn("NOVELFORGE_CORE_PATH", config)
        self.assertNotIn("password=", config.lower())
        self.assertNotIn("api_key=", config.lower())


if __name__ == "__main__":
    unittest.main()
