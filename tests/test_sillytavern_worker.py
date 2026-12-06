"""Smoke tests for the persistent SillyTavern JSONL worker."""
import json
import os
import time
from contextlib import contextmanager
import subprocess
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "sillytavern-server-plugin" / "worker.py"
REGISTRY = ROOT / "novelforge_fields.registry.json"


@contextmanager
def opened_database(path):
    db = sqlite3.connect(path)
    try:
        yield db
        db.commit()
    finally:
        db.close()


class SillyTavernWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        env = os.environ.copy()
        self.db_path = Path(self.temp.name) / "worker.sqlite3"
        env["NOVELFORGE_DB_PATH"] = str(self.db_path)
        env["NOVELFORGE_REGISTRY_PATH"] = str(REGISTRY)
        self.next_id = 1
        self.process = subprocess.Popen(
            [sys.executable, str(WORKER)], cwd=ROOT, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", bufsize=1)
        health = self.call("health")
        self.assertEqual(health["schema_version"], "0.1.14")
        self.assertEqual(health["adapter_release"], "0.1.15.0-rc1")

    def tearDown(self):
        if self.process.poll() is None:
            if self.process.stdin and not self.process.stdin.closed:
                self.process.stdin.close()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                self.process.wait(timeout=5)
        for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
            if stream and not stream.closed:
                stream.close()
        # On Windows, SQLite file locks can linger briefly after process exit.
        # Retry the temp-dir cleanup to avoid spurious PermissionError.
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                self.temp.cleanup()
                return
            except PermissionError:
                time.sleep(0.3)
        import shutil
        shutil.rmtree(self.temp.name, ignore_errors=True)
        self.temp._closed = True

    def call(self, op, args=None):
        request_id = self.next_id
        self.next_id += 1
        self.process.stdin.write(json.dumps({"id": request_id, "op": op, "args": args or {}}, ensure_ascii=False) + "\n")
        self.process.stdin.flush()
        response = json.loads(self.process.stdout.readline())
        self.assertEqual(response["id"], request_id)
        if not response["ok"]:
            raise AssertionError(response["error"])
        return response["result"]

    def test_persistent_worker_creates_freeform_candidate(self):
        self.call("ensure_branch", {"branch_uid":"b1", "story_uid":"s1", "chat_uid":"c1"})
        with opened_database(self.db_path) as db:
            db.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)",
                       ("p1","s1","Project","","{}",1,1))
            db.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)",
                       ("book1","p1",None,"Book",0,"planned","{}",1,1))
            db.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       ("chapter1","book1",None,1,0,"Chapter","planned",None,None,None,"{}",1,1))
            db.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       ("scene1","chapter1",1,0,"Scene","planned",None,None,None,"{}",1,1))
        targets = self.call("list_writing_targets", {"branch_uid":"b1"})
        self.assertEqual([row["chapter_uid"] for row in targets["chapters"]], ["chapter1"])
        self.assertEqual([row["scene_uid"] for row in targets["scenes"]], ["scene1"])
        document = self.call("create_freeform_document", {
            "branch_uid":"b1", "document_uid":"doc1", "title":"Standalone"})
        self.assertEqual(document["document_uid"], "doc1")
        result = self.call("create_candidate_from_raw", {
            "branch_uid":"b1", "object_type":"freeform", "object_uid":"doc1",
            "raw_text":"Дождь застучал по крыше. Путник вошёл в дом.",
            "expected_version":1, "mode":"Novel", "task":"freeform_generation",
            "source_message_uid":"m1", "source_swipe_uid":"sw1", "source_revision":1,
            "capture_fidelity":"stream_snapshot_pre_cleanup"})
        self.assertEqual(result["status"], "candidate_created")
        self.assertEqual(result["candidate"]["document_uid"], "doc1")
        metadata = json.loads(result["candidate"]["metadata"])
        self.assertEqual(metadata["generation"]["capture_fidelity"], "stream_snapshot_pre_cleanup")
        drafts = self.call("list_freeform_drafts", {"branch_uid":"b1", "document_uid":"doc1"})
        self.assertEqual(len(drafts["drafts"]), 1)
        draft_uid = drafts["drafts"][0]["draft_uid"]
        reviewed = self.call("review_freeform_draft", {
            "branch_uid":"b1", "document_uid":"doc1", "draft_uid":draft_uid})
        self.assertEqual(reviewed["status"], "review")
        accepted = self.call("accept_freeform_draft", {
            "branch_uid":"b1", "document_uid":"doc1", "draft_uid":draft_uid})
        self.assertEqual(accepted["status"], "accepted")

    def test_worker_creates_and_reviews_scene_candidate(self):
        self.call("ensure_branch", {"branch_uid":"scene-branch", "story_uid":"scene-story", "chat_uid":"scene-chat"})
        with sqlite3.connect(self.db_path) as db:
            db.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)",
                       ("scene-project","scene-story","Project","","{}",1,1))
            db.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)",
                       ("scene-book","scene-project",None,"Book",0,"planned","{}",1,1))
            db.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       ("scene-chapter","scene-book",None,1,0,"Chapter","planned",None,None,None,"{}",1,1))
            db.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       ("scene-target","scene-chapter",1,0,"Scene","planned",None,None,None,"{}",1,1))
        result = self.call("create_candidate_from_raw", {
            "branch_uid":"scene-branch", "object_type":"scene", "object_uid":"scene-target",
            "raw_text":"Герой остановился у ворот.",
            "mode":"Novel", "task":"scene_generation",
            "source_message_uid":"scene-message", "source_swipe_uid":"scene-swipe", "source_revision":1})
        self.assertEqual(result["status"], "candidate_created")
        drafts = self.call("list_drafts", {
            "branch_uid":"scene-branch", "object_type":"scene", "object_uid":"scene-target"})
        self.assertEqual(len(drafts["drafts"]), 1)
        reviewed = self.call("review_draft", {
            "branch_uid":"scene-branch", "object_type":"scene", "object_uid":"scene-target",
            "draft_uid":drafts["drafts"][0]["draft_uid"]})
        self.assertEqual(reviewed["status"], "review")

    def test_rp_turn_persists_state_without_creating_manuscript_candidate(self):
        self.call("ensure_branch", {"branch_uid":"rp-branch", "story_uid":"rp-story", "chat_uid":"rp-chat"})
        raw = """Кай открыл дверь и вошёл в зал.
[EVENT|E1|Day 1, 10:05|chr_a|открыл дверь|дверь открыта|Кай вошёл в зал|P1]
[TRACKER_UPDATE]
type: item
id: key_a
field: owner
scope: mutable
ref: E1
was: nobody
now: chr_a
cause: Кай открыл дверь
when: Day 1, 10:05
certainty: confirmed
status: active
[/TRACKER_UPDATE]"""
        result = self.call("orchestrate_strict", {
            "branch_uid":"rp-branch", "message_uid":"rp-message", "swipe_uid":"rp-swipe",
            "source_revision":1, "raw_text":raw, "mode":"RP", "task":"rp_turn",
            "persist_state":True})
        self.assertEqual(result["commit"], "committed")
        self.assertEqual(result["validation"]["status"], "valid")
        with sqlite3.connect(self.db_path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events WHERE branch_uid='rp-branch'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ledger WHERE branch_uid='rp-branch'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM writing_freeform_drafts WHERE branch_uid='rp-branch'").fetchone()[0], 0)
        self.assertEqual(self.process.poll(), None)

    def test_worker_rejects_unknown_operation(self):
        self.process.stdin.write(json.dumps({"id":99,"op":"shell","args":{}}) + "\n")
        self.process.stdin.flush()
        response = json.loads(self.process.stdout.readline())
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["type"], "StorageError")


if __name__ == "__main__":
    unittest.main()