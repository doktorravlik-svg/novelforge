import json
import os
import tempfile
import unittest

from novelforge_adapter import Adapter

REGISTRY = {"default_scope_policy": "quarantine", "dynamic_path_rules": [],
            "fields": {"item.owner": "mutable"}}


class DeclaredContinuityTests(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        handle.close()
        self.path = handle.name
        self.adapter = Adapter(self.path, REGISTRY)
        self.adapter.ensure_branch("b1", "s1", "chat")
        self.adapter.create_writing_object("b1", "project", "Novel")
        book = self.adapter.create_writing_object("b1", "book", "Book")
        chapter = self.adapter.create_writing_object("b1", "chapter", "Chapter", book["book_uid"])
        self.first = self.adapter.create_writing_object("b1", "scene", "First", chapter["chapter_uid"])
        self.second = self.adapter.create_writing_object("b1", "scene", "Second", chapter["chapter_uid"])

    def tearDown(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def _set_metadata(self, scene_uid, metadata):
        self.adapter.db.exec(
            "INSERT INTO writing_object_state "
            "(branch_uid,object_type,object_uid,status,outline_text,metadata,updated_at) "
            "VALUES (?,'scene',?,'drafting','',?,?) "
            "ON CONFLICT(branch_uid,object_type,object_uid) DO UPDATE SET metadata=excluded.metadata",
            ("b1", scene_uid, json.dumps(metadata), 1))
        self.adapter.db.commit()

    def test_reports_unmet_declared_knowledge_dependency(self):
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "requires": [{"character_uid": "char_a", "fact_id": "knows_secret"}]}})
        result = self.adapter.review_declared_continuity("b1", self.second["scene_uid"])
        self.assertEqual(result["findings"][0]["code"], "declared_knowledge_prerequisite_unmet")
        self.assertEqual(result["findings"][0]["source_refs"]["scene_uid"], self.second["scene_uid"])

    def test_prior_scene_establishment_satisfies_requirement(self):
        self._set_metadata(self.first["scene_uid"], {"continuity_review": {
            "establishes": [{"character_uid": "char_a", "fact_id": "knows_secret"}]}})
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "requires": [{"character_uid": "char_a", "fact_id": "knows_secret"}]}})
        result = self.adapter.review_declared_continuity("b1", self.second["scene_uid"])
        self.assertEqual(result["findings"], [])

    def test_review_does_not_mutate_branch_or_canon(self):
        before = self.adapter.get_state_version("b1")
        self.adapter.review_declared_continuity("b1", self.second["scene_uid"])
        self.assertEqual(self.adapter.get_state_version("b1"), before)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM ledger")[0]["n"], 0)


if __name__ == "__main__":
    unittest.main()
