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


    # ---------- Cherry-pick between branches (Phase 6 slice 14, p. 307) ----------
    #
    # Fail-closed by the fork pattern above: a cherry-pick moves explicit
    # rows in ONE transaction, verifies both branches' state_version
    # (source read-only: unchanged; target: +1 exactly), remaps every
    # branch-local UID, and refuses — never partially writes — whenever a
    # dependency cannot be resolved in the target (the fork materializer
    # raises StorageError on unresolved references; same discipline here).
    # No public create/accept calls are reused because each opens its own
    # transaction; the inserts below are fork-style raw copies plus one
    # explicit version bump per affected branch.

    def _cp_check_versions(self, source_uid, target_uid, source_version, target_version):
        if source_uid == target_uid:
            raise StorageError("cherry-pick source and target branches must differ")
        rows = self.db.query(
            "SELECT branch_uid,story_uid,state_version FROM branches WHERE branch_uid IN (?,?)",
            (source_uid, target_uid))
        by_uid = {r["branch_uid"]: r for r in rows}
        if source_uid not in by_uid or target_uid not in by_uid:
            raise StorageError("cherry-pick branch not found")
        if by_uid[source_uid]["story_uid"] != by_uid[target_uid]["story_uid"]:
            raise StorageError("cherry-pick branches belong to different stories")
        if by_uid[source_uid]["state_version"] != source_version:
            raise VersionConflict("source branch state changed")
        if by_uid[target_uid]["state_version"] != target_version:
            raise VersionConflict("target branch state changed")

    def _cp_bump_target(self, target_uid, target_version):
        if self.db.exec(
                "UPDATE branches SET state_version=state_version+1 "
                "WHERE branch_uid=? AND state_version=?",
                (target_uid, target_version)).rowcount != 1:
            raise VersionConflict("target branch changed during cherry-pick")

    def _cp_require_reason(self, reason):
        if not isinstance(reason, str) or not reason.strip():
            raise StorageError("cherry-pick requires an audit reason")

    def _cp_insert(self, table, row, overrides):
        copied = dict(row)
        copied.update(overrides)
        columns = list(copied.keys())
        sql = "INSERT INTO %s (%s) VALUES (%s)" % (
            table, ",".join(columns), ",".join("?" for _ in columns))
        self.db.exec(sql, tuple(copied[column] for column in columns))

    def cherry_pick_ledger_record(self, source_uid, target_uid, record_uid,
                                  source_version, target_version, reason=""):
        """Move one active ledger record (with its dependency closure).

        The record plus every ``record_deps`` row touching it (both
        directions) move together; every dependency endpoint must itself
        be moved or already exist in the target, else the operation
        refuses fail-closed (``StorageError``) — no dangling FKs, no
        partial writes. ``entity_uid``/``ref_event_uid`` must resolve in
        the target branch; new ``record_uid``/``idempotency_key`` are
        remapped like fork materialization. Canon semantics are untouched:
        this copies an already-approved ledger row, it does not apply a
        Canon Proposal.
        """
        self._cp_require_reason(reason)
        self.db.begin()
        try:
            self._cp_check_versions(source_uid, target_uid, source_version, target_version)
            rows = self.db.query(
                "SELECT * FROM ledger WHERE branch_uid=? AND record_uid=? "
                "AND lifecycle_state='active'", (source_uid, record_uid))
            if not rows:
                raise StorageError("active ledger record not found in source branch")
            record = dict(rows[0])
            deps = [dict(r) for r in self.db.query(
                "SELECT * FROM record_deps WHERE parent_record_uid=? OR child_record_uid=? "
                "ORDER BY parent_record_uid,child_record_uid", (record_uid, record_uid))]
            needed = {record_uid}
            for dep in deps:
                needed.add(dep["parent_record_uid"])
                needed.add(dep["child_record_uid"])
            record_map = {}
            for old_uid in sorted(needed):
                if old_uid == record_uid:
                    continue
                exists = self.db.query(
                    "SELECT 1 FROM ledger WHERE branch_uid=? AND record_uid=? "
                    "AND lifecycle_state='active'", (target_uid, old_uid))
                if not exists:
                    raise StorageError(
                        "ledger dependency %s is missing in the target branch" % old_uid)
                record_map[old_uid] = old_uid
            for ref_column, table, label in (
                    ("entity_uid", "entities", "Entity"),
                    ("ref_event_uid", "events", "Event")):
                ref = record.get(ref_column)
                if ref is not None:
                    found = self.db.query(
                        "SELECT 1 FROM %s WHERE branch_uid=? AND %s=? LIMIT 1"
                        % (table, "entity_uid" if table == "entities" else "event_uid"),
                        (target_uid, ref))
                    if not found:
                        raise StorageError(
                            "ledger %s reference %s is missing in the target branch" % (label, ref))
            new_uid = "rec-" + uuid.uuid4().hex[:16]
            record_map[record_uid] = new_uid
            old_key = str(record["idempotency_key"])
            new_key = (target_uid + old_key[len(source_uid):]
                       if old_key.startswith(source_uid + "|")
                       else target_uid + "|cherrypick|" + old_key)
            clash = self.db.query(
                "SELECT 1 FROM ledger WHERE branch_uid=? AND idempotency_key=? "
                "AND lifecycle_state='active'", (target_uid, new_key))
            if clash:
                raise StorageError("target branch already has this ledger key")
            self._cp_insert("ledger", record, {
                "record_uid": new_uid, "branch_uid": target_uid,
                "idempotency_key": new_key,
            })
            moved_deps = 0
            for dep in deps:
                parent = record_map.get(dep["parent_record_uid"])
                child = record_map.get(dep["child_record_uid"])
                if parent is None or child is None:
                    raise StorageError("ledger dependency cannot be resolved in the target branch")
                self._cp_insert("record_deps", dep, {
                    "parent_record_uid": parent, "child_record_uid": child})
                moved_deps += 1
            self._cp_bump_target(target_uid, target_version)
            result = {"record_uid": new_uid, "source_record_uid": record_uid,
                      "source_branch_uid": source_uid, "target_branch_uid": target_uid,
                      "dependencies_moved": moved_deps,
                      "idempotency_key": new_key}
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def cherry_pick_scene(self, source_uid, target_uid, scene_uid,
                          source_version, target_version, reason=""):
        """Move a whole scene chain (drafts, notes, beats, audit, state).

        Fail-closed like fork: if any source draft's parent is outside the
        copied chain, or the source accepted pointer/state cannot be
        resolved, the whole operation refuses with ``StorageError`` and
        nothing is written. Target drafts keep their version numbers
        offset above the target's current max; target notes/beats merge
        after existing order indexes. Source branch is never mutated.
        """
        self._cp_require_reason(reason)
        self.db.begin()
        try:
            self._cp_check_versions(source_uid, target_uid, source_version, target_version)
            if not self._writing_object_belongs(source_uid, "scene", scene_uid):
                raise StorageError("source scene does not belong to source branch story")
            if not self._writing_object_belongs(target_uid, "scene", scene_uid):
                raise StorageError("target scene does not belong to target branch story")
            drafts = [dict(r) for r in self.db.query(
                "SELECT * FROM writing_scene_drafts WHERE branch_uid=? AND scene_uid=? "
                "ORDER BY version_no", (source_uid, scene_uid))]
            if not drafts:
                raise StorageError("source scene has no drafts to cherry-pick")
            for draft in drafts:
                if hashlib.sha256(draft["content"].encode("utf-8")).hexdigest() != draft["content_hash"]:
                    raise StorageError("source draft content hash mismatch: %s" % draft["draft_uid"])
            source_ids = {d["draft_uid"] for d in drafts}
            for draft in drafts:
                parent = draft.get("parent_draft_uid")
                if parent is not None and parent not in source_ids:
                    raise StorageError("source draft parent is outside the scene chain")
            state_rows = self.db.query(
                "SELECT * FROM writing_object_state WHERE branch_uid=? AND object_type='scene' "
                "AND object_uid=?", (source_uid, scene_uid))
            source_state = dict(state_rows[0]) if state_rows else None
            accepted_uid = source_state.get("accepted_draft_uid") if source_state else None
            if accepted_uid is not None and accepted_uid not in source_ids:
                raise StorageError("source accepted pointer is outside the scene chain")
            notes = [dict(r) for r in self.db.query(
                "SELECT * FROM writing_scene_notes WHERE branch_uid=? AND scene_uid=? "
                "ORDER BY order_index,note_uid", (source_uid, scene_uid))]
            beats = [dict(r) for r in self.db.query(
                "SELECT * FROM writing_scene_beats WHERE branch_uid=? AND scene_uid=? "
                "ORDER BY beat_order,beat_uid", (source_uid, scene_uid))]
            base_version = self.db.query(
                "SELECT COALESCE(MAX(version_no),0) AS n FROM writing_scene_drafts "
                "WHERE branch_uid=? AND scene_uid=?", (target_uid, scene_uid))[0]["n"]
            draft_map = {}
            for index, draft in enumerate(drafts, 1):
                new_uid = "sdraft-" + uuid.uuid4().hex
                draft_map[draft["draft_uid"]] = new_uid
                self._cp_insert("writing_scene_drafts", draft, {
                    "draft_uid": new_uid, "branch_uid": target_uid,
                    "version_no": base_version + index,
                    "parent_draft_uid": draft_map.get(draft.get("parent_draft_uid")),
                })
            note_base = self.db.query(
                "SELECT COALESCE(MAX(order_index),-1)+1 AS n FROM writing_scene_notes "
                "WHERE branch_uid=? AND scene_uid=?", (target_uid, scene_uid))[0]["n"]
            for offset, note in enumerate(notes):
                self._cp_insert("writing_scene_notes", note, {
                    "note_uid": "wnote-" + uuid.uuid4().hex,
                    "branch_uid": target_uid, "order_index": note_base + offset})
            beat_base = self.db.query(
                "SELECT COALESCE(MAX(beat_order),-1)+1 AS n FROM writing_scene_beats "
                "WHERE branch_uid=? AND scene_uid=?", (target_uid, scene_uid))[0]["n"]
            for offset, beat in enumerate(beats):
                self._cp_insert("writing_scene_beats", beat, {
                    "beat_uid": "wbeat-" + uuid.uuid4().hex,
                    "branch_uid": target_uid, "beat_order": beat_base + offset})
            audit_rows = self.db.query(
                "SELECT * FROM writing_audit WHERE branch_uid=? AND object_type='scene' "
                "AND object_uid=? ORDER BY created_at,audit_uid", (source_uid, scene_uid))
            for row in audit_rows:
                copied = dict(row)
                old_draft = copied.get("draft_uid")
                if old_draft is not None and old_draft not in draft_map:
                    raise StorageError("source audit draft reference is outside the scene chain")
                self._cp_insert("writing_audit", copied, {
                    "audit_uid": "waudit-" + uuid.uuid4().hex,
                    "branch_uid": target_uid, "is_baseline": 1,
                    "draft_uid": draft_map.get(old_draft)})
            if source_state:
                new_state = dict(source_state)
                new_state.update({
                    "branch_uid": target_uid,
                    "accepted_draft_uid": draft_map.get(accepted_uid),
                })
                self.db.exec(
                    "DELETE FROM writing_object_state WHERE branch_uid=? "
                    "AND object_type='scene' AND object_uid=?", (target_uid, scene_uid))
                self._cp_insert("writing_object_state", new_state, {})
            self._writing_audit(target_uid, "scene", scene_uid,
                                draft_map.get(accepted_uid), "accepted",
                                after_hash=source_state.get("content_hash") if source_state else None,
                                reason="cherry-picked scene from %s: %s" % (source_uid, reason.strip()))
            # No explicit bump: object-state/notes/beats inserts already
            # advanced the target version via triggers (fork-style).
            result = {"scene_uid": scene_uid, "drafts": len(drafts),
                      "notes": len(notes), "beats": len(beats),
                      "source_branch_uid": source_uid, "target_branch_uid": target_uid,
                      "accepted_draft_uid": draft_map.get(accepted_uid)}
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def cherry_pick_accepted_draft(self, source_uid, target_uid, object_type,
                                   object_uid, draft_uid, source_version,
                                   target_version, reason=""):
        """Move one accepted draft's content into the target branch.

        The source draft must be the source object's current
        ``accepted_draft_uid`` pointer (fail-closed otherwise). In the
        target a NEW child Candidate is created (parent = target's current
        accepted draft, or ``None``) and accepted in the same transaction,
        so the target's append-only history/audit stay intact and the
        source branch is never mutated. ``source_type="manual"`` with a
        metadata marker keeps provenance honest (not ``generation``).
        """
        self._cp_require_reason(reason)
        if object_type not in ("scene", "chapter"):
            raise StorageError("object_type must be scene or chapter")
        table, key = self._draft_table(object_type)
        self.db.begin()
        try:
            self._cp_check_versions(source_uid, target_uid, source_version, target_version)
            if not self._writing_object_belongs(source_uid, object_type, object_uid):
                raise StorageError("source writing object does not belong to source branch story")
            if not self._writing_object_belongs(target_uid, object_type, object_uid):
                raise StorageError("target writing object does not belong to target branch story")
            rows = self.db.query(
                "SELECT * FROM %s WHERE branch_uid=? AND %s=? AND draft_uid=?" % (table, key),
                (source_uid, object_uid, draft_uid))
            if not rows:
                raise StorageError("source draft not found in source branch")
            source_draft = dict(rows[0])
            if hashlib.sha256(source_draft["content"].encode("utf-8")).hexdigest() != source_draft["content_hash"]:
                raise StorageError("source draft content hash mismatch")
            state = self.db.query(
                "SELECT accepted_draft_uid FROM writing_object_state WHERE branch_uid=? "
                "AND object_type=? AND object_uid=? AND lifecycle_state='active'",
                (source_uid, object_type, object_uid))
            if not state or state[0]["accepted_draft_uid"] != draft_uid:
                raise StorageError("only the currently accepted draft can be cherry-picked")
            if source_draft["status"] != "accepted":
                raise StorageError("source draft is not accepted")
            target_state = self.db.query(
                "SELECT accepted_draft_uid FROM writing_object_state WHERE branch_uid=? "
                "AND object_type=? AND object_uid=? AND lifecycle_state='active'",
                (target_uid, object_type, object_uid))
            target_parent = target_state[0]["accepted_draft_uid"] if target_state else None
            if target_parent:
                old = self.db.query(
                    "SELECT status FROM %s WHERE branch_uid=? AND draft_uid=?" % table,
                    (target_uid, target_parent))
                if not old or old[0]["status"] != "accepted":
                    raise StorageError("target accepted pointer is dangling")
            next_version = self.db.query(
                "SELECT COALESCE(MAX(version_no),0)+1 AS n FROM %s "
                "WHERE branch_uid=? AND %s=?" % (table, key),
                (target_uid, object_uid))[0]["n"]
            new_uid = ("sdraft-" if object_type == "scene" else "cdraft-") + uuid.uuid4().hex
            now = now_ts()
            metadata = json.dumps({
                "cherry_pick": {"source_branch_uid": source_uid,
                                 "source_draft_uid": draft_uid,
                                 "source_content_hash": source_draft["content_hash"]},
            }, ensure_ascii=False, sort_keys=True)
            self._cp_insert(table, source_draft, {
                "draft_uid": new_uid, "branch_uid": target_uid,
                "version_no": next_version, "status": "accepted",
                "source_type": "manual", "parent_draft_uid": target_parent,
                "reason": reason.strip(), "metadata": metadata,
                "created_at": now, "accepted_at": now,
            })
            # Switch the accepted pointer BEFORE archiving the old draft:
            # a trigger forbids archiving the currently accepted draft.
            if target_state:
                self.db.exec(
                    "UPDATE writing_object_state SET accepted_draft_uid=?,status='accepted',"
                    "content_hash=?,updated_at=? WHERE branch_uid=? AND object_type=? AND object_uid=?",
                    (new_uid, source_draft["content_hash"], now,
                     target_uid, object_type, object_uid))
            else:
                self.db.exec(
                    "INSERT INTO writing_object_state (branch_uid,object_type,object_uid,status,"
                    "outline_text,accepted_draft_uid,metadata,content_hash,lifecycle_state,updated_at) "
                    "VALUES (?,?,?,'accepted','',?,'{}',?,'active',?)",
                    (target_uid, object_type, object_uid, new_uid,
                     source_draft["content_hash"], now))
            if target_parent:
                self.db.exec("UPDATE %s SET status='archived' WHERE branch_uid=? AND draft_uid=?"
                             % table, (target_uid, target_parent))
            self._writing_audit(target_uid, object_type, object_uid, new_uid,
                                "accepted", before_hash=None,
                                after_hash=source_draft["content_hash"],
                                reason="cherry-picked from %s: %s" % (source_uid, reason.strip()))
            # No explicit _cp_bump_target here: the object-state write above
            # already advanced the target version via trigger (fork-style).
            result = {"draft_uid": new_uid, "version_no": next_version,
                      "source_branch_uid": source_uid, "source_draft_uid": draft_uid,
                      "target_branch_uid": target_uid, "object_type": object_type,
                      "object_uid": object_uid, "content_hash": source_draft["content_hash"]}
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    # ---------- Writing Draft / Acceptance Manager ----------

    def list_branches(self):
        """Return branch metadata for local authoring clients; never expose internal DB objects."""
        return [dict(row) for row in self.db.query(
            "SELECT branch_uid,story_uid,chat_uid,parent_branch_uid,created_at,state_version "
            "FROM branches ORDER BY created_at DESC,branch_uid")]
