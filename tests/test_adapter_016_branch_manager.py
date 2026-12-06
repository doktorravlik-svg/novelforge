"""P1 Branch Manager tests: immutable fork snapshots and branch isolation."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter import Adapter, StorageError, sha256

REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [],
    "fields": {"item.owner": "mutable", "secret.known_by": "mutable"},
}


def make_adapter():
    handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    handle.close()
    adapter = Adapter(handle.name, REGISTRY)
    adapter.ensure_branch("parent", "story-1", "chat-parent")
    return adapter, handle.name


def cleanup(adapter, path):
    try:
        adapter.close()
    finally:
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(path + suffix)
            except OSError:
                pass


def seed_parent(adapter):
    db = adapter.db
    db.exec("UPDATE branches SET state_version=9 WHERE branch_uid='parent'")
    db.exec("INSERT INTO messages(message_uid,branch_uid,current_revision,current_swipe_uid,content_hash) "
            "VALUES('msg-parent','parent',1,'swipe-a','msg-hash')")
    db.exec("INSERT INTO message_revisions(message_uid,branch_uid,swipe_uid,revision,source_state_version,"
            "content_hash,parsed_payload,lifecycle_state,created_at) "
            "VALUES('msg-parent','parent','swipe-a',1,9,'rev-hash','{}','active',1)")
    db.exec("INSERT INTO entities(entity_uid,branch_uid,entity_type,normalized_name) "
            "VALUES('entity-parent','parent','item','silver key')")
    db.exec("INSERT INTO events(event_uid,branch_uid,seq,when_day,when_clock,actors,action,outcome,consequence,"
            "priority,offscreen,channel,source_message_uid,source_swipe_uid,source_revision,source_state_version,"
            "content_hash,lifecycle_state) VALUES('event-parent','parent',7,1,'10:00','[chr_a]','finds key',"
            "'key found','opens vault','P1',0,'visible','msg-parent','swipe-a',1,9,'event-hash','active')")
    common = ("parent","entity-parent","item.owner","mutable","event-parent","confirmed","msg-parent",
              "swipe-a",1,9)
    db.exec("INSERT INTO ledger(record_uid,branch_uid,entity_uid,idempotency_key,rec_type,field_path,scope,"
            "ref_event_uid,was_value,now_value,cause,certainty,assertion_status,lifecycle_state,source_message_uid,"
            "source_swipe_uid,source_revision,source_state_version,content_hash) "
            "VALUES('record-parent-a',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("parent","entity-parent","parent|record-a","item","item.owner","mutable","event-parent","unknown","owned",
             "found in room","confirmed","active","active","msg-parent","swipe-a",1,9,"ledger-a"))
    db.exec("INSERT INTO ledger(record_uid,branch_uid,entity_uid,idempotency_key,rec_type,field_path,scope,"
            "ref_event_uid,was_value,now_value,cause,certainty,assertion_status,lifecycle_state,source_message_uid,"
            "source_swipe_uid,source_revision,source_state_version,content_hash) "
            "VALUES('record-parent-b',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("parent","entity-parent","parent|record-b","item","item.owner","mutable","event-parent","unknown",
             "guarded","guarded","confirmed","active","active","msg-parent","swipe-a",1,9,"ledger-b"))
    db.exec("INSERT INTO record_deps(parent_record_uid,child_record_uid) VALUES('record-parent-a','record-parent-b')")
    db.exec("INSERT INTO ledger(record_uid,branch_uid,entity_uid,idempotency_key,rec_type,field_path,scope,"
            "ref_event_uid,was_value,now_value,cause,certainty,assertion_status,lifecycle_state,known_by,"
            "source_message_uid,source_swipe_uid,source_revision,source_state_version,content_hash) "
            "VALUES('record-parent-secret','parent','entity-parent','parent|record-secret','secret',"
            "'secret.known_by','mutable','event-parent','','vault code','confided to chr_a','confirmed',"
            "'active','active','[chr_a]','msg-parent','swipe-a',1,9,'ledger-secret')")
    db.exec("INSERT INTO init_cards(card_uid,branch_uid,card_type,entity_id,content_hash,payload,lifecycle_state,"
            "source_message_uid,source_swipe_uid,source_revision,source_state_version) "
            "VALUES('card-parent','parent','character','chr_a','card-hash','{}','active','msg-parent','swipe-a',1,9)")
    db.exec("INSERT INTO summaries(summary_uid,branch_uid,kind,span_start,span_end,last_event_id,content,lifecycle_state,"
            "source_message_uid,source_swipe_uid,source_revision,source_state_version,content_hash) "
            "VALUES('summary-parent','parent','chapter',1,1,7,'Chapter 1','active','msg-parent','swipe-a',1,9,'summary-hash')")
    db.exec("INSERT INTO scene_state(scene_uid,branch_uid,message_uid,region,location,when_day,weather,present,goal,"
            "unfinished,intents,hooks,payload,updated_at,lifecycle_state,source_swipe_uid,source_revision,"
            "source_state_version,content_hash) "
            "VALUES('scene-parent','parent','msg-parent','north','vault','Day 1','','[chr_a]','open vault',"
            "'[]','[]','[]','{}',1,'active','swipe-a',1,9,'scene-hash')")


def test_fork_snapshot_materializes_independent_rows():
    adapter, path = make_adapter()
    try:
        seed_parent(adapter)
        adapter.ensure_branch("child", "story-1", "chat-child", parent="parent")
        snap = adapter.get_branch_snapshot("child")
        assert snap is not None
        assert snap["parent_branch_uid"] == "parent"
        assert snap["parent_state_version"] == 9
        payload = __import__("json").loads(snap["payload"])
        assert snap["content_hash"] == sha256(payload)

        for table, expected in (("entities",1),("events",1),("ledger",3),("init_cards",1),
                                ("summaries",1),("scene_state",1)):
            count = adapter.db.query("SELECT COUNT(*) AS n FROM %s WHERE branch_uid='child'" % table)[0]["n"]
            assert count == expected, (table,count)

        child_event = adapter.db.query("SELECT event_uid FROM events WHERE branch_uid='child'")[0]["event_uid"]
        child_entity = adapter.db.query("SELECT entity_uid FROM entities WHERE branch_uid='child'")[0]["entity_uid"]
        child_records = adapter.db.query("SELECT record_uid,ref_event_uid,entity_uid,idempotency_key "
                                          "FROM ledger WHERE branch_uid='child'")
        assert child_event != "event-parent"
        assert child_entity != "entity-parent"
        assert all(row["ref_event_uid"] == child_event for row in child_records)
        assert all(row["entity_uid"] == child_entity for row in child_records)
        assert all(row["record_uid"] != "record-parent-a" for row in child_records)
        assert all(row["idempotency_key"].startswith("child|") for row in child_records)
        dep_count = adapter.db.query(
            "SELECT COUNT(*) AS n FROM record_deps d JOIN ledger p ON p.record_uid=d.parent_record_uid "
            "WHERE p.branch_uid='child'")[0]["n"]
        assert dep_count == 1
        context = adapter.build_context("child","chr_a",["chr_a"],budget=5000)
        assert context["layers"].get("L1") == 1
        assert context["layers"].get("L2") == 1
        assert context["layers"].get("L3",0) >= 2
        assert context["layers"].get("L4") == 1
        assert context["layers"].get("L5") == 1
        adapter.ensure_branch("child", "story-1", "chat-child", parent="parent")
        assert adapter.get_branch_snapshot("child")["content_hash"] == snap["content_hash"]
    finally:
        cleanup(adapter,path)


def test_parent_lifecycle_does_not_mutate_child_snapshot():
    adapter, path = make_adapter()
    try:
        seed_parent(adapter)
        adapter.ensure_branch("child", "story-1", "chat-child", parent="parent")
        adapter.on_swipe("msg-parent","swipe-b")
        child_state = adapter.db.query("SELECT lifecycle_state FROM events WHERE branch_uid='child'")[0]["lifecycle_state"]
        parent_state = adapter.db.query("SELECT lifecycle_state FROM events WHERE branch_uid='parent'")[0]["lifecycle_state"]
        assert child_state == "active" and parent_state == "inactive"

        adapter.on_delete("msg-parent")
        child_state = adapter.db.query("SELECT lifecycle_state FROM events WHERE branch_uid='child'")[0]["lifecycle_state"]
        parent_state = adapter.db.query("SELECT lifecycle_state FROM events WHERE branch_uid='parent'")[0]["lifecycle_state"]
        assert child_state == "active" and parent_state == "tombstoned"

        adapter.on_edit("msg-parent",2)
        child_state = adapter.db.query("SELECT lifecycle_state FROM events WHERE branch_uid='child'")[0]["lifecycle_state"]
        parent_state = adapter.db.query("SELECT lifecycle_state FROM events WHERE branch_uid='parent'")[0]["lifecycle_state"]
        assert child_state == "active" and parent_state == "tombstoned"
        assert adapter.get_branch_snapshot("child")["parent_state_version"] == 9
    finally:
        cleanup(adapter,path)


def test_child_writes_and_nested_fork_are_isolated():
    adapter, path = make_adapter()
    try:
        seed_parent(adapter)
        adapter.ensure_branch("child", "story-1", "chat-child", parent="parent")
        adapter.ingest_events("parent",[{
            "seq":8,"when":"Day 1, 10:30","actors":["chr_a"],
            "action":"parent-only change","outcome":"parent timeline advances","consequence":"none","priority":"P2",
            "offscreen":False,"channel":"visible"
        }],"msg-parent-later","swipe-parent-later",1,9)
        assert adapter.db.query("SELECT COUNT(*) AS n FROM events WHERE branch_uid='child'")[0]["n"] == 1
        adapter.ingest_events("child",[{
            "seq":8,"when":"Day 1, 11:00","actors":["chr_a"],
            "action":"uses key","outcome":"vault opens","consequence":"alarm sounds","priority":"P1",
            "offscreen":False,"channel":"visible"
        }],"msg-child","swipe-child",1,0)
        assert adapter.db.query("SELECT COUNT(*) AS n FROM events WHERE branch_uid='parent'")[0]["n"] == 2
        assert adapter.db.query("SELECT COUNT(*) AS n FROM events WHERE branch_uid='child'")[0]["n"] == 2
        adapter.ensure_branch("grandchild","story-1","chat-grandchild",parent="child")
        assert adapter.db.query("SELECT COUNT(*) AS n FROM events WHERE branch_uid='grandchild'")[0]["n"] == 2
        assert adapter.db.query("SELECT COUNT(*) AS n FROM ledger WHERE branch_uid='grandchild'")[0]["n"] == 3
        assert adapter.get_branch_snapshot("grandchild")["parent_branch_uid"] == "child"
    finally:
        cleanup(adapter,path)


def test_invalid_parent_legacy_branch_and_atomic_rollback():
    adapter, path = make_adapter()
    try:
        seed_parent(adapter)
        failed = False
        try:
            adapter.ensure_branch("wrong-story","story-2","chat",parent="parent")
        except StorageError:
            failed = True
        assert failed

        adapter.db.exec("INSERT INTO branches(branch_uid,story_uid,chat_uid,parent_branch_uid,created_at,state_version) "
                        "VALUES('legacy-child','story-1','chat','parent',1,0)")
        failed = False
        try:
            adapter.ensure_branch("legacy-child","story-1","chat",parent="parent")
        except StorageError:
            failed = True
        assert failed

        original = adapter._materialize_branch_snapshot
        adapter._materialize_branch_snapshot = lambda *_: (_ for _ in ()).throw(RuntimeError("injected failure"))
        failed = False
        try:
            adapter.ensure_branch("rollback-child","story-1","chat",parent="parent")
        except RuntimeError:
            failed = True
        finally:
            adapter._materialize_branch_snapshot = original
        assert failed
        assert adapter.db.query("SELECT 1 FROM branches WHERE branch_uid='rollback-child'") == []
        assert adapter.db.query("SELECT 1 FROM branch_snapshots WHERE child_branch_uid='rollback-child'") == []
    finally:
        cleanup(adapter,path)


def test_snapshot_is_immutable():
    adapter, path = make_adapter()
    try:
        seed_parent(adapter)
        adapter.ensure_branch("child","story-1","chat-child",parent="parent")
        failed = False
        try:
            adapter.db.exec("UPDATE branch_snapshots SET parent_state_version=99 WHERE child_branch_uid='child'")
        except Exception:
            failed = True
        assert failed
        failed = False
        try:
            adapter.db.exec("DELETE FROM branch_snapshots WHERE child_branch_uid='child'")
        except Exception:
            failed = True
        assert failed
    finally:
        cleanup(adapter,path)


if __name__ == "__main__":
    test_fork_snapshot_materializes_independent_rows()
    test_parent_lifecycle_does_not_mutate_child_snapshot()
    test_child_writes_and_nested_fork_are_isolated()
    test_invalid_parent_legacy_branch_and_atomic_rollback()
    test_snapshot_is_immutable()
    print("All Adapter 0.1.6 Branch Manager tests passed.")

load_tests = __import__("helpers").make_load_tests()