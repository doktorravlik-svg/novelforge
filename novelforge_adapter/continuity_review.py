"""Deterministic checks over explicitly declared scene-continuity metadata."""
from .common import *


class DeclaredContinuityMixin:
    @staticmethod
    def _continuity_metadata(raw):
        try:
            value = json.loads(raw or "{}")
        except (TypeError, ValueError):
            return {}
        if not isinstance(value, dict):
            return {}
        block = value.get("continuity_review", {})
        return block if isinstance(block, dict) else {}

    @staticmethod
    def _knowledge_keys(items):
        keys = set()
        if not isinstance(items, list):
            return keys
        for item in items:
            if not isinstance(item, dict):
                continue
            character, fact = item.get("character_uid"), item.get("fact_id")
            if isinstance(character, str) and character.strip() and isinstance(fact, str) and fact.strip():
                keys.add((character.strip(), fact.strip()))
        return keys

    @staticmethod
    def _presence_keys(items):
        keys = set()
        if not isinstance(items, list):
            return keys
        for item in items:
            if not isinstance(item, dict):
                continue
            character, location = item.get("character_uid"), item.get("location_uid")
            if isinstance(character, str) and character.strip() and isinstance(location, str) and location.strip():
                keys.add((character.strip(), location.strip()))
        return keys

    def save_continuity_metadata(self, branch_uid, scene_uid, continuity, expected_version):
        """Persist author-declared continuity metadata with optimistic concurrency."""
        if not isinstance(continuity, dict):
            raise StorageError("continuity metadata must be a JSON object")
        allowed = {"requires", "establishes", "requires_presence", "establishes_presence", "arrivals", "departures", "requires_events", "establishes_events"}
        if set(continuity) - allowed:
            raise StorageError("unsupported continuity metadata keys")
        for key in allowed:
            if key in continuity and not isinstance(continuity[key], list):
                raise StorageError(key + " must be a list")
        for key in ("requires", "establishes", "requires_presence", "establishes_presence", "arrivals", "departures", "requires_events", "establishes_events"):
            for item in continuity.get(key, []):
                if not isinstance(item, dict):
                    raise StorageError(key + " entries must be objects")
                if key in ("requires_events", "establishes_events"):
                    field = "event_id"
                elif key in ("requires", "establishes"):
                    field = "fact_id"
                else:
                    field = "location_uid"
                if key not in ("requires_events", "establishes_events"):
                    if not isinstance(item.get("character_uid"), str) or not item["character_uid"].strip():
                        raise StorageError(key + " entries require character_uid")
                if not isinstance(item.get(field), str) or not item[field].strip():
                    raise StorageError(key + " entries require " + field)
        if not self._writing_object_belongs(branch_uid, "scene", scene_uid):
            raise StorageError("scene does not belong to branch story")
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            rows = self.db.query(
                "SELECT metadata FROM writing_object_state WHERE branch_uid=? AND object_type='scene' "
                "AND object_uid=? AND lifecycle_state='active'", (branch_uid, scene_uid))
            metadata = {}
            if rows:
                try:
                    metadata = json.loads(rows[0]["metadata"] or "{}")
                except (TypeError, ValueError):
                    metadata = {}
            if not isinstance(metadata, dict):
                metadata = {}
            metadata["continuity_review"] = continuity
            self.db.exec(
                "INSERT INTO writing_object_state "
                "(branch_uid,object_type,object_uid,status,outline_text,metadata,updated_at) "
                "VALUES (?,'scene',?,'drafting','',?,?) "
                "ON CONFLICT(branch_uid,object_type,object_uid) DO UPDATE SET "
                "metadata=excluded.metadata,updated_at=excluded.updated_at",
                (branch_uid, scene_uid, json.dumps(metadata, ensure_ascii=False), now_ts()))
            self.db.exec("UPDATE branches SET state_version=state_version+1 "
                         "WHERE branch_uid=? AND state_version=?",
                         (branch_uid, expected_version))
            if self.get_state_version(branch_uid) != expected_version + 1:
                raise VersionConflict("branch state changed while saving continuity metadata")
            result = self.get_writing_target(branch_uid, "scene", scene_uid)
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def review_declared_continuity(self, branch_uid, scene_uid):
        """Compare declared knowledge/presence prerequisites with earlier scenes in the same book."""
        if not self._writing_object_belongs(branch_uid, "scene", scene_uid):
            raise StorageError("scene does not belong to branch story")
        rows = self.db.query(
            "SELECT s.scene_uid,s.order_index,s.scene_number,st.metadata "
            "FROM writing_scenes s "
            "JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid "
            "JOIN writing_books b ON b.book_uid=c.book_uid "
            "LEFT JOIN writing_object_state st ON st.object_type='scene' "
            "AND st.object_uid=s.scene_uid AND st.branch_uid=? AND st.lifecycle_state='active' "
            "WHERE b.book_uid=(SELECT c2.book_uid FROM writing_scenes s2 "
            "JOIN writing_chapters c2 ON c2.chapter_uid=s2.chapter_uid WHERE s2.scene_uid=?) "
            "ORDER BY c.order_index,c.chapter_number,s.order_index,s.scene_uid",
            (branch_uid, scene_uid))
        current_index = next((i for i, row in enumerate(rows) if row["scene_uid"] == scene_uid), None)
        if current_index is None:
            raise StorageError("scene not found in its book")
        established_facts, established_events = set(), set()
        fact_sources, event_sources, presence_sources = {}, {}, {}
        # Presence is a set of explicitly declared current locations per character.
        # This permits simultaneous/multi-location scenes without inventing travel.
        presence_state = {}
        presence_known = set()
        for row in rows[:current_index]:
            block = self._continuity_metadata(row["metadata"])
            for key in self._knowledge_keys(block.get("establishes")):
                established_facts.add(key)
                fact_sources[key] = row["scene_uid"]
            for event_id in self._event_keys(block.get("establishes_events")):
                established_events.add(event_id)
                event_sources[event_id] = row["scene_uid"]
            for character_uid, location_uid in self._presence_keys(block.get("establishes_presence")):
                presence_known.add(character_uid)
                presence_state.setdefault(character_uid, set()).add(location_uid)
                presence_sources[(character_uid, location_uid)] = row["scene_uid"]
            for character_uid, location_uid in self._presence_keys(block.get("departures")):
                presence_known.add(character_uid)
                presence_state.setdefault(character_uid, set()).discard(location_uid)
                presence_sources.pop((character_uid, location_uid), None)
            for character_uid, location_uid in self._presence_keys(block.get("arrivals")):
                presence_known.add(character_uid)
                presence_state.setdefault(character_uid, set()).add(location_uid)
                presence_sources[(character_uid, location_uid)] = row["scene_uid"]
        current = self._continuity_metadata(rows[current_index]["metadata"])
        findings = []
        for character_uid, fact_id in sorted(self._knowledge_keys(current.get("requires"))):
            if (character_uid, fact_id) not in established_facts:
                findings.append({
                    "severity": "warning", "code": "declared_knowledge_prerequisite_unmet",
                    "message": "A scene requires character knowledge not established in an earlier scene in this book.",
                    "source_refs": {"scene_uid": scene_uid, "character_uid": character_uid,
                                    "fact_id": fact_id, "searched_scope": "earlier_scenes_in_same_book"},
                    "evidence": {"requirement": {"character_uid": character_uid, "fact_id": fact_id},
                                 "establishing_scene_uid": fact_sources.get((character_uid, fact_id))},
                })
        for character_uid, location_uid in sorted(self._presence_keys(current.get("requires_presence"))):
            known_locations = presence_state.get(character_uid, set())
            if character_uid not in presence_known:
                findings.append({
                    "severity": "info", "code": "declared_presence_state_unknown",
                    "message": "No earlier scene declares a current location for this character; presence cannot be verified.",
                    "source_refs": {"scene_uid": scene_uid, "character_uid": character_uid,
                                    "location_uid": location_uid, "searched_scope": "earlier_scenes_in_same_book"},
                    "evidence": {"requirement": {"character_uid": character_uid, "location_uid": location_uid},
                                 "known_locations": []},
                })
            elif location_uid not in known_locations:
                findings.append({
                    "severity": "warning", "code": "declared_presence_prerequisite_unmet",
                    "message": "A scene requires a character at a location that is not among their currently declared locations.",
                    "source_refs": {"scene_uid": scene_uid, "character_uid": character_uid,
                                    "location_uid": location_uid, "searched_scope": "earlier_scenes_in_same_book"},
                    "evidence": {"requirement": {"character_uid": character_uid, "location_uid": location_uid},
                                 "known_locations": sorted(known_locations),
                                 "location_sources": {loc: presence_sources.get((character_uid, loc))
                                                      for loc in sorted(known_locations)}},
                })
        for event_id in sorted(self._event_keys(current.get("requires_events"))):
            if event_id not in established_events:
                findings.append({
                    "severity": "warning", "code": "declared_event_prerequisite_unmet",
                    "message": "A scene requires an event not established in an earlier scene in this book.",
                    "source_refs": {"scene_uid": scene_uid, "event_id": event_id,
                                    "searched_scope": "earlier_scenes_in_same_book"},
                    "evidence": {"requirement": {"event_id": event_id},
                                 "establishing_scene_uid": event_sources.get(event_id)},
                })
        # Validate current-scene departures against the state before this scene.
        for character_uid, location_uid in sorted(self._presence_keys(current.get("departures"))):
            if character_uid not in presence_known:
                findings.append({
                    "severity": "info", "code": "declared_departure_state_unknown",
                    "message": "A departure is declared, but no earlier location state exists to validate it.",
                    "source_refs": {"scene_uid": scene_uid, "character_uid": character_uid,
                                    "location_uid": location_uid},
                    "evidence": {"departure": {"character_uid": character_uid, "location_uid": location_uid}},
                })
            elif location_uid not in presence_state.get(character_uid, set()):
                findings.append({
                    "severity": "warning", "code": "declared_departure_without_presence",
                    "message": "A scene declares departure from a location where the character was not declared present.",
                    "source_refs": {"scene_uid": scene_uid, "character_uid": character_uid,
                                    "location_uid": location_uid},
                    "evidence": {"departure": {"character_uid": character_uid, "location_uid": location_uid},
                                 "known_locations": sorted(presence_state.get(character_uid, set()))},
                })
        resulting_presence = {key: sorted(value) for key, value in presence_state.items() if value}
        for character_uid, location_uid in self._presence_keys(current.get("departures")):
            resulting_presence.setdefault(character_uid, [])
            resulting_presence[character_uid] = [x for x in resulting_presence[character_uid] if x != location_uid]
        for character_uid, location_uid in (self._presence_keys(current.get("arrivals")) | self._presence_keys(current.get("establishes_presence"))):
            resulting_presence.setdefault(character_uid, [])
            if location_uid not in resulting_presence[character_uid]:
                resulting_presence[character_uid].append(location_uid)
                resulting_presence[character_uid].sort()
        return {"scene_uid": scene_uid, "findings": findings,
                "scope": "author_declared_metadata_only", "natural_language_inference": False,
                "earlier_scene_count": current_index, "declared_presence_after_scene": resulting_presence}

    @staticmethod
    def _event_keys(items):
        keys = set()
        if not isinstance(items, list):
            return keys
        for item in items:
            if isinstance(item, dict):
                event_id = item.get("event_id")
                if isinstance(event_id, str) and event_id.strip():
                    keys.add(event_id.strip())
        return keys
