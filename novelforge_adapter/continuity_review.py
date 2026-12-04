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
            character = item.get("character_uid")
            fact = item.get("fact_id")
            if isinstance(character, str) and character.strip() and isinstance(fact, str) and fact.strip():
                keys.add((character.strip(), fact.strip()))
        return keys

    def review_declared_continuity(self, branch_uid, scene_uid):
        """Compare explicit knowledge requirements with earlier scenes in the same chapter."""
        if not self._writing_object_belongs(branch_uid, "scene", scene_uid):
            raise StorageError("scene does not belong to branch story")
        rows = self.db.query(
            "SELECT s.scene_uid,s.order_index,s.scene_number,st.metadata "
            "FROM writing_scenes s LEFT JOIN writing_object_state st "
            "ON st.object_type='scene' AND st.object_uid=s.scene_uid AND st.branch_uid=? "
            "AND st.lifecycle_state='active' "
            "WHERE s.chapter_uid=(SELECT chapter_uid FROM writing_scenes WHERE scene_uid=?) "
            "ORDER BY s.order_index,s.scene_uid",
            (branch_uid, scene_uid))
        current_index = next((i for i, row in enumerate(rows) if row["scene_uid"] == scene_uid), None)
        if current_index is None:
            raise StorageError("scene not found in its chapter")
        established = set()
        for row in rows[:current_index]:
            block = self._continuity_metadata(row["metadata"])
            established.update(self._knowledge_keys(block.get("establishes")))
        current = self._continuity_metadata(rows[current_index]["metadata"])
        findings = []
        for character_uid, fact_id in sorted(self._knowledge_keys(current.get("requires"))):
            if (character_uid, fact_id) not in established:
                findings.append({
                    "severity": "warning",
                    "code": "declared_knowledge_prerequisite_unmet",
                    "message": "A scene requires character knowledge not established in an earlier scene in this chapter.",
                    "source_refs": {"scene_uid": scene_uid, "character_uid": character_uid,
                                    "fact_id": fact_id, "searched_scope": "earlier_scenes_in_same_chapter"},
                    "evidence": {"requirement": {"character_uid": character_uid, "fact_id": fact_id}},
                })
        return {"scene_uid": scene_uid, "findings": findings,
                "scope": "author_declared_metadata_only", "natural_language_inference": False,
                "earlier_scene_count": current_index}
