"""Explicit, auditable Canon Proposal workflow. Proposals never mutate Canon until apply."""
from .common import *


class CanonProposalMixin:
    def _proposal_source_draft(self, branch_uid, target_type, target_uid, draft_uid):
        choices = {
            "freeform": ("writing_freeform_drafts", "document_uid"),
            "scene": ("writing_scene_drafts", "scene_uid"),
            "chapter": ("writing_chapter_drafts", "chapter_uid"),
        }
        if target_type not in choices:
            raise StorageError("target_type must be freeform, scene or chapter")
        table, owner_col = choices[target_type]
        rows = self.db.query(
            "SELECT * FROM %s WHERE branch_uid=? AND %s=? AND draft_uid=?" % (table, owner_col),
            (branch_uid, target_uid, draft_uid))
        if not rows:
            raise StorageError("source Candidate does not belong to this branch and manuscript target")
        draft = dict(rows[0])
        if draft.get("status") == "rejected":
            raise StorageError("rejected Candidate cannot produce Canon Proposals")
        if hashlib.sha256(draft["content"].encode("utf-8")).hexdigest() != draft["content_hash"]:
            raise StorageError("source Candidate content hash mismatch")
        return draft

    def create_canon_proposals_from_candidate(self, branch_uid, target_type, target_uid,
                                              draft_uid, expected_version, actor="user"):
        """Extract validated state blocks from an immutable Candidate into pending proposals."""
        draft = self._proposal_source_draft(branch_uid, target_type, target_uid, draft_uid)
        metadata = json.loads(draft.get("metadata") or "{}")
        blocks = metadata.get("proposed_state") or []
        if not isinstance(blocks, list):
            raise StorageError("Candidate proposed_state must be an array")
        if not blocks:
            return {"created": [], "skipped": "Candidate contains no proposed Canon records"}
        for record in blocks:
            if not isinstance(record, dict):
                raise StorageError("Candidate proposed_state contains a non-object record")
            verdict, detail = self.validator.validate_update(record, False)
            if verdict != "accept":
                raise StorageError("Candidate contains an invalid Canon record: %s" % detail)
        validated = []
        for index, record in enumerate(blocks):
            validated.append((index, record))
        return self._insert_canon_proposals(
            branch_uid, target_type, target_uid, draft_uid, validated,
            expected_version, actor,
            "Extracted from immutable Candidate version %s" % draft["version_no"])

    def _validate_canon_records(self, records):
        """Validate a records batch; raise StorageError on the first bad record."""
        if not isinstance(records, list):
            raise StorageError("Canon records must be an array")
        for record in records:
            if not isinstance(record, dict):
                raise StorageError("Canon records contain a non-object record")
            verdict, detail = self.validator.validate_update(record, False)
            if verdict != "accept":
                raise StorageError("invalid Canon record: %s" % detail)
        return records

    def create_canon_proposals_from_records(self, branch_uid, target_type, target_uid,
                                            draft_uid, records, expected_version,
                                            actor="user", rationale=None):
        """Create pending Canon Proposals from already-built records (LLM/OOC path).

        ``draft_uid`` (the immutable source Candidate) is required purely as
        provenance: apply re-reads it via _proposal_source_draft(). Nothing is
        written to Canon here; review/apply stay the only way in.
        """
        self._proposal_source_draft(branch_uid, target_type, target_uid, draft_uid)
        self._validate_canon_records(records)
        indexed = list(enumerate(records))
        return self._insert_canon_proposals(
            branch_uid, target_type, target_uid, draft_uid, indexed,
            expected_version, actor, rationale or "Extracted by Canon Extractor")

    def _insert_canon_proposals(self, branch_uid, target_type, target_uid, draft_uid,
                                indexed_records, expected_version, actor, rationale):
        """Shared insertion core: source_hash dedup + one version bump per batch."""
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            created = []
            new_count = 0
            for index, record in indexed_records:
                proposal_uid = "cprop-" + uuid.uuid4().hex
                record_json = json.dumps(record, ensure_ascii=False, sort_keys=True)
                source_hash = sha256({"draft": draft_uid, "index": index, "record": record})
                duplicate = self.db.query(
                    "SELECT proposal_uid FROM writing_canon_proposals WHERE branch_uid=? "
                    "AND source_draft_uid=? AND source_hash=?", (branch_uid, draft_uid, source_hash))
                if duplicate:
                    created.append(duplicate[0]["proposal_uid"])
                    continue
                self.db.exec(
                    "INSERT INTO writing_canon_proposals "
                    "(proposal_uid,branch_uid,target_type,target_uid,source_draft_uid,source_hash,"
                    "proposed_record,rationale,status,created_by,created_at) "
                    "VALUES (?,?,?,?,?,?,?,?, 'pending',?,?)",
                    (proposal_uid, branch_uid, target_type, target_uid, draft_uid, source_hash,
                     record_json, rationale, actor, now_ts()))
                self._canon_proposal_audit(proposal_uid, branch_uid, "created", actor, "")
                created.append(proposal_uid)
                new_count += 1
            if new_count and self.db.exec("UPDATE branches SET state_version=state_version+1 "
                            "WHERE branch_uid=? AND state_version=?",
                            (branch_uid, expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed while creating Canon Proposals")
            self.db.commit()
            return {"created": created, "count": new_count, "existing": len(created) - new_count}
        except Exception:
            self.db.rollback()
            raise

    def _canon_proposal_audit(self, proposal_uid, branch_uid, action, actor, reason):
        self.db.exec(
            "INSERT INTO writing_canon_proposal_audit "
            "(audit_uid,proposal_uid,branch_uid,action,actor,reason,created_at) VALUES (?,?,?,?,?,?,?)",
            ("cpaudit-" + uuid.uuid4().hex, proposal_uid, branch_uid, action, actor, reason, now_ts()))

    def list_canon_proposals(self, branch_uid, status=None, target_type=None, target_uid=None):
        clauses, params = ["branch_uid=?"], [branch_uid]
        if status:
            if status not in ("pending", "approved", "rejected", "applied"):
                raise StorageError("invalid Canon Proposal status filter")
            clauses.append("status=?"); params.append(status)
        if target_type:
            clauses.append("target_type=?"); params.append(target_type)
        if target_uid:
            clauses.append("target_uid=?"); params.append(target_uid)
        rows = self.db.query("SELECT * FROM writing_canon_proposals WHERE " +
                             " AND ".join(clauses) + " ORDER BY created_at,proposal_uid", tuple(params))
        result = []
        for row in rows:
            item = dict(row)
            item["proposed_record"] = json.loads(item["proposed_record"])
            result.append(item)
        return result

    def review_canon_proposal(self, branch_uid, proposal_uid, decision, expected_version,
                              reason="", actor="user"):
        if decision not in ("approved", "rejected"):
            raise StorageError("decision must be approved or rejected")
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            rows = self.db.query("SELECT * FROM writing_canon_proposals "
                                 "WHERE branch_uid=? AND proposal_uid=?", (branch_uid, proposal_uid))
            if not rows or rows[0]["status"] != "pending":
                raise StorageError("only pending Canon Proposals can be reviewed")
            self.db.exec(
                "UPDATE writing_canon_proposals SET status=?,reviewed_by=?,review_reason=?,reviewed_at=? "
                "WHERE proposal_uid=? AND branch_uid=? AND status='pending'",
                (decision, actor, reason, now_ts(), proposal_uid, branch_uid))
            self._canon_proposal_audit(proposal_uid, branch_uid, decision, actor, reason)
            if self.db.exec("UPDATE branches SET state_version=state_version+1 "
                            "WHERE branch_uid=? AND state_version=?",
                            (branch_uid, expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed while reviewing Canon Proposal")
            result = dict(self.db.query("SELECT * FROM writing_canon_proposals WHERE proposal_uid=?",
                                        (proposal_uid,))[0])
            result["proposed_record"] = json.loads(result["proposed_record"])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def apply_canon_proposal(self, branch_uid, proposal_uid, expected_version,
                             reason="", actor="user"):
        """Explicitly commit one approved proposal to the existing Canon ledger."""
        rows = self.db.query("SELECT * FROM writing_canon_proposals "
                             "WHERE branch_uid=? AND proposal_uid=?", (branch_uid, proposal_uid))
        if not rows or rows[0]["status"] != "approved":
            raise StorageError("only approved Canon Proposals can be applied")
        proposal = dict(rows[0])
        if self.get_state_version(branch_uid) != expected_version:
            raise VersionConflict("branch state changed")
        record = json.loads(proposal["proposed_record"])
        verdict, detail = self.validator.validate_update(record, False)
        if verdict != "accept":
            raise StorageError("Canon Proposal no longer validates: %s" % detail)
        draft = self._proposal_source_draft(branch_uid, proposal["target_type"],
                                            proposal["target_uid"], proposal["source_draft_uid"])
        source_message_uid = draft.get("source_message_uid")
        source_swipe_uid = draft.get("source_swipe_uid")
        source_revision = draft.get("source_revision") or 1
        result = self.commit(branch_uid, [record], source_message_uid, source_swipe_uid,
                             expected_version, source_revision=source_revision)
        if result not in ("committed", "noop"):
            raise StorageError("Canon ledger commit did not complete: %s" % result)
        event_uid = self.resolve_ref(branch_uid, record["ref"])
        idempotency = "|".join([branch_uid, record["type"] + ":" + record["id"],
                                record["field"], record["ref"], source_swipe_uid or ""])
        if source_revision != 1:
            idempotency += "|r%d" % source_revision
        ledger = self.db.query("SELECT record_uid FROM ledger WHERE branch_uid=? AND idempotency_key=?",
                               (branch_uid, idempotency))
        if not ledger:
            # Content deduplication may reuse a prior record with identical source.
            ledger = self.db.query("SELECT record_uid FROM ledger WHERE branch_uid=? AND rec_type=? "
                                   "AND field_path=? AND ref_event_uid=? AND content_hash=? "
                                   "ORDER BY record_version DESC LIMIT 1",
                                   (branch_uid, record["type"], record["field"], event_uid, sha256(record)))
        if not ledger:
            raise StorageError("Canon commit succeeded but its ledger record could not be resolved")
        after_version = self.get_state_version(branch_uid)
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != after_version:
                raise VersionConflict("branch changed after Canon ledger commit; proposal remains approved")
            self.db.exec("UPDATE writing_canon_proposals SET status='applied',applied_record_uid=?,"
                         "applied_at=?,review_reason=CASE WHEN review_reason='' THEN ? ELSE review_reason END "
                         "WHERE proposal_uid=? AND branch_uid=? AND status='approved'",
                         (ledger[0]["record_uid"], now_ts(), reason, proposal_uid, branch_uid))
            self._canon_proposal_audit(proposal_uid, branch_uid, "applied", actor, reason)
            if self.db.exec("UPDATE branches SET state_version=state_version+1 "
                            "WHERE branch_uid=? AND state_version=?",
                            (branch_uid, after_version)).rowcount != 1:
                raise VersionConflict("branch state changed while finalizing Canon Proposal")
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return {"status": "applied", "proposal_uid": proposal_uid,
                "record_uid": ledger[0]["record_uid"], "ledger_result": result}
