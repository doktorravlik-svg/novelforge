#!/usr/bin/env python3
"""Fast static lint-gate for the NovelForge test suite (zero-dependency).

Enforces the project test standard documented in pyproject.toml:
  1. tests/ must not import pytest.
  2. tests/ must not import versioned ``novelforge_adapter0_1_*`` shims
     (use the ``novelforge_adapter`` facade so classes stay singletons).
  3. Every ``tests/test_*.py`` must expose at least one ``unittest.TestCase``
     subclass OR a ``load_tests`` protocol (pytest-style modules bridged via
     ``helpers.make_load_tests``).

Exit code 0 = all rules satisfied, 1 = violations found.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"

PYTEST_RE = re.compile(r"^\s*(?:import\s+pytest|from\s+pytest\b)", re.MULTILINE)
VERSIONED_RE = re.compile(r"novelforge_adapter0_1_\d+")
TESTCASE_RE = re.compile(r"unittest\.TestCase")
LOAD_TESTS_RE = re.compile(r"^\s*(?:load_tests\s*=|def\s+load_tests\b)", re.MULTILINE)


def main() -> int:
    violations: list[str] = []
    files = sorted(TESTS.glob("test_*.py"))
    if not files:
        print("lint-gate: no test files found", file=sys.stderr)
        return 1

    for path in files:
        text = path.read_text(encoding="utf-8")
        if PYTEST_RE.search(text):
            violations.append(f"{path.name}: imports pytest (forbidden)")
        if VERSIONED_RE.search(text):
            violations.append(f"{path.name}: imports versioned novelforge_adapter0_1_* (use facade)")
        if not TESTCASE_RE.search(text) and not LOAD_TESTS_RE.search(text):
            violations.append(f"{path.name}: no unittest.TestCase and no load_tests bridge")

    if violations:
        print("lint-gate: FAIL")
        for item in violations:
            print("  - " + item)
        return 1

    print(f"lint-gate: OK ({len(files)} test files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())