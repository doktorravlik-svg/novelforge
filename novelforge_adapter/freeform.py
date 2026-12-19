"""FreeformMixin: extracted Adapter subsystem; behavior-preserving modularization."""
from .common import *

class FreeformMixin:
    def _freeform_audit_timestamp(self, branch_uid, document_uid):
        rows = self.db.query(
            "SELECT COALESCE(MAX(created_at),0) AS latest FROM writing_freeform_audit "
            "WHERE branch_uid=? AND document_uid=?", (branch_uid,document_uid))
        return max(now_ts(), rows[0]["latest"] + 1)

    def create_freeform_document(self, branch_uid, title="", document_uid=None, metadata=None, actor="user"):
        """Create a stable story-level freeform document and its branch-local state."""
        if not self.db.query("SELECT 1 FROM branches WHERE branch_uid=?", (branch_uid,)):
            raise StorageError("unknown branch")
        branch = self.db.query("SELECT story_uid FROM branches WHERE branch_uid=?", (branch_uid,))[0]
        document_uid = document_uid or ("fdoc-" + uuid.uuid4().hex)
        if not isinstance(title, str):
            raise StorageError("freeform document title must be text")
        self.db.begin()
        try:
            existing = self.db.query("SELECT story_uid FROM writing_freeform_documents WHERE document_uid=?",
                                     (document_uid,))
            if existing and existing[0]["story_uid"] != branch["story_uid"]:
                raise StorageError("freeform document belongs to another story")
            if not existing:
                self.db.exec("INSERT INTO writing_freeform_documents "
                             "(document_uid,story_uid,title,metadata,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                             (document_uid,branch["story_uid"],title,
                              json.dumps(metadata or {},ensure_ascii=False,sort_keys=True),now_ts(),now_ts()))
            state = self.db.query("SELECT 1 FROM writing_freeform_state WHERE branch_uid=? AND document_uid=?",
                                  (branch_uid,document_uid))
            if state:
                result = dict(self.db.query("SELECT * FROM writing_freeform_documents WHERE document_uid=?",
                                            (document_uid,))[0])
                self.db.commit()
                return result
            self.db.exec("INSERT INTO writing_freeform_state "
                         "(branch_uid,document_uid,status,accepted_draft_uid,metadata,updated_at) "
                         "VALUES (?,?,'drafting',NULL,'{}',?)", (branch_uid,document_uid,now_ts()))
            self.db.exec("INSERT INTO writing_freeform_audit "
                         "(audit_uid,branch_uid,document_uid,action,reason,actor,created_at) "
                         "VALUES (?,?,?,'document_created','',?,?)",
                         ("faudit-"+uuid.uuid4().hex,branch_uid,document_uid,actor,
                           self._freeform_audit_timestamp(branch_uid,document_uid)))
            self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=?",
                         (branch_uid,))
            result = dict(self.db.query("SELECT * FROM writing_freeform_documents WHERE document_uid=?",
                                        (document_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def create_freeform_draft(self, branch_uid, document_uid, content, expected_version,
                              source_type="manual", parent_draft_uid=None, reason="", actor="user",
                              source_message_uid=None, source_swipe_uid=None, source_revision=None, metadata=None):
        """Create an immutable freeform Candidate; never changes its accepted pointer."""
        if not isinstance(content,str) or not content.strip():
            raise StorageError("freeform draft content must be non-empty")
        if source_type not in ("generation","manual","revision","import"):
            raise StorageError("invalid freeform draft source_type")
        if source_revision is not None and (isinstance(source_revision,bool) or not isinstance(source_revision,int) or source_revision<1):
            raise StorageError("source_revision must be a positive integer")
        self.db.begin()
        try:
            current = self.get_state_version(branch_uid)
            if current != expected_version:
                raise VersionConflict("branch state changed: expected %d, got %d" % (expected_version,current))
            state = self.db.query("SELECT status FROM writing_freeform_state WHERE branch_uid=? AND document_uid=?",
                                  (branch_uid,document_uid))
            if not state:
                raise StorageError("freeform document must be created for this branch before adding a Candidate")
            doc = self.db.query("SELECT 1 FROM writing_freeform_documents d JOIN branches b "
                                "ON b.story_uid=d.story_uid WHERE d.document_uid=? AND b.branch_uid=?",
                                (document_uid,branch_uid))
            if not doc:
                raise StorageError("freeform document does not belong to branch story")
            if parent_draft_uid is not None and not self.db.query(
                "SELECT 1 FROM writing_freeform_drafts WHERE branch_uid=? AND document_uid=? AND draft_uid=?",
                (branch_uid,document_uid,parent_draft_uid)):
                raise StorageError("parent freeform draft must belong to same branch and document")
            version = self.db.query("SELECT COALESCE(MAX(version_no),0)+1 AS n FROM writing_freeform_drafts "
                                    "WHERE branch_uid=? AND document_uid=?", (branch_uid,document_uid))[0]["n"]
            draft_uid = "fdraft-" + uuid.uuid4().hex
            content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
            self.db.exec("INSERT INTO writing_freeform_drafts "
                "(draft_uid,branch_uid,document_uid,version_no,content,content_hash,status,source_type,"
                "source_message_uid,source_swipe_uid,source_revision,parent_draft_uid,reason,metadata,created_at,accepted_at) "
                "VALUES (?,?,?,?,?,?,'candidate',?,?,?,?,?,?,?, ?,NULL)",
                (draft_uid,branch_uid,document_uid,version,content,content_hash,source_type,
                 source_message_uid,source_swipe_uid,source_revision,parent_draft_uid,reason,
                 json.dumps(metadata or {},ensure_ascii=False,sort_keys=True),now_ts()))
            self.db.exec("INSERT INTO writing_freeform_audit "
                "(audit_uid,branch_uid,document_uid,draft_uid,action,after_hash,reason,actor,"
                "source_message_uid,source_swipe_uid,source_revision,created_at) "
                "VALUES (?,?,?,? ,?,?, ?,?,?,?,?,?)",
                ("faudit-"+uuid.uuid4().hex,branch_uid,document_uid,draft_uid,
                 "patch_created" if parent_draft_uid else "candidate_created",content_hash,reason,actor,
                 source_message_uid,source_swipe_uid,source_revision,
                  self._freeform_audit_timestamp(branch_uid,document_uid)))
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid,expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during freeform Candidate creation")
            result = dict(self.db.query("SELECT * FROM writing_freeform_drafts WHERE draft_uid=?",(draft_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def import_freeform_manuscript(self, branch_uid, parts, expected_version,
                                   reason="", actor="user", source_name=""):
        """Import parsed parts as NEW Freeform documents (one transaction).

        Each part becomes a fresh story-level Freeform document plus a root
        Candidate v1 (source_type="import", parent NULL) so it immediately
        participates in history/Diff. Either every part lands or none does,
        and the branch state_version advances exactly once. Mode isolation:
        Book/Chapter/Scene rows are never touched.
        """
        if not isinstance(parts, (list, tuple)) or not parts:
            raise StorageError("import requires at least one manuscript part")
        if not isinstance(reason, str):
            raise StorageError("import reason must be text")
        if source_name is None:
            source_name = ""
        if not isinstance(source_name, str):
            raise StorageError("import source_name must be text")
        prepared = []
        for part in parts:
            if not isinstance(part, dict):
                raise StorageError("import part must be an object")
            content = part.get("content")
            title = part.get("title") or ""
            if not isinstance(content, str) or not content.strip():
                raise StorageError("import part content must be non-empty text")
            if not isinstance(title, str):
                raise StorageError("import part title must be text")
            prepared.append((title.strip() or source_name.strip()
                             or "Imported manuscript", content))
        self.db.begin()
        try:
            current = self.get_state_version(branch_uid)
            if current != expected_version:
                raise VersionConflict("branch state changed: expected %d, got %d"
                                      % (expected_version, current))
            branch = self.db.query(
                "SELECT story_uid FROM branches WHERE branch_uid=?", (branch_uid,))[0]
            documents = []
            drafts = []
            doc_meta = json.dumps({"imported_from": source_name} if source_name else {},
                                  ensure_ascii=False, sort_keys=True)
            for index, (title, content) in enumerate(prepared):
                self._import_one_part(branch, branch_uid, index, title, content,
                                      source_name, doc_meta, reason, actor,
                                      documents, drafts)
            if self.db.exec(
                    "UPDATE branches SET state_version=state_version+1 "
                    "WHERE branch_uid=? AND state_version=?",
                    (branch_uid, expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during manuscript import")
            self.db.commit()
            return {"documents": documents, "drafts": drafts,
                    "state_version": expected_version + 1}
        except Exception:
            self.db.rollback()
            raise

    def _import_one_part(self, branch, branch_uid, index, title, content,
                         source_name, doc_meta, reason, actor,
                         documents, drafts):
        document_uid = "fdoc-" + uuid.uuid4().hex
        self.db.exec(
            "INSERT INTO writing_freeform_documents "
            "(document_uid,story_uid,title,metadata,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?)",
            (document_uid, branch["story_uid"], title, doc_meta, now_ts(), now_ts()))
        self.db.exec(
            "INSERT INTO writing_freeform_state "
            "(branch_uid,document_uid,status,accepted_draft_uid,metadata,updated_at) "
            "VALUES (?,?,'drafting',NULL,'{}',?)",
            (branch_uid, document_uid, now_ts()))
        self.db.exec(
            "INSERT INTO writing_freeform_audit "
            "(audit_uid,branch_uid,document_uid,action,reason,actor,created_at) "
            "VALUES (?,?,?,'document_created','',?,?)",
            ("faudit-" + uuid.uuid4().hex, branch_uid, document_uid, actor,
             self._freeform_audit_timestamp(branch_uid, document_uid)))
        version = self.db.query(
            "SELECT COALESCE(MAX(version_no),0)+1 AS n FROM writing_freeform_drafts "
            "WHERE branch_uid=? AND document_uid=?",
            (branch_uid, document_uid))[0]["n"]
        draft_uid = "fdraft-" + uuid.uuid4().hex
        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        draft_meta = json.dumps(
            {"import_source": source_name, "import_part_index": index},
            ensure_ascii=False, sort_keys=True)
        self.db.exec(
            "INSERT INTO writing_freeform_drafts "
            "(draft_uid,branch_uid,document_uid,version_no,content,content_hash,status,source_type,"
            "source_message_uid,source_swipe_uid,source_revision,parent_draft_uid,reason,metadata,created_at,accepted_at) "
            "VALUES (?,?,?,?,?,?,'candidate','import',NULL,NULL,NULL,NULL,?,?,?,NULL)",
            (draft_uid, branch_uid, document_uid, version, content, content_hash,
             reason, draft_meta, now_ts()))
        self.db.exec(
            "INSERT INTO writing_freeform_audit "
            "(audit_uid,branch_uid,document_uid,draft_uid,action,after_hash,reason,actor,"
            "source_message_uid,source_swipe_uid,source_revision,created_at) "
            "VALUES (?,?,?,?,'candidate_created',?,?,?,?,?,?,?)",
            ("faudit-" + uuid.uuid4().hex, branch_uid, document_uid, draft_uid,
             content_hash, reason, actor, None, None, None,
             self._freeform_audit_timestamp(branch_uid, document_uid)))
        documents.append(dict(self.db.query(
            "SELECT * FROM writing_freeform_documents WHERE document_uid=?",
            (document_uid,))[0]))
        drafts.append(dict(self.db.query(
            "SELECT * FROM writing_freeform_drafts WHERE draft_uid=?",
            (draft_uid,))[0]))

    def review_freeform_draft(self, branch_uid, document_uid, draft_uid, expected_version,
                              reason="", actor="user"):
        """Move a Freeform Candidate into review without changing accepted content."""
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            rows = self.db.query("SELECT * FROM writing_freeform_drafts WHERE branch_uid=? "
                                 "AND document_uid=? AND draft_uid=?",
                                 (branch_uid,document_uid,draft_uid))
            if not rows or rows[0]["status"] != "candidate":
                raise StorageError("only candidate Freeform drafts can enter review")
            draft = dict(rows[0])
            self.db.exec("UPDATE writing_freeform_drafts SET status='review' WHERE draft_uid=?",(draft_uid,))
            self.db.exec("UPDATE writing_freeform_state SET status='review',updated_at=? "
                         "WHERE branch_uid=? AND document_uid=?",
                         (now_ts(),branch_uid,document_uid))
            self.db.exec("INSERT INTO writing_freeform_audit "
                "(audit_uid,branch_uid,document_uid,draft_uid,action,after_hash,reason,actor,created_at) "
                "VALUES (?,?,?,?, 'reviewed',?,?,?,?)",
                ("faudit-"+uuid.uuid4().hex,branch_uid,document_uid,draft_uid,
                 draft["content_hash"],reason,actor,
                  self._freeform_audit_timestamp(branch_uid,document_uid)))
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid,expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during Freeform review")
            result = dict(self.db.query("SELECT * FROM writing_freeform_drafts WHERE draft_uid=?",(draft_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def reject_freeform_draft(self, branch_uid, document_uid, draft_uid, expected_version,
                              reason="", actor="user"):
        """Reject a Candidate while preserving accepted content and its pointer."""
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            rows = self.db.query("SELECT * FROM writing_freeform_drafts WHERE branch_uid=? "
                                 "AND document_uid=? AND draft_uid=?",
                                 (branch_uid,document_uid,draft_uid))
            if not rows or rows[0]["status"] not in ("candidate","review"):
                raise StorageError("only candidate/review Freeform drafts can be rejected")
            draft = dict(rows[0])
            self.db.exec("UPDATE writing_freeform_drafts SET status='rejected' WHERE draft_uid=?",(draft_uid,))
            self.db.exec("UPDATE writing_freeform_state SET status=CASE "
                         "WHEN EXISTS (SELECT 1 FROM writing_freeform_drafts WHERE branch_uid=? "
                         "AND document_uid=? AND status='review') THEN 'review' "
                         "WHEN accepted_draft_uid IS NULL THEN 'drafting' ELSE 'accepted' END,updated_at=? "
                         "WHERE branch_uid=? AND document_uid=?",
                         (branch_uid,document_uid,now_ts(),branch_uid,document_uid))
            self.db.exec("INSERT INTO writing_freeform_audit "
                "(audit_uid,branch_uid,document_uid,draft_uid,action,before_hash,reason,actor,created_at) "
                "VALUES (?,?,?,?, 'rejected',?,?,?,?)",
                ("faudit-"+uuid.uuid4().hex,branch_uid,document_uid,draft_uid,
                 draft["content_hash"],reason,actor,
                  self._freeform_audit_timestamp(branch_uid,document_uid)))
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid,expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during Freeform rejection")
            result = dict(self.db.query("SELECT * FROM writing_freeform_drafts WHERE draft_uid=?",(draft_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def list_freeform_drafts(self, branch_uid, document_uid):
        return [dict(r) for r in self.db.query(
            "SELECT * FROM writing_freeform_drafts WHERE branch_uid=? AND document_uid=? ORDER BY version_no",
            (branch_uid,document_uid))]

    def accept_freeform_draft(self, branch_uid, document_uid, draft_uid, expected_version,
                              reason="", actor="user"):
        """Explicitly accept one branch-local freeform Candidate."""
        self.db.begin()
        try:
            if self.get_state_version(branch_uid) != expected_version:
                raise VersionConflict("branch state changed")
            rows = self.db.query("SELECT * FROM writing_freeform_drafts WHERE branch_uid=? AND document_uid=? AND draft_uid=?",
                                 (branch_uid,document_uid,draft_uid))
            if not rows or rows[0]["status"] not in ("candidate","review"):
                raise StorageError("only candidate/review freeform drafts can be accepted")
            draft = dict(rows[0])
            if hashlib.sha256(draft["content"].encode("utf-8")).hexdigest() != draft["content_hash"]:
                raise StorageError("freeform draft content hash mismatch")
            state = self.db.query("SELECT accepted_draft_uid FROM writing_freeform_state WHERE branch_uid=? AND document_uid=?",
                                  (branch_uid,document_uid))
            if not state:
                raise StorageError("freeform state is missing")
            old_uid = state[0]["accepted_draft_uid"]
            old_hash = None
            if old_uid:
                old = self.db.query("SELECT content_hash FROM writing_freeform_drafts WHERE branch_uid=? "
                                    "AND document_uid=? AND draft_uid=? AND status='accepted'",
                                    (branch_uid,document_uid,old_uid))
                if not old:
                    raise StorageError("freeform accepted pointer is invalid")
                old_hash = old[0]["content_hash"]
            self.db.exec("UPDATE writing_freeform_drafts SET status='accepted',accepted_at=? WHERE draft_uid=?",
                         (now_ts(),draft_uid))
            # Move the accepted pointer before archiving the previous version so the
            # status-transition trigger never sees the currently accepted draft archived.
            self.db.exec("UPDATE writing_freeform_state SET accepted_draft_uid=?,status='accepted',updated_at=? "
                         "WHERE branch_uid=? AND document_uid=?",
                         (draft_uid,now_ts(),branch_uid,document_uid))
            if old_uid:
                self.db.exec("UPDATE writing_freeform_drafts SET status='archived' WHERE draft_uid=?",(old_uid,))
            self.db.exec("INSERT INTO writing_freeform_audit "
                "(audit_uid,branch_uid,document_uid,draft_uid,action,before_hash,after_hash,reason,actor,"
                "source_message_uid,source_swipe_uid,source_revision,created_at) "
                "VALUES (?,?,?,?, 'accepted',?,?,?,?,?,?,?,?)",
                ("faudit-"+uuid.uuid4().hex,branch_uid,document_uid,draft_uid,old_hash,draft["content_hash"],
                 reason,actor,draft.get("source_message_uid"),draft.get("source_swipe_uid"),
                 draft.get("source_revision"),
                  self._freeform_audit_timestamp(branch_uid,document_uid)))
            if self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=? AND state_version=?",
                            (branch_uid,expected_version)).rowcount != 1:
                raise VersionConflict("branch state changed during freeform acceptance")
            result = dict(self.db.query("SELECT * FROM writing_freeform_drafts WHERE draft_uid=?",(draft_uid,))[0])
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise




    def list_freeform_documents(self, branch_uid):
        """List story-level Freeform documents available in one branch."""
        return [dict(row) for row in self.db.query(
            "SELECT d.document_uid,d.title,d.metadata,d.created_at,d.updated_at,"
            "s.status,s.accepted_draft_uid,s.updated_at AS state_updated_at "
            "FROM writing_freeform_documents d "
            "JOIN writing_freeform_state s ON s.document_uid=d.document_uid "
            "JOIN branches b ON b.branch_uid=s.branch_uid AND b.story_uid=d.story_uid "
            "WHERE s.branch_uid=? ORDER BY d.updated_at DESC,d.document_uid",
            (branch_uid,))]
