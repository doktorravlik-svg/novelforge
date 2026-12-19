"""Read-only editorial review report tests."""
import os
import tempfile
import unittest

from novelforge_adapter import Adapter


REGISTRY = {"default_scope_policy": "quarantine", "dynamic_path_rules": [],
            "fields": {"item.owner": "mutable"}}


class EditorialReviewTests(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        handle.close()
        self.path = handle.name
        self.adapter = Adapter(self.path, REGISTRY)
        self.adapter.ensure_branch("b1", "s1", "chat")
        self.adapter.create_writing_object("b1", "project", "Novel")
        book = self.adapter.create_writing_object("b1", "book", "Book")
        chapter = self.adapter.create_writing_object("b1", "chapter", "Chapter", book["book_uid"])
        self.chapter_uid = chapter["chapter_uid"]
        self.scene = self.adapter.create_writing_object("b1", "scene", "Opening", self.chapter_uid)

    def tearDown(self):
        self.adapter.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except OSError:
                pass

    def test_scene_review_has_stable_ids_recommendations_and_no_mutation(self):
        before = self.adapter.get_state_version("b1")
        first = self.adapter.review_writing_target("b1", "scene", self.scene["scene_uid"])
        second = self.adapter.review_writing_target("b1", "scene", self.scene["scene_uid"])
        self.assertEqual(first["findings"], second["findings"])
        self.assertTrue(all(x["finding_uid"].startswith("review-") for x in first["findings"]))
        self.assertTrue(all(x["recommendation"] for x in first["findings"]))
        self.assertFalse(first["semantic_prose_review"])
        self.assertFalse(first["model_called"])
        self.assertFalse(first["mutates_manuscript"])
        self.assertEqual(self.adapter.get_state_version("b1"), before)

    def test_chapter_review_includes_each_scene(self):
        second = self.adapter.create_writing_object("b1", "scene", "Second", self.chapter_uid)
        result = self.adapter.review_writing_target("b1", "chapter", self.chapter_uid)
        reviewed = {x["target_uid"] for x in result["targets_reviewed"]}
        self.assertIn(self.chapter_uid, reviewed)
        self.assertIn(self.scene["scene_uid"], reviewed)
        self.assertIn(second["scene_uid"], reviewed)
        self.assertEqual(len(result["findings"]), result["finding_count"])

    def test_rejects_unsupported_target(self):
        with self.assertRaises(ValueError):
            self.adapter.review_writing_target("b1", "freeform", "doc")


if __name__ == "__main__":
    unittest.main()
