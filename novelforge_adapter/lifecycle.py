"""LifecycleMixin: extracted Adapter subsystem; behavior-preserving modularization."""
from .common import *

class LifecycleMixin:
    def on_swipe(self, message_uid, active_swipe_uid):
        """Switch only projections owned by the message's branch."""
        active_swipe_uid = active_swipe_uid if active_swipe_uid is not None else "__default__"
        msg = self.db.query("SELECT branch_uid FROM messages WHERE message_uid=?",(message_uid,))
        if not msg:
            return
        branch_uid = msg[0]["branch_uid"]
        self.db.begin()
        try:
            affected = self.db.exec(
                "UPDATE messages SET current_swipe_uid=?,content_hash=COALESCE((SELECT content_hash FROM message_revisions "
                "WHERE message_uid=? AND branch_uid=? AND swipe_uid=? AND revision=messages.current_revision),content_hash) "
                "WHERE message_uid=? AND branch_uid=? AND current_swipe_uid IS NOT ?",
                (active_swipe_uid,message_uid,branch_uid,active_swipe_uid,message_uid,branch_uid,active_swipe_uid)).rowcount
            for table, source_col in (("events","source_message_uid"),("ledger","source_message_uid"),
                                      ("init_cards","source_message_uid"),("summaries","source_message_uid")):
                cur = self.db.exec(
                    "UPDATE %s SET lifecycle_state=CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END "
                    "WHERE %s=? AND branch_uid=? AND lifecycle_state IN ('active','inactive') "
                    "AND lifecycle_state != CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END" % (table,source_col),
                    (active_swipe_uid,message_uid,branch_uid,active_swipe_uid))
                affected += cur.rowcount
            cur = self.db.exec(
                "UPDATE scene_state SET lifecycle_state=CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END "
                "WHERE message_uid=? AND branch_uid=? AND lifecycle_state IN ('active','inactive') "
                "AND lifecycle_state != CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END",
                (active_swipe_uid,message_uid,branch_uid,active_swipe_uid))
            affected += cur.rowcount
            cur = self.db.exec(
                "UPDATE message_revisions SET lifecycle_state=CASE WHEN swipe_uid=? THEN 'active' ELSE 'inactive' END "
                "WHERE message_uid=? AND branch_uid=? AND lifecycle_state IN ('active','inactive') "
                "AND lifecycle_state != CASE WHEN swipe_uid=? THEN 'active' ELSE 'inactive' END",
                (active_swipe_uid,message_uid,branch_uid,active_swipe_uid))
            affected += cur.rowcount
            if affected:
                self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=?",(branch_uid,))
            self.db.commit()
        except Exception:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise

    def on_swipe_delete(self, message_uid, deleted_swipe_uid, active_swipe_uid):
        """Tombstone one deleted swipe and activate only the surviving selected swipe."""
        if not deleted_swipe_uid or not active_swipe_uid:
            raise StorageError("deleted and active swipe UIDs are required")
        msg = self.db.query("SELECT branch_uid,current_revision FROM messages WHERE message_uid=?",
                            (message_uid,))
        if not msg:
            return
        branch_uid,current_revision = msg[0]["branch_uid"],msg[0]["current_revision"]
        self.db.begin()
        try:
            affected = self.db.exec(
                "UPDATE messages SET current_swipe_uid=?,content_hash=COALESCE((SELECT content_hash FROM message_revisions "
                "WHERE message_uid=? AND branch_uid=? AND swipe_uid=? AND revision=?) ,content_hash) "
                "WHERE message_uid=? AND branch_uid=? AND current_swipe_uid IS NOT ?",
                (active_swipe_uid,message_uid,branch_uid,active_swipe_uid,current_revision,
                 message_uid,branch_uid,active_swipe_uid)).rowcount
            for table, source_col in (("events","source_message_uid"),("ledger","source_message_uid"),
                                      ("init_cards","source_message_uid"),("summaries","source_message_uid")):
                affected += self.db.exec(
                    "UPDATE %s SET lifecycle_state='tombstoned' WHERE %s=? AND branch_uid=? "
                    "AND source_swipe_uid=? AND lifecycle_state IN ('active','inactive')" % (table,source_col),
                    (message_uid,branch_uid,deleted_swipe_uid)).rowcount
                affected += self.db.exec(
                    "UPDATE %s SET lifecycle_state=CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END "
                    "WHERE %s=? AND branch_uid=? AND source_swipe_uid<>? "
                    "AND lifecycle_state IN ('active','inactive') "
                    "AND lifecycle_state<>CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END" %
                    (table,source_col),
                    (active_swipe_uid,message_uid,branch_uid,deleted_swipe_uid,active_swipe_uid)).rowcount
            affected += self.db.exec(
                "UPDATE scene_state SET lifecycle_state='tombstoned' WHERE message_uid=? AND branch_uid=? "
                "AND source_swipe_uid=? AND lifecycle_state IN ('active','inactive')",
                (message_uid,branch_uid,deleted_swipe_uid)).rowcount
            affected += self.db.exec(
                "UPDATE scene_state SET lifecycle_state=CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END "
                "WHERE message_uid=? AND branch_uid=? AND source_swipe_uid<>? "
                "AND lifecycle_state IN ('active','inactive') "
                "AND lifecycle_state<>CASE WHEN source_swipe_uid=? THEN 'active' ELSE 'inactive' END",
                (active_swipe_uid,message_uid,branch_uid,deleted_swipe_uid,active_swipe_uid)).rowcount
            affected += self.db.exec(
                "UPDATE message_revisions SET lifecycle_state='tombstoned' WHERE message_uid=? AND branch_uid=? "
                "AND swipe_uid=? AND lifecycle_state IN ('active','inactive')",
                (message_uid,branch_uid,deleted_swipe_uid)).rowcount
            affected += self.db.exec(
                "UPDATE message_revisions SET lifecycle_state=CASE WHEN swipe_uid=? THEN 'active' ELSE 'inactive' END "
                "WHERE message_uid=? AND branch_uid=? AND swipe_uid<>? "
                "AND lifecycle_state IN ('active','inactive') "
                "AND lifecycle_state<>CASE WHEN swipe_uid=? THEN 'active' ELSE 'inactive' END",
                (active_swipe_uid,message_uid,branch_uid,deleted_swipe_uid,active_swipe_uid)).rowcount
            affected += self.db.exec(
                "UPDATE ledger SET lifecycle_state='invalidated' WHERE branch_uid=? "
                "AND lifecycle_state IN ('active','inactive') AND record_uid IN "
                "(SELECT child_record_uid FROM record_deps WHERE parent_record_uid IN "
                "(SELECT record_uid FROM ledger WHERE branch_uid=? AND source_message_uid=? "
                "AND source_swipe_uid=? AND lifecycle_state='tombstoned'))",
                (branch_uid,branch_uid,message_uid,deleted_swipe_uid)).rowcount
            if affected:
                self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=?",
                             (branch_uid,))
            self.db.commit()
        except Exception:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise

    def on_delete(self, message_uid):
        """Tombstone only projections owned by the deleted message's branch."""
        msg = self.db.query("SELECT branch_uid FROM messages WHERE message_uid=?",(message_uid,))
        if not msg:
            return
        branch_uid = msg[0]["branch_uid"]
        self.db.begin()
        try:
            affected = self.db.exec("UPDATE messages SET current_swipe_uid=NULL,content_hash=NULL "
                                    "WHERE message_uid=? AND branch_uid=? AND current_swipe_uid IS NOT NULL",
                                    (message_uid,branch_uid)).rowcount
            for table, source_col in (("events","source_message_uid"),("ledger","source_message_uid"),
                                      ("init_cards","source_message_uid"),("summaries","source_message_uid")):
                cur = self.db.exec(
                    "UPDATE %s SET lifecycle_state='tombstoned' WHERE %s=? AND branch_uid=? "
                    "AND lifecycle_state IN ('active','inactive')" % (table,source_col),(message_uid,branch_uid))
                affected += cur.rowcount
            cur = self.db.exec("UPDATE scene_state SET lifecycle_state='tombstoned' WHERE message_uid=? AND branch_uid=? "
                               "AND lifecycle_state IN ('active','inactive')",(message_uid,branch_uid))
            affected += cur.rowcount
            cur = self.db.exec("UPDATE message_revisions SET lifecycle_state='tombstoned' WHERE message_uid=? AND branch_uid=? "
                               "AND lifecycle_state IN ('active','inactive')",(message_uid,branch_uid))
            affected += cur.rowcount
            self.db.exec("UPDATE ledger SET lifecycle_state='invalidated' WHERE branch_uid=? "
                         "AND lifecycle_state IN ('active','inactive') AND record_uid IN "
                         "(SELECT child_record_uid FROM record_deps WHERE parent_record_uid IN "
                         "(SELECT record_uid FROM ledger WHERE branch_uid=? AND source_message_uid=? "
                         "AND lifecycle_state='tombstoned'))",(branch_uid,branch_uid,message_uid))
            if affected:
                self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=?",(branch_uid,))
            self.db.commit()
        except Exception:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise

    def on_edit(self, message_uid, new_revision):
        """Invalidate old projections only inside the owning branch."""
        if not isinstance(new_revision,int) or new_revision < 1:
            raise StorageError("new_revision must be a positive integer")
        msg = self.db.query("SELECT branch_uid,current_revision FROM messages WHERE message_uid=?",(message_uid,))
        if not msg:
            return
        branch_uid,current_revision = msg[0]["branch_uid"],msg[0]["current_revision"]
        if new_revision < current_revision:
            raise VersionConflict("cannot move message revision backwards")
        if new_revision == current_revision:
            return
        self.db.begin()
        try:
            self.db.exec("UPDATE ledger SET lifecycle_state='invalidated' WHERE source_message_uid=? AND branch_uid=? "
                         "AND (source_revision IS NULL OR source_revision < ?) "
                         "AND lifecycle_state IN ('active','inactive')",(message_uid,branch_uid,new_revision))
            for table in ("events","init_cards","summaries"):
                self.db.exec("UPDATE %s SET lifecycle_state='invalidated' WHERE source_message_uid=? AND branch_uid=? "
                             "AND (source_revision IS NULL OR source_revision < ?) "
                             "AND lifecycle_state IN ('active','inactive')" % table,(message_uid,branch_uid,new_revision))
            self.db.exec("UPDATE scene_state SET lifecycle_state='invalidated' WHERE message_uid=? AND branch_uid=? "
                         "AND (source_revision IS NULL OR source_revision < ?) "
                         "AND lifecycle_state IN ('active','inactive')",(message_uid,branch_uid,new_revision))
            self.db.exec("UPDATE message_revisions SET lifecycle_state='invalidated' WHERE message_uid=? AND branch_uid=? "
                         "AND revision < ? AND lifecycle_state IN ('active','inactive')",
                         (message_uid,branch_uid,new_revision))
            self.db.exec("UPDATE messages SET current_revision=?,current_swipe_uid=NULL,content_hash=NULL "
                         "WHERE message_uid=? AND branch_uid=?",(new_revision,message_uid,branch_uid))
            self.db.exec("UPDATE branches SET state_version=state_version+1 WHERE branch_uid=?",(branch_uid,))
            self.db.commit()
        except Exception:
            try: self.db.rollback()
            except sqlite3.Error: pass
            raise

    # ---------- INIT / SUMMARY persistence ----------
    def save_inits(self, branch_uid, inits, source=None):
        source = source or {}
        for card in inits:
            entity_id = card["fields"].get("id") or card["fields"].get("identity") or "anon"
            h = sha256(card["fields"])
            self.db.exec(
                "INSERT INTO init_cards (card_uid, branch_uid, card_type, entity_id, content_hash, payload, "
                "source_message_uid, source_swipe_uid, source_revision, source_state_version) "
                "VALUES (?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(branch_uid, card_type, entity_id) DO UPDATE SET "
                "content_hash=excluded.content_hash, payload=excluded.payload, lifecycle_state='active', "
                "source_message_uid=excluded.source_message_uid, source_swipe_uid=excluded.source_swipe_uid, "
                "source_revision=excluded.source_revision, source_state_version=excluded.source_state_version",
                ("card-" + uuid.uuid4().hex[:12], branch_uid, card["card_type"], entity_id, h,
                 json.dumps(card["fields"], ensure_ascii=False), source.get("message_uid"),
                 source.get("swipe_uid"), source.get("revision"), source.get("state_version")))

    def save_summaries(self, branch_uid, summaries, source=None):
        source = source or {}
        for s in summaries:
            span_start = s.get("span_start")
            span_end = s.get("span_end")
            content = json.dumps(s, ensure_ascii=False)
            h = sha256(s)
            self.db.exec(
                "INSERT INTO summaries (summary_uid, branch_uid, kind, span_start, span_end, last_event_id, content, "
                "source_message_uid, source_swipe_uid, source_revision, source_state_version, content_hash) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(branch_uid, kind, span_start, span_end) DO UPDATE SET "
                "last_event_id=excluded.last_event_id, content=excluded.content, lifecycle_state='active', "
                "source_message_uid=excluded.source_message_uid, source_swipe_uid=excluded.source_swipe_uid, "
                "source_revision=excluded.source_revision, source_state_version=excluded.source_state_version, "
                "content_hash=excluded.content_hash",
                 ("sum-" + uuid.uuid4().hex[:12], branch_uid, s["kind"], span_start, span_end,
                  s["last_event_id"], content, source.get("message_uid"), source.get("swipe_uid"),
                  source.get("revision"), source.get("state_version"), h))

    def save_scenes(self, branch_uid, scenes, source=None):
        source = source or {}
        for sc in scenes:
            content = json.dumps(sc, ensure_ascii=False)
            h = sha256(sc)
            self.db.exec(
                "INSERT INTO scene_state (scene_uid, branch_uid, message_uid, region, location, "
                "when_day, weather, present, goal, unfinished, intents, hooks, payload, "
                "updated_at, lifecycle_state, source_swipe_uid, source_revision, source_state_version, content_hash) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'active',?,?,?,?) "
                "ON CONFLICT(branch_uid) DO UPDATE SET "
                "message_uid=excluded.message_uid, region=excluded.region, location=excluded.location, "
                "when_day=excluded.when_day, weather=excluded.weather, present=excluded.present, goal=excluded.goal, "
                "unfinished=excluded.unfinished, intents=excluded.intents, hooks=excluded.hooks, "
                "payload=excluded.payload, updated_at=excluded.updated_at, lifecycle_state='active', "
                "source_swipe_uid=excluded.source_swipe_uid, source_revision=excluded.source_revision, "
                "source_state_version=excluded.source_state_version, content_hash=excluded.content_hash",
                ("scn-" + uuid.uuid4().hex[:12], branch_uid, source.get("message_uid"), sc["region"], sc["location"],
                 sc["when"], sc.get("weather",""), sc.get("present",""), sc["goal"],
                 sc.get("unfinished",""), sc.get("intents",""), sc.get("hooks",""),
                 content, now_ts(), source.get("swipe_uid"), source.get("revision"),
                 source.get("state_version"), h))

