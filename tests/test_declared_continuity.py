import json
import os
import tempfile
import unittest

from novelforge_adapter import Adapter, VersionConflict, StorageError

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

    def test_continuity_index_collects_only_explicit_branch_declarations(self):
        self._set_metadata(self.first["scene_uid"], {"continuity_review": {
            "requires": [{"character_uid": "char_a", "fact_id": "knows_secret"}],
            "arrivals": [{"character_uid": "char_a", "location_uid": "loc_tavern"}],
            "event_links": [{"event_id": "evt_council", "character_uid": "char_a",
                             "location_uid": "loc_tavern", "story_time": "day-1"}]}})
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "establishes": [{"character_uid": "char_b", "fact_id": "owns_key"}]}})
        index = self.adapter.get_continuity_index("b1")
        self.assertFalse(index["natural_language_inference"])
        self.assertEqual({x["id"] for x in index["characters"]}, {"char_a", "char_b"})
        self.assertEqual({x["id"] for x in index["locations"]}, {"loc_tavern"})
        self.assertEqual({x["id"] for x in index["events"]}, {"evt_council"})
        self.assertEqual({x["id"] for x in index["facts"]}, {"knows_secret", "owns_key"})
        self.assertTrue(all(x["source_refs"] for group in ("characters", "locations", "events", "facts")
                            for x in index[group]))
        self.adapter.ensure_branch("b2", "s2", "chat-2")
        other = self.adapter.get_continuity_index("b2")
        self.assertEqual(other["characters"], [])
        self.assertEqual(other["facts"], [])

    def test_knowledge_requirement_in_same_chapter(self):
        self._set_metadata(self.first["scene_uid"], {"continuity_review": {
            "establishes": [{"character_uid": "char_a", "fact_id": "knows_secret"}]}})
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "requires": [{"character_uid": "char_a", "fact_id": "knows_secret"}]}})
        self.assertEqual(self.adapter.review_declared_continuity("b1", self.second["scene_uid"])["findings"], [])

    def test_location_and_event_timelines_expose_malformed_metadata(self):
        self._set_metadata(self.first["scene_uid"], {})
        self.adapter.db.exec(
            "UPDATE writing_object_state SET metadata=? WHERE branch_uid='b1' AND object_type='scene' AND object_uid=?",
            ("not-json", self.first["scene_uid"]))
        self.adapter.db.commit()
        locations = self.adapter.get_character_location_timeline("b1", "char_a")
        events = self.adapter.get_event_link_timeline("b1")
        self.assertFalse(locations["location_state_complete"])
        self.assertEqual(locations["metadata_issues"][0]["scene_uid"], self.first["scene_uid"])
        self.assertEqual(events["metadata_issues"][0]["scene_uid"], self.first["scene_uid"])

    def test_malformed_prior_metadata_is_reported_without_false_absence_claim(self):
        self._set_metadata(self.first["scene_uid"], {})
        self.adapter.db.exec(
            "UPDATE writing_object_state SET metadata=? WHERE branch_uid='b1' AND object_type='scene' AND object_uid=?",
            ("{malformed-json", self.first["scene_uid"]))
        self.adapter.db.commit()
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "requires": [{"character_uid": "char_a", "fact_id": "knows_secret"}]}})
        result = self.adapter.review_declared_continuity("b1", self.second["scene_uid"])
        codes = {item["code"] for item in result["findings"]}
        self.assertIn("declared_continuity_metadata_malformed", codes)
        self.assertIn("declared_knowledge_state_unknown_due_to_malformed_metadata", codes)
        self.assertNotIn("declared_knowledge_prerequisite_unmet", codes)

    def test_reports_unmet_knowledge_requirement(self):
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "requires": [{"character_uid": "char_a", "fact_id": "knows_secret"}]}})
        result = self.adapter.review_declared_continuity("b1", self.second["scene_uid"])
        self.assertEqual(result["findings"][0]["code"], "declared_knowledge_prerequisite_unmet")

    def test_reports_unmet_presence_requirement(self):
        self._set_metadata(self.first["scene_uid"], {"continuity_review": {
            "arrivals": [{"character_uid": "char_a", "location_uid": "loc_tavern"}]}})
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


    def test_arrival_establishes_current_location(self):
        self._set_metadata(self.first["scene_uid"], {"continuity_review": {
            "arrivals": [{"character_uid": "char_a", "location_uid": "loc_tavern"}]}})
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "requires_presence": [{"character_uid": "char_a", "location_uid": "loc_tavern"}]}})
        result = self.adapter.review_declared_continuity("b1", self.second["scene_uid"])
        self.assertEqual(result["findings"], [])

    def test_departure_clears_current_location(self):
        self._set_metadata(self.first["scene_uid"], {"continuity_review": {
            "arrivals": [{"character_uid": "char_a", "location_uid": "loc_tavern"}]}})
        chapter2 = self.adapter.create_writing_object("b1", "chapter", "Chapter 2", self.book["book_uid"])
        scene3 = self.adapter.create_writing_object("b1", "scene", "Third", chapter2["chapter_uid"])
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "departures": [{"character_uid": "char_a", "location_uid": "loc_tavern"}]}})
        self._set_metadata(scene3["scene_uid"], {"continuity_review": {
            "requires_presence": [{"character_uid": "char_a", "location_uid": "loc_tavern"}]}})
        result = self.adapter.review_declared_continuity("b1", scene3["scene_uid"])
        self.assertEqual(result["findings"][0]["code"], "declared_presence_prerequisite_unmet")

    def test_arrival_after_departure_updates_location_across_chapters(self):
        chapter2 = self.adapter.create_writing_object("b1", "chapter", "Chapter 2", self.book["book_uid"])
        scene3 = self.adapter.create_writing_object("b1", "scene", "Third", chapter2["chapter_uid"])
        self._set_metadata(self.first["scene_uid"], {"continuity_review": {
            "arrivals": [{"character_uid": "char_a", "location_uid": "loc_old"}]}})
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "departures": [{"character_uid": "char_a", "location_uid": "loc_old"}],
            "arrivals": [{"character_uid": "char_a", "location_uid": "loc_new"}]}})
        self._set_metadata(scene3["scene_uid"], {"continuity_review": {
            "requires_presence": [{"character_uid": "char_a", "location_uid": "loc_new"}]}})
        self.assertEqual(self.adapter.review_declared_continuity("b1", scene3["scene_uid"])["findings"], [])

    def test_unknown_presence_is_not_reported_as_absent(self):
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "requires_presence": [{"character_uid": "char_unknown", "location_uid": "loc_tavern"}]}})
        result = self.adapter.review_declared_continuity("b1", self.second["scene_uid"])
        self.assertEqual(result["findings"][0]["code"], "declared_presence_state_unknown")
        self.assertEqual(result["findings"][0]["severity"], "info")

    def test_event_metadata_can_be_saved_without_character_uid(self):
        version = self.adapter.get_state_version("b1")
        self.adapter.save_continuity_metadata("b1", self.second["scene_uid"], {
            "requires_events": [{"event_id": "evt_council"}],
            "establishes_events": [{"event_id": "evt_treaty"}]}, version)
        stored = self.adapter.get_writing_target("b1", "scene", self.second["scene_uid"])
        metadata = json.loads(stored["state"]["metadata"])
        self.assertEqual(metadata["continuity_review"]["requires_events"], [{"event_id": "evt_council"}])

    def test_departure_and_arrival_metadata_validation(self):
        version = self.adapter.get_state_version("b1")
        self.adapter.save_continuity_metadata("b1", self.second["scene_uid"], {
            "departures": [{"character_uid": "char_a", "location_uid": "loc_old"}],
            "arrivals": [{"character_uid": "char_a", "location_uid": "loc_new"}]}, version)
        with self.assertRaises(StorageError):
            self.adapter.save_continuity_metadata("b1", self.second["scene_uid"], {
                "departures": [{"character_uid": "char_a"}]}, version + 1)

    def test_save_continuity_metadata_uses_optimistic_version(self):
        version = self.adapter.get_state_version("b1")
        self.adapter.save_continuity_metadata("b1", self.second["scene_uid"],
            {"requires": [{"character_uid": "char_a", "fact_id": "fact"}]}, version)
        self.assertEqual(self.adapter.get_state_version("b1"), version + 1)
        with self.assertRaises(VersionConflict):
            self.adapter.save_continuity_metadata("b1", self.second["scene_uid"], {}, version)

    def test_invalid_metadata_is_rejected(self):
        version = self.adapter.get_state_version("b1")
        with self.assertRaises(StorageError):
            self.adapter.save_continuity_metadata("b1", self.second["scene_uid"],
                {"requires": [{"character_uid": "char_a"}]}, version)
        self.assertEqual(self.adapter.get_state_version("b1"), version)

    def test_character_location_timeline_keeps_scene_evidence(self):
        chapter2 = self.adapter.create_writing_object("b1", "chapter", "Chapter 2", self.book["book_uid"])
        scene3 = self.adapter.create_writing_object("b1", "scene", "Third", chapter2["chapter_uid"])
        self._set_metadata(self.first["scene_uid"], {"continuity_review": {
            "arrivals": [{"character_uid": "char_a", "location_uid": "loc_inn"}]}})
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "departures": [{"character_uid": "char_a", "location_uid": "loc_inn"}],
            "arrivals": [{"character_uid": "char_a", "location_uid": "loc_market"}]}})
        self._set_metadata(scene3["scene_uid"], {"continuity_review": {
            "establishes_presence": [{"character_uid": "char_a", "location_uid": "loc_market"}]}})
        result = self.adapter.get_character_location_timeline("b1", "char_a")
        self.assertEqual(len(result["timeline"]), 3)
        self.assertEqual(result["current_locations"], ["loc_market"])
        self.assertEqual(result["timeline"][0]["source_ref"]["scene_uid"], self.first["scene_uid"])
        self.assertEqual(result["timeline"][1]["locations_after_scene"], ["loc_market"])
        self.assertFalse(result["natural_language_inference"])

    def test_departure_without_prior_arrival_does_not_claim_known_location_state(self):
        self._set_metadata(self.first["scene_uid"], {"continuity_review": {
            "departures": [{"character_uid": "char_a", "location_uid": "loc_unknown"}]}})
        result = self.adapter.get_character_location_timeline("b1", "char_a")
        self.assertFalse(result["location_state_known"])
        self.assertEqual(result["current_locations"], [])
        self.assertFalse(result["timeline"][0]["location_state_known"])

    def test_event_link_timeline_maps_character_location_and_story_time(self):
        version = self.adapter.get_state_version("b1")
        self.adapter.save_continuity_metadata("b1", self.first["scene_uid"], {
            "event_links": [{"event_id": "evt_treaty", "character_uid": "char_a",
                             "location_uid": "loc_hall", "story_time": "day-3-evening",
                             "relationship": "involves"}]}, version)
        result = self.adapter.get_event_link_timeline("b1", "evt_treaty")
        self.assertEqual(result["link_count"], 1)
        link = result["links"][0]
        self.assertEqual(link["character_uid"], "char_a")
        self.assertEqual(link["location_uid"], "loc_hall")
        self.assertEqual(link["story_time"], "day-3-evening")
        self.assertEqual(link["source_ref"]["scene_uid"], self.first["scene_uid"])

    def test_event_link_requires_at_least_one_entity_or_time_reference(self):
        version = self.adapter.get_state_version("b1")
        with self.assertRaises(StorageError):
            self.adapter.save_continuity_metadata("b1", self.first["scene_uid"], {
                "event_links": [{"event_id": "evt_treaty"}]}, version)

    def test_impact_analysis_rechecks_downstream_scenes_read_only(self):
        chapter2 = self.adapter.create_writing_object("b1", "chapter", "Chapter 2", self.book["book_uid"])
        scene3 = self.adapter.create_writing_object("b1", "scene", "Third", chapter2["chapter_uid"])
        self._set_metadata(self.second["scene_uid"], {"continuity_review": {
            "requires": [{"character_uid": "char_a", "fact_id": "knows_secret"}]}})
        before = self.adapter.get_state_version("b1")
        result = self.adapter.analyze_writing_impact("b1", "scene", self.first["scene_uid"])
        self.assertEqual(result["affected_scene_count"], 3)
        self.assertTrue(result["read_only"])
        self.assertEqual(self.adapter.get_state_version("b1"), before)
        self.assertEqual(result["continuity"][1]["findings"][0]["code"],
                         "declared_knowledge_prerequisite_unmet")

    def test_review_does_not_mutate_branch_or_ledger(self):
        before = self.adapter.get_state_version("b1")
        self.adapter.review_declared_continuity("b1", self.second["scene_uid"])
        self.assertEqual(self.adapter.get_state_version("b1"), before)
        self.assertEqual(self.adapter.db.query("SELECT COUNT(*) AS n FROM ledger")[0]["n"], 0)


    def test_impact_classifies_saved_reports_by_exact_source_and_context(self):
        import hashlib
        def save_report(request_uid, target_uid=None, draft_uid=None, refs=None):
            prompt = "Review this."
            report_text = "Report " + request_uid
            source = None
            if draft_uid:
                draft = next(item for item in self.adapter.list_drafts("b1", "scene", target_uid)
                             if item["draft_uid"] == draft_uid)
                source = {"target_type": "scene", "target_uid": target_uid,
                          "draft_uid": draft_uid, "version_no": draft["version_no"],
                          "content_hash": draft["content_hash"]}
            report = {"kind": "report", "role_id": "reader", "branch_uid": "b1",
                "branch_state_version": self.adapter.get_state_version("b1"),
                "provider": "mock", "model": "test", "request_uid": request_uid,
                "created_at": "2026-12-04T00:00:00+00:00", "source": source,
                "context": {"block_count": 0, "estimated_tokens": 0, "dropped_count": 0,
                            "source_refs": refs or []},
                "prompt": prompt, "prompt_hash": hashlib.sha256(prompt.encode()).hexdigest(),
                "report": report_text, "report_hash": hashlib.sha256(report_text.encode()).hexdigest()}
            self.adapter.save_agent_report(report)
        first_version = self.adapter.get_state_version("b1")
        self.adapter.create_draft("b1", "scene", self.first["scene_uid"], "First candidate", first_version)
        second_version = self.adapter.get_state_version("b1")
        self.adapter.create_draft("b1", "scene", self.second["scene_uid"], "Second candidate", second_version)
        first_draft = self.adapter.list_drafts("b1", "scene", self.first["scene_uid"])[0]
        second_draft = self.adapter.list_drafts("b1", "scene", self.second["scene_uid"])[0]
        save_report("direct", self.first["scene_uid"], first_draft["draft_uid"])
        save_report("context", self.second["scene_uid"], second_draft["draft_uid"],
                    [{"scene_uid": self.first["scene_uid"]}])
        save_report("downstream", self.second["scene_uid"], second_draft["draft_uid"])
        save_report("unrelated")
        impact = self.adapter.analyze_writing_impact("b1", "scene", self.first["scene_uid"])
        by_id = {item["report_uid"]: item["impact"] for item in impact["reports"]}
        stored = {item["request_uid"]: item["report_uid"] for item in self.adapter.list_agent_reports("b1")}
        self.assertEqual(by_id[stored["direct"]], "direct_source")
        self.assertEqual(by_id[stored["context"]], "context_reference")
        self.assertEqual(by_id[stored["downstream"]], "downstream_source")
        self.assertEqual(by_id[stored["unrelated"]], "not_stale")
        self.assertEqual(impact["report_counts"]["downstream_source"], 1)
        self.adapter.create_freeform_document("b1", title="Unrelated author note")
        stale_impact = self.adapter.analyze_writing_impact("b1", "scene", self.first["scene_uid"])
        stale_by_id = {item["report_uid"]: item["impact"] for item in stale_impact["reports"]}
        self.assertEqual(stale_by_id[stored["unrelated"]], "branch_scope_unknown")
        self.assertEqual(stale_by_id[stored["direct"]], "direct_source")
        self.assertEqual(stale_by_id[stored["context"]], "context_reference")
        self.assertEqual(stale_by_id[stored["downstream"]], "downstream_source")

if __name__ == "__main__":
    unittest.main()
