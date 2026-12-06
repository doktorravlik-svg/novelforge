"""Tests for the Adapter's public manuscript hierarchy API."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from novelforge_adapter import Adapter, StorageError
from helpers import make_load_tests

REGISTRY = {"default_scope_policy":"quarantine","dynamic_path_rules":[],"fields":{}}


def test_writing_hierarchy_api():
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); f.close()
    a = Adapter(f.name, REGISTRY)
    try:
        a.ensure_branch("main", "story-1", "standalone")
        assert a.get_writing_hierarchy("main")["project"] is None
        project = a.create_writing_object("main", "project", "My Novel")
        series = a.create_writing_object("main", "series", "Series", project["project_uid"])
        book = a.create_writing_object("main", "book", "Book One", series["series_uid"])
        arc = a.create_writing_object("main", "arc", "First Arc", book["book_uid"])
        chapter = a.create_writing_object("main", "chapter", "Chapter One", arc["arc_uid"])
        scene = a.create_writing_object("main", "scene", "Opening Scene", chapter["chapter_uid"])
        tree = a.get_writing_hierarchy("main")
        assert tree["project"]["project_uid"] == project["project_uid"]
        assert [x["series_uid"] for x in tree["series"]] == [series["series_uid"]]
        assert [x["book_uid"] for x in tree["books"]] == [book["book_uid"]]
        assert [x["arc_uid"] for x in tree["arcs"]] == [arc["arc_uid"]]
        assert [x["chapter_uid"] for x in tree["chapters"]] == [chapter["chapter_uid"]]
        assert [x["scene_uid"] for x in tree["scenes"]] == [scene["scene_uid"]]
        assert chapter["chapter_number"] == 1 and scene["scene_number"] == 1
        # Editor metadata, outline, scene notes/beats and deterministic audit.
        v = a.get_state_version("main")
        a.save_writing_outline("main", "chapter", chapter["chapter_uid"], "Reveal the clue.", v)
        assert a.get_state_version("main") == v + 1
        v = a.get_state_version("main")
        a.update_writing_metadata("main", "chapter", chapter["chapter_uid"],
                                  {"pov_uid": "detective", "story_time_start": "Day 1"}, v)
        assert a.get_state_version("main") == v + 1
        v = a.get_state_version("main")
        note = a.add_scene_note("main", scene["scene_uid"], "continuity", "The key is in her coat.", v)
        assert a.get_state_version("main") == v + 1
        v = a.get_state_version("main")
        beat = a.add_scene_beat("main", scene["scene_uid"], "reversal", "The witness changes their story.", v)
        assert a.get_state_version("main") == v + 1
        details = a.get_writing_target("main", "scene", scene["scene_uid"])
        assert details["notes"][0]["note_uid"] == note["note_uid"]
        assert details["beats"][0]["beat_uid"] == beat["beat_uid"]
        assert a.get_writing_target("main", "chapter", chapter["chapter_uid"])["state"]["outline_text"] == "Reveal the clue."
        audit = a.audit_writing_target("main", "scene", scene["scene_uid"])
        assert audit["scope"] == "deterministic_integrity_plus_author_declared_continuity"
        assert audit["declared_continuity_reviewed"] is True
        assert audit["semantic_continuity_checked"] is False
        assert audit["semantic_continuity_checked"] is False
        assert "candidate_parent_chain" in audit["checks"]
        assert set(audit["counts"]) == {"error", "warning", "suggestion", "info"}
        # Deterministic chronology check: scene order must not move backwards in time.
        scene2 = a.create_writing_object("main", "scene", "Later Scene", chapter["chapter_uid"])
        timeline = a.get_scene_timeline("main", chapter["chapter_uid"])
        assert timeline["scene_count"] == 2
        assert [x["scene_uid"] for x in timeline["scenes"]] == [scene["scene_uid"], scene2["scene_uid"]]
        assert timeline["scenes"][0]["note_count"] == 1
        assert timeline["scenes"][0]["beat_count"] == 1
        assert timeline["scenes"][0]["branch_status"]
        v = a.get_state_version("main")
        a.update_writing_metadata("main", "scene", scene["scene_uid"],
                                  {"story_time_anchor": "2026-01-02T12:00:00"}, v)
        v = a.get_state_version("main")
        a.update_writing_metadata("main", "scene", scene2["scene_uid"],
                                  {"story_time_anchor": "2026-01-01T12:00:00"}, v)
        chapter_audit = a.audit_writing_target("main", "chapter", chapter["chapter_uid"])
        assert any(x["code"] == "chapter_scene_time_order_conflict"
                   for x in chapter_audit["findings"])
        v = a.get_state_version("main")
        a.archive_scene_item("main", scene["scene_uid"], "note", note["note_uid"], v)
        assert a.get_state_version("main") == v + 1
        assert not a.get_writing_target("main", "scene", scene["scene_uid"])["notes"]
        # Optional levels: standalone Book and Chapter without Arc.
        standalone = a.create_writing_object("main", "book", "Standalone Book", project["project_uid"])
        ch2 = a.create_writing_object("main", "chapter", "Chapter without Arc", standalone["book_uid"])
        a.create_writing_object("main", "scene", "Scene two", ch2["chapter_uid"])
        # Structure is shared by all branches of the same story.
        a.ensure_branch("fork", "story-1", "fork-chat", parent="main")
        assert len(a.get_writing_hierarchy("fork")["books"]) == 2
        # Cross-story parent and duplicate project must be rejected.
        a.ensure_branch("other", "story-2", "other-chat")
        try:
            a.create_writing_object("other", "scene", "Wrong", chapter["chapter_uid"])
            raise AssertionError("cross-story hierarchy reference accepted")
        except StorageError:
            pass
        try:
            a.create_writing_object("main", "project", "Duplicate")
            raise AssertionError("duplicate project accepted")
        except StorageError:
            pass
        print("Writing hierarchy API tests passed")
    finally:
        a.close()
        for suffix in ("","-wal","-shm"):
            try: os.unlink(f.name+suffix)
            except OSError: pass


if __name__ == "__main__":
    test_writing_hierarchy_api()


load_tests = make_load_tests()
