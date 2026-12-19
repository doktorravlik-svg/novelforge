"""Portable runtime builder checks (Phase 6 slice 16, p. 306).

Two layers:
1. Static contract of ``build_portable_runtime.bat``: Python 3.14 embeddable
   pin, ``._pth`` patch guards (anchored FINDSTR searches so the commented
   ``#import site`` is never mistaken for an active line, and ``..`` is
   appended exactly once), ``sqlite3.dll`` presence check, core-dependency
   install limited to the packages declared in ``pyproject.toml`` (requests,
   jsonschema, json-repair, mistune — dev/docx extras excluded), and the
   smoke steps (core import, ``python -m novelforge_runtime``, temp DB open).
2. Live smoke of the *built* ``runtime_py\\python.exe`` when it exists:
   same checks the builder runs, executed by the embedded interpreter.
   Skipped (not failed) when the portable runtime has not been built.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RUNTIME_PY = ROOT / "runtime_py"
EMBEDDED_PYTHON = RUNTIME_PY / "python.exe"
BUILDER = ROOT / "build_portable_runtime.bat"

CORE_DEPS = ("requests", "jsonschema", "json-repair", "mistune")
EXCLUDED_DEPS = ("transformers", "sentencepiece", "protobuf", "python-docx", "pytest")


def _run_embedded(code: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(EMBEDDED_PYTHON), "-c", code],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )


class PortableBuilderStaticTests(unittest.TestCase):
    def setUp(self) -> None:
        self.builder = BUILDER.read_text(encoding="utf-8")

    def test_builder_exists_and_pins_embeddable(self) -> None:
        self.assertTrue(BUILDER.is_file())
        self.assertIn("python-%PYVER%-embed-amd64.zip", self.builder)
        self.assertIn("3.14", self.builder)

    def test_pth_patch_guards_are_anchored(self) -> None:
        # A plain /C:"import site" search also matches the commented
        # "#import site" template line, so the patch would never apply.
        self.assertIn('findstr /B /C:"import site"', self.builder)
        self.assertIn('findstr /B /C:".."', self.builder)
        self.assertNotIn('findstr /C:"import site"', self.builder)

    def test_sqlite3_dll_is_verified(self) -> None:
        self.assertIn('"%RUNTIME_DIR%\\sqlite3.dll"', self.builder)
        self.assertIn("import sqlite3", self.builder)

    def test_only_core_dependencies_are_installed(self) -> None:
        self.assertIn("pip install", self.builder)
        for dep in CORE_DEPS:
            self.assertIn(f'"{dep}>=', self.builder, dep)
        install_line = next(
            line for line in self.builder.splitlines() if "pip install" in line
        )
        for dep in EXCLUDED_DEPS:
            self.assertNotIn(dep, install_line)

    def test_smoke_steps_are_present(self) -> None:
        self.assertIn("import mistune, requests, jsonschema", self.builder)
        self.assertIn("-m novelforge_runtime --help", self.builder)
        self.assertIn("ensure_branch('smoke', 'story', 'chat')", self.builder)


@unittest.skipUnless(EMBEDDED_PYTHON.is_file(), "runtime_py\\python.exe not built")
class BuiltPortableRuntimeSmokeTests(unittest.TestCase):
    def test_sqlite3_dll_present_and_importable(self) -> None:
        self.assertTrue((RUNTIME_PY / "sqlite3.dll").is_file())
        proc = _run_embedded("import sqlite3; print(sqlite3.sqlite_version)")
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_core_dependencies_import_from_site_packages(self) -> None:
        proc = _run_embedded(
            "import sys; assert any('site-packages' in p for p in sys.path);"
            " import mistune, requests, jsonschema; print('core deps OK')"
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("core deps OK", proc.stdout)

    def test_cli_entrypoint_runs(self) -> None:
        proc = subprocess.run(
            [str(EMBEDDED_PYTHON), "-m", "novelforge_runtime", "--help"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_temp_database_opens(self) -> None:
        code = (
            "import tempfile, os; from novelforge_adapter import Adapter;"
            " fd, p = tempfile.mkstemp(suffix='.db'); os.close(fd);"
            " a = Adapter(p, {'default_scope_policy': 'quarantine',"
            " 'dynamic_path_rules': [], 'fields': {}});"
            " a.ensure_branch('smoke', 'story', 'chat'); a.close(); os.unlink(p);"
            " print('temp DB open OK')"
        )
        proc = _run_embedded(code)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("temp DB open OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
