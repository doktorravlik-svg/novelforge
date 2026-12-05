"""BranchMixin: extracted Adapter subsystem; behavior-preserving modularization."""
from .common import *

class BranchMixin:
    def ensure_branch(self, branch_uid, story_uid, chat_uid, parent=None):
        """Create a root branch or an immutable, independently materialized fork."""
        self.db.begin()
        try:
            existing = self.db.query("SELECT story_uid,chat_uid,parent_branch_uid FROM branches WHERE branch_uid=?",
                                     (branch_uid,))
            if existing:
                row = existing[0]
                if row["story_uid"] != story_uid or row["chat_uid"] != chat_uid:
                    raise StorageError("branch identity mismatch")
                if row["parent_branch_uid"] != parent:
                    raise StorageError("branch parent mismatch")
                if parent is not None:
                    saved = self.db.query("SELECT parent_branch_uid,parent_state_version,payload,content_hash "
                                          "FROM branch_snapshots WHERE child_branch_uid=?",(branch_uid,))
                    if not saved:
                        raise StorageError("existing child branch has no immutable fork snapshot")
                    if saved[0]["parent_branch_uid"] != parent:
                        raise StorageError("existing fork snapshot parent mismatch")
                    if saved[0]["content_hash"] != sha256(json.loads(saved[0]["payload"])):
                        raise StorageError("existing fork snapshot hash mismatch")
                self.db.commit()
                return
            if parent is None:
                self.db.exec("INSERT INTO branches (branch_uid,story_uid,chat_uid,parent_branch_uid,created_at,state_version) "
                             "VALUES (?,?,?,NULL,?,0)", (branch_uid,story_uid,chat_uid,now_ts()))
                self.db.commit()
                return
            parent_rows = self.db.query("SELECT story_uid,state_version FROM branches WHERE branch_uid=?", (parent,))
            if not parent_rows:
                raise StorageError("unknown parent branch " + str(parent))
            if parent_rows[0]["story_uid"] != story_uid:
                raise StorageError("parent branch belongs to another story")
            parent_version = parent_rows[0]["state_version"]
            snapshot = self._capture_branch_snapshot(parent,parent_version)
            payload = json.dumps(snapshot,ensure_ascii=False,sort_keys=True)
            self.db.exec("INSERT INTO branches (branch_uid,story_uid,chat_uid,parent_branch_uid,created_at,state_version) "
                         "VALUES (?,?,?,?,?,0)", (branch_uid,story_uid,chat_uid,parent,now_ts()))
            self.db.exec("INSERT INTO branch_snapshots (snapshot_uid,child_branch_uid,parent_branch_uid,parent_state_version,"
                         "payload,content_hash,created_at) VALUES (?,?,?,?,?,?,?)",
                         ("bfs-"+uuid.uuid4().hex,branch_uid,parent,parent_version,payload,sha256(snapshot),now_ts()))
            self._materialize_branch_snapshot(branch_uid,snapshot)
            # Fork materialization is the child baseline, not a child-local edit.
            self.db.exec("UPDATE branches SET state_version=0 WHERE branch_uid=?", (branch_uid,))
            saved = self.db.query("SELECT payload,content_hash,parent_state_version FROM branch_snapshots WHERE child_branch_uid=?",
                                  (branch_uid,))
            if (len(saved) != 1 or saved[0]["content_hash"] != sha256(json.loads(saved[0]["payload"]))
                    or saved[0]["parent_state_version"] != parent_version):
                raise StorageError("fork snapshot read-back verification failed")
            self._verify_materialized_snapshot(branch_uid,snapshot)
            self.db.commit()
        except Exception:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise

    def _capture_branch_snapshot(self, branch_uid, state_version):
        tables = {}
        for table in ("entities","events","ledger","init_cards","summaries","scene_state",
                      "writing_object_state","writing_scene_notes","writing_scene_beats",
                      "writing_scene_drafts","writing_chapter_drafts","writing_audit",
                      "writing_freeform_state","writing_freeform_drafts","writing_freeform_audit"):
            if table == "entities":
                rows = self.db.query("SELECT * FROM entities WHERE branch_uid=? ORDER BY entity_uid",(branch_uid,))
            elif table == "writing_scene_drafts":
                rows = self.db.query("SELECT * FROM writing_scene_drafts WHERE branch_uid=? ORDER BY scene_uid,version_no",(branch_uid,))
            elif table == "writing_chapter_drafts":
                rows = self.db.query("SELECT * FROM writing_chapter_drafts WHERE branch_uid=? ORDER BY chapter_uid,version_no",(branch_uid,))
            elif table == "writing_audit":
                rows = self.db.query("SELECT * FROM writing_audit WHERE branch_uid=? ORDER BY created_at,audit_uid",(branch_uid,))
            elif table in ("writing_freeform_state","writing_freeform_drafts","writing_freeform_audit"):
                order = {"writing_freeform_state":"document_uid", "writing_freeform_drafts":"document_uid,version_no", "writing_freeform_audit":"created_at,audit_uid"}[table]
                rows = self.db.query("SELECT * FROM %s WHERE branch_uid=? ORDER BY %s" % (table,order),(branch_uid,))
            else:
                rows = self.db.query("SELECT * FROM %s WHERE branch_uid=? AND lifecycle_state='active' ORDER BY rowid" % table,
                                     (branch_uid,))
            tables[table] = [dict(row) for row in rows]
        deps = self.db.query(
            "SELECT d.* FROM record_deps d JOIN ledger p ON p.record_uid=d.parent_record_uid "
            "JOIN ledger c ON c.record_uid=d.child_record_uid WHERE p.branch_uid=? AND c.branch_uid=? "
            "AND p.lifecycle_state='active' AND c.lifecycle_state='active' ORDER BY d.parent_record_uid,d.child_record_uid",
            (branch_uid,branch_uid))
        tables["record_deps"] = [dict(row) for row in deps]
        lineage = self.db.query("SELECT snapshot_uid,parent_branch_uid,parent_state_version "
                                "FROM branch_snapshots WHERE child_branch_uid=?",(branch_uid,))
        return {"format":3,"schema_version":SCHEMA_VERSION,"parent_branch_uid":branch_uid,"parent_state_version":state_version,
                "parent_snapshot":dict(lineage[0]) if lineage else None,"tables":tables}

    def _insert_copied_row(self, table, row, overrides):
        copied = dict(row)
        copied.update(overrides)
        columns = list(copied.keys())
        sql = "INSERT INTO %s (%s) VALUES (%s)" % (table,",".join(columns),",".join("?" for _ in columns))
        self.db.exec(sql,tuple(copied[column] for column in columns))

    def _materialize_branch_snapshot(self, child_uid, snapshot):
        tables = snapshot["tables"]
        entity_map, event_map, record_map = {}, {}, {}
        for row in tables.get("entities",[]):
            new_uid = "ent-" + uuid.uuid4().hex[:16]
            entity_map[row["entity_uid"]] = new_uid
            self._insert_copied_row("entities",row,{"entity_uid":new_uid,"branch_uid":child_uid})
        for row in tables.get("events",[]):
            new_uid = "evt-" + uuid.uuid4().hex[:16]
            event_map[row["event_uid"]] = new_uid
            self._insert_copied_row("events",row,{"event_uid":new_uid,"branch_uid":child_uid})
        for row in tables.get("ledger",[]):
            record_map[row["record_uid"]] = "rec-" + uuid.uuid4().hex[:16]
        parent_uid = snapshot["parent_branch_uid"]
        for row in tables.get("ledger",[]):
            old_entity, old_event = row.get("entity_uid"), row.get("ref_event_uid")
            if old_entity is not None and old_entity not in entity_map:
                raise StorageError("fork snapshot has unresolved Ledger Entity reference")
            if old_event is not None and old_event not in event_map:
                raise StorageError("fork snapshot has unresolved Ledger Event reference")
            old_key = str(row["idempotency_key"])
            new_key = child_uid + old_key[len(parent_uid):] if old_key.startswith(parent_uid+"|") else child_uid+"|fork|"+old_key
            self._insert_copied_row("ledger",row,{
                "record_uid":record_map[row["record_uid"]],"branch_uid":child_uid,
                "entity_uid":entity_map.get(old_entity),"ref_event_uid":event_map.get(old_event),
                "idempotency_key":new_key})
        for row in tables.get("record_deps",[]):
            p, q = record_map.get(row["parent_record_uid"]), record_map.get(row["child_record_uid"])
            if p is None or q is None:
                raise StorageError("fork snapshot has unresolved Ledger dependency")
            self._insert_copied_row("record_deps",row,{"parent_record_uid":p,"child_record_uid":q})
        for table, uid_column, prefix in (("init_cards","card_uid","card"),
                                          ("summaries","summary_uid","sum"),
                                          ("scene_state","scene_uid","scn"),
                                          ("writing_scene_notes","note_uid","wnote"),
                                          ("writing_scene_beats","beat_uid","wbeat")):
            for row in tables.get(table,[]):
                self._insert_copied_row(table,row,{
                    uid_column:prefix+"-"+uuid.uuid4().hex[:16],"branch_uid":child_uid})

        scene_draft_map = {r["draft_uid"]:"sdraft-"+uuid.uuid4().hex[:16]
                           for r in tables.get("writing_scene_drafts",[])}
        chapter_draft_map = {r["draft_uid"]:"cdraft-"+uuid.uuid4().hex[:16]
                             for r in tables.get("writing_chapter_drafts",[])}
        for table, mapping in (("writing_scene_drafts",scene_draft_map),
                               ("writing_chapter_drafts",chapter_draft_map)):
            for row in tables.get(table,[]):
                old_parent = row.get("parent_draft_uid")
                if old_parent is not None and old_parent not in mapping:
                    raise StorageError("fork snapshot has unresolved parent draft reference")
                self._insert_copied_row(table,row,{
                    "draft_uid":mapping[row["draft_uid"]],"branch_uid":child_uid,
                    "parent_draft_uid":mapping.get(old_parent)})

        freeform_draft_map = {r["draft_uid"]:"fdraft-"+uuid.uuid4().hex[:16]
                              for r in tables.get("writing_freeform_drafts",[])}
        for row in tables.get("writing_freeform_drafts",[]):
            old_parent = row.get("parent_draft_uid")
            if old_parent is not None and old_parent not in freeform_draft_map:
                raise StorageError("fork snapshot has unresolved freeform parent draft reference")
            self._insert_copied_row("writing_freeform_drafts",row,{
                "draft_uid":freeform_draft_map[row["draft_uid"]], "branch_uid":child_uid,
                "parent_draft_uid":freeform_draft_map.get(old_parent)})

        for row in tables.get("writing_freeform_state",[]):
            old_accepted = row.get("accepted_draft_uid")
            if old_accepted is not None and old_accepted not in freeform_draft_map:
                raise StorageError("fork snapshot has unresolved freeform accepted pointer")
            self._insert_copied_row("writing_freeform_state",row,{
                "branch_uid":child_uid,"accepted_draft_uid":freeform_draft_map.get(old_accepted)})

        for row in tables.get("writing_freeform_audit",[]):
            old_draft = row.get("draft_uid")
            if old_draft is not None and old_draft not in freeform_draft_map:
                raise StorageError("fork snapshot has unresolved freeform audit draft reference")
            self._insert_copied_row("writing_freeform_audit",row,{
                "audit_uid":"faudit-"+uuid.uuid4().hex[:16], "branch_uid":child_uid,
                "draft_uid":freeform_draft_map.get(old_draft), "is_baseline":1})

        for row in tables.get("writing_audit",[]):
            mapping = scene_draft_map if row["object_type"] == "scene" else chapter_draft_map
            old_draft = row.get("draft_uid")
            if old_draft is not None and old_draft not in mapping:
                raise StorageError("fork snapshot has unresolved audit draft reference")
            self._insert_copied_row("writing_audit",row,{
                "audit_uid":"waudit-"+uuid.uuid4().hex[:16],
                "branch_uid":child_uid,"draft_uid":mapping.get(old_draft),"is_baseline":1})

        for row in tables.get("writing_object_state",[]):
            mapping = scene_draft_map if row["object_type"] == "scene" else chapter_draft_map
            old_accepted = row.get("accepted_draft_uid")
            if old_accepted is not None and old_accepted not in mapping:
                raise StorageError("fork snapshot has unresolved accepted draft pointer")
            self._insert_copied_row("writing_object_state",row,{
                "branch_uid":child_uid,"accepted_draft_uid":mapping.get(old_accepted)})

    def _verify_materialized_snapshot(self, child_uid, snapshot):
        expected = snapshot["tables"]
        for table in ("entities","events","ledger","init_cards","summaries","scene_state",
                      "writing_object_state","writing_scene_notes","writing_scene_beats","writing_scene_drafts","writing_chapter_drafts","writing_audit",
                      "writing_freeform_state","writing_freeform_drafts","writing_freeform_audit"):
            count = self.db.query("SELECT COUNT(*) AS n FROM %s WHERE branch_uid=?" % table,(child_uid,))[0]["n"]
            if count != len(expected.get(table,[])):
                raise StorageError("fork materialization row-count mismatch: "+table)
        count = self.db.query(
            "SELECT COUNT(*) AS n FROM record_deps d "
            "JOIN ledger p ON p.record_uid=d.parent_record_uid "
            "JOIN ledger q ON q.record_uid=d.child_record_uid "
            "WHERE p.branch_uid=? AND q.branch_uid=?",(child_uid,child_uid))[0]["n"]
        if count != len(expected.get("record_deps",[])):
            raise StorageError("fork materialization row-count mismatch: record_deps")
        dangling = self.db.query("SELECT COUNT(*) AS n FROM ledger l LEFT JOIN events e ON e.event_uid=l.ref_event_uid "
                                 "WHERE l.branch_uid=? AND l.ref_event_uid IS NOT NULL AND (e.event_uid IS NULL OR e.branch_uid<>?)",
                                 (child_uid,child_uid))[0]["n"]
        if dangling:
            raise StorageError("fork materialization contains cross-branch Event references")
        dangling = self.db.query("SELECT COUNT(*) AS n FROM ledger l LEFT JOIN entities e ON e.entity_uid=l.entity_uid "
                                 "WHERE l.branch_uid=? AND l.entity_uid IS NOT NULL AND (e.entity_uid IS NULL OR e.branch_uid<>?)",
                                 (child_uid,child_uid))[0]["n"]
        if dangling:
            raise StorageError("fork materialization contains cross-branch Entity references")
        dangling = self.db.query(
            "SELECT COUNT(*) AS n FROM writing_object_state s "
            "LEFT JOIN writing_scene_drafts d ON s.object_type='scene' AND d.branch_uid=s.branch_uid "
            "AND d.scene_uid=s.object_uid AND d.draft_uid=s.accepted_draft_uid "
            "LEFT JOIN writing_chapter_drafts c ON s.object_type='chapter' AND c.branch_uid=s.branch_uid "
            "AND c.chapter_uid=s.object_uid AND c.draft_uid=s.accepted_draft_uid "
            "WHERE s.branch_uid=? AND s.accepted_draft_uid IS NOT NULL "
            "AND ((s.object_type='scene' AND d.draft_uid IS NULL) OR (s.object_type='chapter' AND c.draft_uid IS NULL))",
            (child_uid,))[0]["n"]
        if dangling:
            raise StorageError("fork materialization contains dangling accepted draft pointers")
        dangling = self.db.query(
            "SELECT COUNT(*) AS n FROM writing_freeform_state s "
            "LEFT JOIN writing_freeform_drafts d ON d.branch_uid=s.branch_uid "
            "AND d.document_uid=s.document_uid AND d.draft_uid=s.accepted_draft_uid "
            "WHERE s.branch_uid=? AND s.accepted_draft_uid IS NOT NULL AND d.draft_uid IS NULL",
            (child_uid,))[0]["n"]
        if dangling:
            raise StorageError("fork materialization contains dangling freeform accepted pointers")


    # ---------- Writing Draft / Acceptance Manager ----------

    def list_branches(self):
        """Return branch metadata for local authoring clients; never expose internal DB objects."""
        return [dict(row) for row in self.db.query(
            "SELECT branch_uid,story_uid,chat_uid,parent_branch_uid,created_at,state_version "
            "FROM branches ORDER BY created_at DESC,branch_uid")]
