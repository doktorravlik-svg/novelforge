"""Phase 6 slice 11: Backup download in the UI (Plan.md p. 303).

Contract: the web UI offers only a verified ``.db`` download via a thin
HTTP endpoint over ``create_backup`` (``Content-Disposition: attachment``).
Restore stays CLI-only on a closed application — the UI shows the
instruction/gate and never replaces the live database from the browser.
"""

import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter import Adapter
from novelforge_runtime.backup import _validate

REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [],
    "fields": {"character.name": "mutable", "location.name": "mutable"},
}


class _Client:
    provider_name = "mock-provider"

    def health(self):
        return {"model": "mock"}

    def chat(self, messages, model=None, profile=None, **kwargs):
        return "Mock prose."


class _Runtime:
    def __init__(self):
        self.client = _Client()
        self.model = "mock-model"
        self.profile_name = "custom"

    def cancel_generation(self, request_uid):
        return False


class BackupDownloadHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmp.name) / "novelforge.db")
        self.adapter = Adapter(db_path, REGISTRY)
        self.adapter.ensure_branch("b1", "story-1", "chat-1")
        from novelforge_runtime.web import create_server
        self.server = create_server(self.adapter, _Runtime(), port=0)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_port
        self.db_dir = Path(self.tmp.name)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.adapter.close()
        self.tmp.cleanup()

    def test_download_returns_verified_sqlite_attachment(self):
        with urlopen(self.base + "/api/backup/download", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            disposition = resp.headers.get("Content-Disposition") or ""
            self.assertIn("attachment", disposition)
            self.assertIn(".db", disposition)
            payload = resp.read()
        self.assertTrue(payload.startswith(b"SQLite format 3\x00"))
        # The served bytes are a validated NovelForge backup copy.
        probe = self.db_dir / "downloaded.db"
        probe.write_bytes(payload)
        result = _validate(probe)
        self.assertEqual(result["integrity"], "ok")
        # Temp snapshot file must not leak beside the live database.
        leftovers = [p for p in self.db_dir.iterdir()
                     if p.name.startswith(".novelforge-backup-")]
        self.assertEqual(leftovers, [])

    def test_live_database_untouched_by_download(self):
        before = self.adapter.get_state_version("b1")
        with urlopen(self.base + "/api/backup/download", timeout=10) as resp:
            resp.read()
        self.assertEqual(self.adapter.get_state_version("b1"), before)
        self.assertTrue((self.db_dir / "novelforge.db").is_file())


if __name__ == "__main__":
    unittest.main()
