"""DraftMixin: extracted Adapter subsystem; behavior-preserving modularization."""
from .common import *

class DraftMixin:
    @staticmethod
    def _draft_table(object_type):
        if object_type == "scene":
            return "writing_scene_drafts", "scene_uid"
        if object_type == "chapter":
            return "writing_chapter_drafts", "chapter_uid"
        raise StorageError("object_type must be scene or chapter")

    def _writing_object_belongs(self, branch_uid, object_type, object_uid):
        if object_type == "scene":
            sql = ("SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid "
                   "JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid "
                   "JOIN branches br ON br.branch_uid=? WHERE s.scene_uid=? AND p.story_uid=br.story_uid")
        elif object_type == "chapter":
            sql = ("SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid "
                   "JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=? "
                   "WHERE c.chapter_uid=? AND p.story_uid=br.story_uid")
        else:
            raise StorageError("object_type must be scene or chapter")
        return bool(self.db.query(sql,(branch_uid,object_uid)))

    def _writing_audit(self, branch_uid, object_type, object_uid, draft_uid, action,
                       before_hash=None, after_hash=None, reason="", actor="user",
                       source_message_uid=None, source_swipe_uid=None, source_revision=None,
                       is_baseline=0):
        # Keep audit order deterministic even when several writes happen in one clock second.
        latest = self.db.query(
            "SELECT COALESCE(MAX(created_at),0) AS ts FROM writing_audit WHERE branch_uid=?",
            (branch_uid,))[0]["ts"]
        created_at = max(now_ts(), int(latest) + 1)
        self.db.exec(
            "INSERT INTO writing_audit (audit_uid,branch_uid,object_type,object_uid,draft_uid,action,"
            "before_hash,after_hash,reason,actor,source_message_uid,source_swipe_uid,source_revision,is_baseline,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("waudit-"+uuid.uuid4().hex,branch_uid,object_type,object_uid,draft_uid,action,
             before_hash,after_hash,reason,actor,source_message_uid,source_swipe_uid,source_revision,
             int(is_baseline),created_at))

    def create_draft(self, branch_uid, object_type, object_uid, content, expected_version,
                     source_type="manual", parent_draft_uid=None, reason="", actor="user",
                     source_message_uid=None, source_swipe_uid=None, source_revision=None, metadata=None):
        """Create an immutable candidate version; accepted manuscript and Canon stay untouched."""
        table, object_col = self._draft_table(object_type)
        if not isinstance(content,str) or not content.strip():
            raise StorageError("draft content must be a non-empty string")
        if source_type not in ("generation","manual","revision","import"):
            raise StorageError("invalid draft source_type")
        if expected_version is None:
            raise VersionConflict("expected_version is mandatory")
        if source_revision is not None and (not isinstance(source_revision,int) or source_revision < 1):
            raise StorageError("source_revision must be a positive integer")
        if not self._writing_object_belongs(branch_uid,object_type,object_uid):
            raise StorageError("writing object does not belong to branch story")
        draft_uid = ("sdraft-" if object_type == "scene" else "cdraft-")+uuid.uuid4().hex
        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        self.db.begin()
        try:
            current = self.get_state_version(branch_uid)
            if current != expected_version:
                raise VersionConflict("branch state changed: expected %d, got %d" % (expected_version,current))
            if parent_draft_uid is not None:
                parent = self.db.query("SELECT content_hash FROM %s WHERE branch_uid=? AND %s=? AND draft_uid=?" %
                                       (table,object_col),(branch_uid,object_uid,parent_draft_uid))
                if not parent:
                    raise StorageError("parent draft must belong to the same branch and object")
            version_no = self.db.query("SELECT COALESCE(MAX(version_no),0)+1 AS n FROM %s WHERE branch_uid=? AND %s=?" %
                                       (table,object_col),(branch_uid,object_uid))[0]["n"]
            now = now_ts()
            columns = ["draft_uid","branch_uid",object_col,"version_no","content","content_hash","status",
                       "source_type","source_message_uid","source_swipe_uid","source_revision",
                       "parent_draft_uid","reason","metadata","created_at","accepted_at"]
            values = [draft_uid,branch_uid,object_uid,version_no,content,content_hash,"candidate",
                      source_type,source_message_uid,source_swipe_uid,source_revision,parent_draft_uid,
                      reason,json.dumps(metadata or {},ensure_ascii=False,sort_keys=True),now,None]
            self.db.exec("INSERT INTO %s (%s) VALUES (%s)" %
                         (table,",".join(columns),",".join("?" for _ in columns)),tuple(values))
            action = "patch_created" if parent_draft_uid else "candidate_created"
            self._writing_audit(branch_uid,object_type,object_uid,draft_uid,action,
                                after_hash=content_hash,reason=reason,actor=actor,
                                source_message_uid=source_message_uid,source_swipe_uid=source_swipe_uid,
                                source_revision=source_revision)
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid,expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during candidate creation")
            result = dict(self.db.query("SELECT * FROM %s WHERE draft_uid=?" % table,(draft_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def list_drafts(self, branch_uid, object_type, object_uid):
        table, object_col = self._draft_table(object_type)
        return [dict(r) for r in self.db.query(
            "SELECT * FROM %s WHERE branch_uid=? AND %s=? ORDER BY version_no" % (table,object_col),
            (branch_uid,object_uid))]

    def review_draft(self, branch_uid, object_type, object_uid, draft_uid, expected_version,
                     reason="", actor="user"):
        table, object_col = self._draft_table(object_type)
        if expected_version is None:
            raise VersionConflict("expected_version is mandatory")
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            rows = self.db.query("SELECT * FROM %s WHERE branch_uid=? AND %s=? AND draft_uid=?" %
                                 (table,object_col),(branch_uid,object_uid,draft_uid))
            if not rows or rows[0]["status"] != "candidate":
                raise StorageError("only candidate drafts can enter review")
            self.db.exec("UPDATE %s SET status='review' WHERE draft_uid=?" % table,(draft_uid,))
            self._writing_audit(branch_uid,object_type,object_uid,draft_uid,"reviewed",
                                after_hash=rows[0]["content_hash"],reason=reason,actor=actor)
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid,expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during review")
            result = dict(self.db.query("SELECT * FROM %s WHERE draft_uid=?" % table,(draft_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def reject_draft(self, branch_uid, object_type, object_uid, draft_uid, expected_version,
                     reason="", actor="user"):
        table, object_col = self._draft_table(object_type)
        if expected_version is None:
            raise VersionConflict("expected_version is mandatory")
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            rows = self.db.query("SELECT * FROM %s WHERE branch_uid=? AND %s=? AND draft_uid=?" %
                                 (table,object_col),(branch_uid,object_uid,draft_uid))
            if not rows or rows[0]["status"] not in ("candidate","review"):
                raise StorageError("only candidate/review drafts can be rejected")
            self.db.exec("UPDATE %s SET status='rejected' WHERE draft_uid=?" % table,(draft_uid,))
            self._writing_audit(branch_uid,object_type,object_uid,draft_uid,"rejected",
                                before_hash=rows[0]["content_hash"],reason=reason,actor=actor)
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid,expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during rejection")
            result = dict(self.db.query("SELECT * FROM %s WHERE draft_uid=?" % table,(draft_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def accept_draft(self, branch_uid, object_type, object_uid, draft_uid, expected_version,
                     reason="", actor="user"):
        """Accept one candidate transactionally and switch exactly one branch-local pointer."""
        table, object_col = self._draft_table(object_type)
        if expected_version is None:
            raise VersionConflict("expected_version is mandatory")
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            if not self._writing_object_belongs(branch_uid,object_type,object_uid):
                raise StorageError("writing object does not belong to branch story")
            rows = self.db.query("SELECT * FROM %s WHERE branch_uid=? AND %s=? AND draft_uid=?" %
                                 (table,object_col),(branch_uid,object_uid,draft_uid))
            if not rows or rows[0]["status"] not in ("candidate","review"):
                raise StorageError("only candidate/review drafts can be accepted")
            draft = dict(rows[0])
            actual_hash = hashlib.sha256(draft["content"].encode("utf-8")).hexdigest()
            if actual_hash != draft["content_hash"]:
                raise StorageError("draft content hash mismatch")
            state = self.db.query("SELECT accepted_draft_uid FROM writing_object_state "
                                  "WHERE branch_uid=? AND object_type=? AND object_uid=?",
                                  (branch_uid,object_type,object_uid))
            old_uid = state[0]["accepted_draft_uid"] if state else None
            before_hash = None
            if old_uid:
                old = self.db.query("SELECT content_hash FROM %s WHERE branch_uid=? AND %s=? AND draft_uid=? AND status='accepted'" %
                                    (table,object_col),(branch_uid,object_uid,old_uid))
                if not old:
                    raise StorageError("accepted pointer does not resolve to an accepted draft")
                before_hash = old[0]["content_hash"]
            self.db.exec("UPDATE %s SET status='accepted',accepted_at=? WHERE draft_uid=?" %
                         table,(now_ts(),draft_uid))
            self._writing_audit(branch_uid,object_type,object_uid,draft_uid,"accepted",
                                before_hash=before_hash,after_hash=actual_hash,reason=reason,actor=actor,
                                source_message_uid=draft.get("source_message_uid"),
                                source_swipe_uid=draft.get("source_swipe_uid"),
                                source_revision=draft.get("source_revision"))
            if state:
                changed = self.db.exec("UPDATE writing_object_state SET accepted_draft_uid=?,status='accepted',updated_at=? "
                                       "WHERE branch_uid=? AND object_type=? AND object_uid=? AND accepted_draft_uid IS ?",
                                       (draft_uid,now_ts(),branch_uid,object_type,object_uid,old_uid)).rowcount
            else:
                changed = self.db.exec("INSERT INTO writing_object_state "
                                       "(branch_uid,object_type,object_uid,status,outline_text,accepted_draft_uid,metadata,"
                                       "content_hash,lifecycle_state,updated_at) VALUES (?,?,?,'accepted','',?,'{}',?,'active',?)",
                                       (branch_uid,object_type,object_uid,draft_uid,actual_hash,now_ts())).rowcount
            if changed != 1:
                raise VersionConflict("accepted draft pointer update failed")
            # The previous accepted version is archived only after the pointer has moved.
            if old_uid:
                self.db.exec("UPDATE %s SET status='archived' WHERE draft_uid=?" % table,(old_uid,))
            after = self.get_state_version(branch_uid)
            if after != expected_version + 1:
                raise StorageError("acceptance must advance branch state_version exactly once")
            pointer = self.db.query("SELECT accepted_draft_uid FROM writing_object_state "
                                    "WHERE branch_uid=? AND object_type=? AND object_uid=?",
                                    (branch_uid,object_type,object_uid))[0]["accepted_draft_uid"]
            if pointer != draft_uid:
                raise StorageError("accepted draft pointer read-back mismatch")
            self.db.commit()
            return {"draft":dict(self.db.query("SELECT * FROM %s WHERE draft_uid=?" % table,(draft_uid,))[0]),
                    "previous_draft_uid":old_uid,"accepted_draft_uid":pointer,"state_version":after}
        except Exception:
            self.db.rollback()
            raise

