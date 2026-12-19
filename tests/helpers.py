"""Shared zero-dependency test helpers for the NovelForge Adapter suite.

Every test module should subclass :class:`AdapterTestCase` instead of creating
throw-away SQLite files by hand. The base class owns a ``TemporaryDirectory``
(so no ``-wal``/``-shm`` files leak on Windows when ``setUp`` fails), exposes a
ready-to-use :class:`~novelforge_adapter.Adapter` and offers small builders for
the common Project -> Book -> Chapter -> Scene hierarchy.

The module intentionally imports the *facade* ``novelforge_adapter`` so that
``isinstance`` / ``except StorageError`` checks keep working across the whole
suite (no ``importlib`` re-loading of ``novelforge_adapter0.1.4.py``).
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from novelforge_adapter import (  # noqa: E402  (import after sys.path tweak)
    Adapter,
    StorageError,
    VersionConflict,
    SCHEMA_VERSION,
    ADAPTER_RELEASE,
)

DEFAULT_REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [],
    "fields": {"item.owner": "mutable"},
}


class AdapterTestCase(unittest.TestCase):
    """Base class that manages a temporary SQLite database and Adapter."""

    REGISTRY = DEFAULT_REGISTRY

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = os.path.join(self._tmp.name, "adapter.db")
        self.adapter: Adapter | None = None

    def make_adapter(
        self,
        branch_uid: str = "b1",
        story_uid: str = "story-1",
        chat_uid: str = "chat-1",
        registry: dict | None = None,
        path: str | None = None,
    ) -> Adapter:
        """Create an Adapter on a fresh branch and register it for cleanup."""
        db_path = path or self.path
        adapter = Adapter(db_path, registry or self.REGISTRY)
        self.addCleanup(adapter.close)
        adapter.ensure_branch(branch_uid, story_uid, chat_uid)
        self.adapter = adapter
        return adapter

    def add_hierarchy(
        self,
        adapter: Adapter,
        story_uid: str = "story-1",
        project_uid: str = "p1",
        book_uid: str = "bk1",
        chapter_uid: str = "ch1",
        scene_uid: str = "sc1",
    ) -> None:
        """Insert a minimal Project -> Book -> Chapter -> Scene hierarchy."""
        conn = adapter.db.conn
        conn.execute(
            "INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)",
            (project_uid, story_uid, "Project", "", "{}", 1, 1),
        )
        conn.execute(
            "INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)",
            (book_uid, project_uid, None, "Book", 0, "planned", "{}", 1, 1),
        )
        conn.execute(
            "INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (chapter_uid, book_uid, None, 1, 0, "Chapter", "planned", None, None, None, "{}", 1, 1),
        )
        conn.execute(
            "INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (scene_uid, chapter_uid, 1, 0, "Scene", "planned", None, None, None, "{}", 1, 1),
        )
        conn.commit()


__all__ = [
    "AdapterTestCase",
    "DEFAULT_REGISTRY",
    "Adapter",
    "StorageError",
    "VersionConflict",
    "SCHEMA_VERSION",
    "ADAPTER_RELEASE",
]


def make_load_tests():
    """Build a ``load_tests`` protocol that collects module-level ``test_*``.

    Test modules that keep the historical pytest-style layout (plain functions
    instead of ``unittest.TestCase`` subclasses) can do::

        from helpers import make_load_tests
        load_tests = make_load_tests()

    This makes them discoverable by ``python -m unittest discover`` without any
    third-party dependency and without rewriting every test body. The caller's
    module globals are captured live, so functions defined *after* this call are
    still collected.
    """
    import inspect

    caller_globals = inspect.currentframe().f_back.f_globals

    def load_tests(loader, tests, pattern):  # noqa: ARG001 (protocol signature)
        suite = unittest.TestSuite()
        for name, obj in sorted(caller_globals.items()):
            if name.startswith("test_") and callable(obj):
                suite.addTest(unittest.FunctionTestCase(obj, description=name))
        return suite

    return load_tests