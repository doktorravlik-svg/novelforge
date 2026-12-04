import json
import os
import tempfile
import unittest

from novelforge_adapter import Adapter, VersionConflict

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
        self.book = self.adapter.create_writing_object("b1", "book", "Book")
        chapter = self.adapter.create_writing_object("b1", "chapter", "Chapter", self.book["book_uid"])
        self.first = self.adapter.create_writing_object("b1", "scene", "First", chapter["chapter_uid"])
        self.second = self.adapter.create_writing_object("b1", "scene", "Second", chapter["chapter_uid"])

    def tearDown(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try: os.unlink(self.path + suffix)
            except OSError: pass

    def _set_metadata(self, scene_uid, metadata):
        self.adapter.db.exec(
            "INSERT INTO writing_object_state "
            "(branch_uid,object_type,object_uid,status,outline_text,metadata,updated_at) "
            "VALUES (?,'scene',?,'drafting','',?,?) "
            "ON CONFLICT(branch_uid,object_type,object_uid) DO UPDATE SET metadata=excluded.metadata",
            ("b1", scene_uid, json.dumps(metadata), 1))
        self.adapter.db.commit()

    def test_knowledge_requirement_in_same_chapter(self):
        self._set_metadata(self.first["scene_uid"], {"continuity_review": {
            "establishes": [{"character_uid": "char_a", "fact_id": "knows_secret"}]}})
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "requires": [{"character_uid": "char_a", "fact_id": "knows_secret"}]}})
        self.assertEqual(self.adapter.review_declared_continuity("b1", self.second["scene_uid"])["findings"], [])

    def test_reports_unmet_knowledge_requirement(self):
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "requires": [{"character_uid": "char_a", "fact_id": "knows_secret"}]}})
        result = self.adapter.review_declared_continuity("b1", self.second["scene_uid"])
        self.assertEqual(result["findings"][0]["code"], "declared_knowledge_prerequisite_unmet")

    def test_reports_unmet_presence_requirement(self):
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "requires_presence": [{"character_uid": "char_a", "location_uid": "loc_castle"}]}})
        result = self.adapter.review_declared_continuity("b1", self.second["scene_uid"])
        self.assertEqual(result["findings"][0]["code"], "declared_presence_prerequisite_unmet")

    def test_knowledge_carries_across_chapters_in_same_book(self):
        chapter2 = self.adapter.create_writing_object("b1", "chapter", "Chapter 2", self.book["book_uid"])
        scene3 = self.adapter.create_writing_object("b1", "scene", "Third", chapter2["chapter_uid"])
        self._set_metadata(self.first["scene_uid"], {"continuity_review": {
            "establishes": [{"character_uid": "char_a", "fact_id": "knows_secret"}]}})
        self._set_metadata(scene3["scene_uid"], {"continuity_review": {
            "requires": [{"character_uid": "char_a", "fact_id": "knows_secret"}]}})
        self.assertEqual(self.adapter.review_declared_continuity("b1", scene3["scene_uid"])["findings"], [])

    def test_reports_unmet_event_requirement(self):
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "requires_events": [{"event_id": "evt_council"}]}})
        result = self.adapter.review_declared_continuity("b1", self.second["scene_uid"])
        self.assertEqual(result["findings"][0]["code"], "declared_event_prerequisite_unmet")

    def test_event_established_in_prior_chapter_satisfies_requirement(self):
        chapter2 = self.adapter.create_writing_object("b1", "chapter", "Chapter 2", self.book["book_uid"])
        scene3 = self.adapter.create_writing_object("b1", "scene", "Third", chapter2["chapter_uid"])
        self._set_metadata(self.first["scene_uid"], {"continuity_review": {
            "establishes_events": [{"event_id": "evt_council"}]}})
        self._set_metadata(scene3["scene_uid"], {"continuity_review": {
            "requires_events": [{"event_id": "evt_council"}]}})
        self.assertEqual(self.adapter.review_declared_continuity("b1", scene3["scene_uid"])["findings"], [])

    def test_save_continuity_metadata_uses_optimistic_version(self):
        version = self.adapter.get_state_version("b1")
        self.adapter.save_continuity_metadata("b1", self.second["scene_uid"],
            {"requires": [{"character_uid": "char_a", "fact_id": "fact"}]}, version)
        self.assertEqual(self.adapter.get_state_version("b1"), version + 1)
        with self.assertRaises(VersionConflict):
            self.adapter.save_continuity_metadata("b1", self.second["scene_uid"], {}, version)

    def test_invalid_metadata_is_rejected(self):
        version = self.adapter.get_state_version("b1")
        with self.assertRaises(Exception):
            self.adapter.save_continuity_metadata("b1", self.second["scene_uid"],
                {"requires": [{"character_uid": "char_a"}]}, version)
        self.assertEqual(self.adapter.get_state_version("b1"), version)

    def test_review_does_not_mutate_branch_or_ledger(self):
        before = self.adapter.get_state_version("b1")
        self.adapter.review_declared_continuity("b1", self.second["scene_uid"])
        self.assertEqual(self.adapter.get_state_version("b1"), before)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM ledger")[0]["n"], 0)


if __name__ == "__main__":
    unittest.main()
