"""CandidateMixin: extracted Adapter subsystem; behavior-preserving modularization."""
from .common import *

class CandidateMixin:
    def create_candidate_from_raw(self, branch_uid, object_type, object_uid, raw_text,
                                  expected_version, mode="Novel", task="scene_generation",
                                  source_message_uid=None, source_swipe_uid=None,
                                  source_revision=None, parent_draft_uid=None,
                                  reason="generated candidate", actor="assistant",
                                  capture_fidelity="raw_input", generation_metadata=None):
        """Validate raw generation and create an immutable prose-only Candidate.

        Service records remain proposals in metadata; this method never persists
        Events, Ledger, INIT, SUMMARY or Scene State and never accepts the draft.
        """
        if mode not in ("Novel", "Co-writer", "Universal"):
            raise StorageError("manuscript candidates require Novel, Co-writer or Universal mode")
        if (not isinstance(source_message_uid, str) or not source_message_uid.strip()
                or not isinstance(source_swipe_uid, str) or not source_swipe_uid.strip()
                or isinstance(source_revision, bool) or not isinstance(source_revision, int)
                or source_revision < 1):
            raise StorageError("generation Candidates require non-empty message_uid, swipe_uid and positive integer source_revision")
        validation_result = self.orchestrate_strict(
            branch_uid, source_message_uid, source_swipe_uid, expected_version, raw_text,
            mode=mode, task=task, persist_state=False,
        )
        validation = validation_result.get("validation", {})
        if not validation.get("valid") or validation_result.get("commit") not in ("noop", "validated_no_persist"):
            return {
                "status": "rejected", "candidate": None,
                "validation": validation, "errors": validation_result.get("errors", []),
            }

        prose = "".join(
            raw_text[item["start"]:item["end"]]
            for item in validation.get("prose_ranges", [])
        )
        if not prose.strip():
            return {
                "status": "rejected", "candidate": None, "validation": validation,
                "errors": [{"code": "empty_candidate_prose", "block": "message",
                            "message": "validated response contains no manuscript prose"}],
            }

        if object_type == "freeform":
            content_hash = hashlib.sha256(prose.encode("utf-8")).hexdigest()
            existing = self.db.query(
                "SELECT * FROM writing_freeform_drafts WHERE branch_uid=? AND document_uid=? "
                "AND source_type='generation' AND source_message_uid=? AND source_swipe_uid=? "
                "AND source_revision=? ORDER BY version_no DESC",
                (branch_uid, object_uid, source_message_uid, source_swipe_uid, source_revision))
            if existing:
                previous = dict(existing[0])
                previous_meta = json.loads(previous.get("metadata") or "{}")
                if (previous.get("content_hash") == content_hash
                        and previous_meta.get("generation", {}).get("raw_sha256") == validation.get("raw_sha256")):
                    return {"status":"existing","candidate":previous,"validation":validation,
                            "proposed_state":validation["blocks"]}
                raise StorageError("generation source identity already has a different Freeform Candidate payload")
            metadata = {
                "generation": {"raw_response":raw_text,"raw_sha256":validation.get("raw_sha256"),
                    "prose_ranges":validation.get("prose_ranges",[]),
                    "validator_version":validation.get("validator_version"),
                    "core_version":validation.get("core_version"),"schema_version":validation.get("schema_version"),
                    "mode":mode,"task":task,"source_state_version":expected_version,
                    "capture_fidelity":capture_fidelity},
                "runtime": generation_metadata or {},
                "proposed_state":validation["blocks"]}
            candidate = self.create_freeform_draft(
                branch_uid, object_uid, prose, expected_version, source_type="generation",
                parent_draft_uid=parent_draft_uid, reason=reason, actor=actor,
                source_message_uid=source_message_uid, source_swipe_uid=source_swipe_uid,
                source_revision=source_revision, metadata=metadata)
            return {"status":"candidate_created","candidate":candidate,"validation":validation,
                    "proposed_state":validation["blocks"]}
        table, object_col = self._draft_table(object_type)
        content_hash = hashlib.sha256(prose.encode("utf-8")).hexdigest()
        if source_message_uid is not None and source_swipe_uid is not None and source_revision is not None:
            existing = self.db.query(
                "SELECT * FROM %s WHERE branch_uid=? AND %s=? AND source_type='generation' "
                "AND source_message_uid=? AND source_swipe_uid=? AND source_revision=? "
                "ORDER BY version_no DESC" % (table, object_col),
                (branch_uid, object_uid, source_message_uid, source_swipe_uid, source_revision),
            )
            if existing:
                previous = dict(existing[0])
                previous_meta = json.loads(previous.get("metadata") or "{}")
                previous_raw_hash = previous_meta.get("generation", {}).get("raw_sha256")
                if previous.get("content_hash") == content_hash and previous_raw_hash == validation.get("raw_sha256"):
                    return {
                        "status": "existing", "candidate": previous,
                        "validation": validation, "proposed_state": validation["blocks"],
                    }
                raise StorageError("generation source identity already has a different Candidate payload")

        metadata = {
            "generation": {
                "raw_response": raw_text,
                "raw_sha256": validation.get("raw_sha256"),
                "prose_ranges": validation.get("prose_ranges", []),
                "validator_version": validation.get("validator_version"),
                "core_version": validation.get("core_version"),
                "schema_version": validation.get("schema_version"),
                "mode": mode,
                "task": task,
                "source_state_version": expected_version,
                "capture_fidelity": capture_fidelity,
            },
            "runtime": generation_metadata or {},
            "proposed_state": validation["blocks"],
        }
        candidate = self.create_draft(
            branch_uid, object_type, object_uid, prose, expected_version,
            source_type="generation", parent_draft_uid=parent_draft_uid,
            reason=reason, actor=actor, source_message_uid=source_message_uid,
            source_swipe_uid=source_swipe_uid, source_revision=source_revision,
            metadata=metadata,
        )
        return {
            "status": "candidate_created", "candidate": candidate,
            "validation": validation, "proposed_state": validation["blocks"],
        }

    # ---------- Prompt Builder с ACL и бюджетом ----------
