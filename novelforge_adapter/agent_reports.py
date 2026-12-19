"""Immutable, branch-scoped Agent Report artifacts."""
from .common import *


class AgentReportMixin:
    _AGENT_REPORT_ROLES = {"planner", "continuity_editor", "line_editor", "reader"}

    def _agent_report_source(self, branch_uid, source):
        if source is None:
            return None
        if not isinstance(source, dict):
            raise StorageError("Agent Report source must be an object")
        target_type = source.get("target_type")
        target_uid = source.get("target_uid")
        draft_uid = source.get("draft_uid")
        if target_type not in ("freeform", "scene", "chapter") or not all(
            isinstance(value, str) and value for value in (target_uid, draft_uid)
        ):
            raise StorageError("Agent Report source target identity is invalid")
        drafts = (self.list_freeform_drafts(branch_uid, target_uid) if target_type == "freeform"
                  else self.list_drafts(branch_uid, target_type, target_uid))
        match = next((item for item in drafts if item.get("draft_uid") == draft_uid), None)
        if match is None:
            raise StorageError("Agent Report source Candidate does not belong to this branch and target")
        if (match.get("version_no") != source.get("version_no")
                or match.get("content_hash") != source.get("content_hash")):
            raise VersionConflict("Agent Report source Candidate changed")
        content = match.get("content")
        if not isinstance(content, str) or hashlib.sha256(content.encode("utf-8")).hexdigest() != match.get("content_hash"):
            raise StorageError("Agent Report source Candidate hash mismatch")
        return match

    def save_agent_report(self, report):
        """Persist one explicitly saved report returned by AgentRoleRunner."""
        if not isinstance(report, dict) or report.get("kind") != "report":
            raise StorageError("only report-kind Agent Role results can be saved")
        role_id = report.get("role_id")
        if role_id not in self._AGENT_REPORT_ROLES:
            raise StorageError("role_id is not eligible for Agent Report persistence")
        branch_uid = report.get("branch_uid")
        request_uid = report.get("request_uid")
        prompt = report.get("prompt")
        report_text = report.get("report")
        if not all(isinstance(value, str) and value.strip()
                   for value in (branch_uid, request_uid, prompt, report_text)):
            raise StorageError("Agent Report identity, prompt and report text are required")
        if len(prompt) > 20000 or len(report_text) > 300000:
            raise StorageError("Agent Report prompt or report exceeds its size limit")
        prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        report_hash = hashlib.sha256(report_text.encode("utf-8")).hexdigest()
        if report.get("prompt_hash") != prompt_hash or report.get("report_hash") != report_hash:
            raise StorageError("Agent Report content hash mismatch")
        try:
            context_refs = json.dumps(report.get("context", {}).get("source_refs", []),
                                      ensure_ascii=False, sort_keys=True)
            context_stats = json.dumps({
                key: report.get("context", {}).get(key, 0)
                for key in ("block_count", "estimated_tokens", "dropped_count")
            }, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError) as exc:
            raise StorageError("Agent Report context provenance is not JSON serializable") from exc
        source = report.get("source")
        branch_version = report.get("branch_state_version")
        if isinstance(branch_version, bool) or not isinstance(branch_version, int):
            raise StorageError("Agent Report branch_state_version must be an integer")
        self.db.begin()
        try:
            existing = self.db.query("SELECT * FROM agent_reports WHERE request_uid=?", (request_uid,))
            if existing:
                row = dict(existing[0])
                if row["branch_uid"] != branch_uid or row["report_hash"] != report_hash or row["prompt_hash"] != prompt_hash:
                    raise VersionConflict("request_uid already belongs to a different Agent Report")
                reasons = self._agent_report_stale_reasons(branch_uid, row)
                self.db.commit()
                return self._decode_agent_report(row, stale=bool(reasons), stale_reasons=reasons)
            if self.get_state_version(branch_uid) != branch_version:
                raise VersionConflict("branch changed after Agent Report generation")
            self._agent_report_source(branch_uid, source)
            report_uid = "areport-" + uuid.uuid4().hex
            source = source or {}
            self.db.exec(
                "INSERT INTO agent_reports (report_uid,branch_uid,role_id,provider,model,request_uid,"
                "branch_state_version,target_type,target_uid,source_draft_uid,source_version_no,"
                "source_content_hash,prompt_text,prompt_hash,context_source_refs,context_stats,"
                "report_text,report_hash,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (report_uid, branch_uid, role_id, str(report.get("provider") or "custom"),
                 str(report.get("model") or "unknown"), request_uid, branch_version,
                 source.get("target_type"), source.get("target_uid"), source.get("draft_uid"),
                 source.get("version_no"), source.get("content_hash"), prompt, prompt_hash,
                 context_refs, context_stats, report_text, report_hash, now_ts()))
            rows = self.db.query("SELECT * FROM agent_reports WHERE report_uid=?", (report_uid,))
            if len(rows) != 1:
                raise StorageError("Agent Report read-back failed")
            saved = dict(rows[0])
            if (saved["report_hash"] != report_hash or saved["prompt_hash"] != prompt_hash
                    or hashlib.sha256(saved["report_text"].encode("utf-8")).hexdigest() != report_hash):
                raise StorageError("Agent Report read-back hash verification failed")
            self.db.commit()
            return self._decode_agent_report(saved, stale=False, stale_reasons=[])
        except Exception:
            self.db.rollback()
            raise

    @staticmethod
    def _decode_agent_report(row, stale=False, stale_reasons=None):
        item = dict(row)
        item["context_source_refs"] = json.loads(item.pop("context_source_refs"))
        item["context_stats"] = json.loads(item.pop("context_stats"))
        item["stale"] = bool(stale)
        item["stale_reasons"] = list(stale_reasons or [])
        return item

    def get_agent_report(self, branch_uid, report_uid):
        rows = self.db.query("SELECT * FROM agent_reports WHERE branch_uid=? AND report_uid=?",
                             (branch_uid, report_uid))
        if not rows:
            raise NotFoundError("unknown Agent Report for this branch")
        row = dict(rows[0])
        reasons = self._agent_report_stale_reasons(branch_uid, row)
        return self._decode_agent_report(row, stale=bool(reasons), stale_reasons=reasons)

    def list_agent_reports(self, branch_uid, role_id=None, limit=50):
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
            raise StorageError("Agent Report limit must be between 1 and 200")
        if role_id is not None and role_id not in self._AGENT_REPORT_ROLES:
            raise StorageError("invalid Agent Report role filter")
        sql = "SELECT * FROM agent_reports WHERE branch_uid=?"
        params = [branch_uid]
        if role_id:
            sql += " AND role_id=?"
            params.append(role_id)
        sql += " ORDER BY created_at DESC,report_uid DESC LIMIT ?"
        params.append(limit)
        result = []
        for raw in self.db.query(sql, tuple(params)):
            row = dict(raw)
            reasons = self._agent_report_stale_reasons(branch_uid, row)
            result.append(self._decode_agent_report(row, stale=bool(reasons), stale_reasons=reasons))
        return result

    def _agent_report_stale_reasons(self, branch_uid, row):
        reasons = []
        try:
            current_version = self.get_state_version(branch_uid)
        except Exception:
            return ["branch_unavailable"]
        if current_version != row["branch_state_version"]:
            reasons.append("branch_state_changed")
        if row.get("source_draft_uid"):
            source = {
                "target_type": row["target_type"], "target_uid": row["target_uid"],
                "draft_uid": row["source_draft_uid"], "version_no": row["source_version_no"],
                "content_hash": row["source_content_hash"],
            }
            try:
                self._agent_report_source(branch_uid, source)
            except Exception:
                reasons.append("source_candidate_changed_or_unavailable")
        return reasons
