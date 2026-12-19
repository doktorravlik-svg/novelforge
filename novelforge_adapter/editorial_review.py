"""Evidence-backed, read-only editorial review over deterministic Adapter checks."""
import hashlib
import json


class EditorialReviewMixin:
    """Compose existing integrity checks into a stable, navigable review report."""

    _EDITORIAL_GUIDANCE = {
        "missing_title": "Add a clear working title before continuing.",
        "missing_outline": "Record the author's intent, scene function, or chapter goal.",
        "missing_pov": "Assign a POV character or explicitly document why the target is POV-neutral.",
        "missing_story_time": "Add a story-time anchor if chronology matters to this scene.",
        "missing_location": "Add a structured location reference when place continuity matters.",
        "no_scene_notes": "Add author notes for constraints or continuity details that must survive revisions.",
        "no_scene_beats": "Consider recording the scene's major turns; optional beats need not be exhaustive.",
        "scene_number_gap": "Review scene ordering and numbering; confirm whether gaps are intentional.",
        "scene_time_order_conflict": "Check adjacent scene anchors against the intended reading order.",
        "chapter_scene_time_order_conflict": "Review the chapter's scene sequence and story-time anchors.",
        "declared_knowledge_prerequisite_unmet": "Establish the required knowledge earlier, or correct the declared prerequisite.",
        "declared_presence_prerequisite_unmet": "Review the character's declared location before this scene.",
        "declared_event_prerequisite_unmet": "Establish the required event earlier, or correct the event dependency.",
        "declared_departure_without_presence": "Review the departure declaration against the previously declared presence.",
        "candidate_hash_mismatch": "Do not rely on this Candidate until its stored content integrity is investigated.",
        "candidate_parent_missing": "Repair or explicitly account for the missing Candidate parent reference.",
        "accepted_pointer_invalid": "Review the accepted Candidate pointer before treating a version as accepted.",
    }

    def review_writing_target(self, branch_uid, object_type, object_uid):
        """Return evidence-backed findings; never edits manuscript, Candidates, or Canon."""
        if object_type not in ("scene", "chapter"):
            raise ValueError("editorial review supports scene or chapter targets")
        base = self.audit_writing_target(branch_uid, object_type, object_uid)
        targets = [{"target_type": object_type, "target_uid": object_uid, "audit": base}]
        if object_type == "chapter":
            timeline = self.get_scene_timeline(branch_uid, object_uid)
            for scene in timeline.get("scenes", []):
                scene_audit = self.audit_writing_target(branch_uid, "scene", scene["scene_uid"])
                targets.append({"target_type": "scene", "target_uid": scene["scene_uid"],
                                "audit": scene_audit})
        findings = []
        for target in targets:
            for raw in target["audit"].get("findings", []):
                item = dict(raw)
                item["target_type"] = target["target_type"]
                item["target_uid"] = target["target_uid"]
                item["recommendation"] = self._EDITORIAL_GUIDANCE.get(
                    item.get("code"), "Review the evidence and decide whether an author change is needed.")
                evidence = item.get("evidence")
                refs = item.get("source_refs")
                if refs is None:
                    refs = {}
                if not isinstance(refs, dict):
                    refs = {"reference": str(refs)}
                if isinstance(evidence, dict):
                    for key in ("scene_uid", "chapter_uid", "draft_uid", "parent_draft_uid",
                                "neighbour_scene_uid", "previous_scene_uid"):
                        value = evidence.get(key)
                        if isinstance(value, str) and value:
                            refs.setdefault(key, value)
                item["source_refs"] = refs
                identity = json.dumps(
                    [target["target_type"], target["target_uid"], item.get("code"),
                     refs, evidence], ensure_ascii=False, sort_keys=True, default=str)
                item["finding_uid"] = "review-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]
                findings.append(item)
        counts = {severity: sum(1 for x in findings if x.get("severity") == severity)
                  for severity in ("error", "warning", "suggestion", "info")}
        return {
            "target_type": object_type, "target_uid": object_uid,
            "finding_count": len(findings), "counts": counts, "findings": findings,
            "targets_reviewed": [{"target_type": x["target_type"], "target_uid": x["target_uid"]}
                                 for x in targets],
            "scope": "deterministic_integrity_and_author_declared_continuity",
            "semantic_prose_review": False, "model_called": False,
            "mutates_manuscript": False, "mutates_candidates": False, "mutates_canon": False,
        }
