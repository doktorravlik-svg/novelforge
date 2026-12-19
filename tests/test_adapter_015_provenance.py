"""P0-B tests: source revision identity and structured-layer read-back."""
import os
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from novelforge_adapter import Adapter, parse_known

REGISTRY = {
    "default_scope_policy": "quarantine",
    "dynamic_path_rules": [],
    "fields": {"item.owner": "mutable", "secret.known_by": "mutable"},
}


def new_adapter():
    handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    handle.close()
    adapter = Adapter(handle.name, REGISTRY)
    adapter.ensure_branch("b1", "story", "chat")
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


def test_all_layers_have_source_identity():
    adapter, path = new_adapter()
    try:
        text = (
            "[EVENT|E1|Day 1, 10:00|chr_a|opens door|door opens|noise attracts guard|P1]\n"
            "[TRACKER_UPDATE]\n"
            "type: item\nid: key_1\nfield: owner\nscope: mutable\n"
            "ref: E1\nwas: chr_a\nnow: chr_b\ncause: key handed over\n"
            "when: Day 1, 10:00\ncertainty: confirmed\nstatus: active\n"
            "[/TRACKER_UPDATE]\n"
            "[INIT:CHARACTER]\nid: chr_a\nidentity: A\n[/INIT:CHARACTER]\n"
            "[SUMMARY:CHAPTER|1|E1-E1|1|door opens|key transferred|guard alerted|secret remains]\n"
            "[SCENE]\n"
            "Castle / Library / Day 1, 10:00 / rain\n"
            "present: chr_a, chr_b\n"
            "goal: find the ledger\n"
            "unfinished: inspect the cabinet\n"
            "intents: chr_b distrusts chr_a\n"
            "hooks: who locked the cabinet\n"
            "[/SCENE]"
        )
        result = adapter.orchestrate("b1", "m1", "swipe-a", 0, text)
        assert result["commit"] == "committed", result
        rev = adapter.db.query(
            "SELECT * FROM message_revisions WHERE message_uid='m1' AND swipe_uid='swipe-a' AND revision=1"
        )
        assert len(rev) == 1 and rev[0]["source_state_version"] == 0
        assert rev[0]["content_hash"]
        assert "events" in rev[0]["parsed_payload"]
        checks = [
            ("events", "source_message_uid", "m1"),
            ("ledger", "source_message_uid", "m1"),
            ("init_cards", "source_message_uid", "m1"),
            ("summaries", "source_message_uid", "m1"),
            ("scene_state", "message_uid", "m1"),
        ]
        for table, column, expected in checks:
            row = adapter.db.query("SELECT * FROM " + table + " WHERE " + column + "=?", (expected,))
            assert row, (table, column)
            assert row[0]["source_swipe_uid"] == "swipe-a", table
            assert row[0]["source_revision"] == 1, table
            assert row[0]["source_state_version"] == 0, table
        assert adapter.db.query("SELECT state_version FROM branches WHERE branch_uid='b1'")[0]["state_version"] == 1
    finally:
        cleanup(adapter, path)


def test_revision_two_does_not_overwrite_revision_one_ledger():
    adapter, path = new_adapter()
    try:
        adapter.ingest_events("b1", [{
            "seq": 1, "when": "Day 1, 10:00", "actors": "chr_a",
            "action": "owns key", "outcome": "key owned", "consequence": "door can open",
            "priority": "P1"
        }], "event-source")
        first = {
            "type": "item", "id": "key_1", "field": "owner", "scope": "mutable",
            "ref": "E1", "was": "none", "now": "chr_a", "cause": "found",
            "when": "Day 1, 10:00", "certainty": "confirmed", "status": "active"
        }
        assert adapter.commit("b1", [first], "m1", "swipe-a", 0, source_revision=1) == "committed"
        second = dict(first, now="chr_b", cause="handed over")
        assert adapter.commit("b1", [second], "m1", "swipe-a", 1, source_revision=2) == "committed"
        rows = adapter.db.query(
            "SELECT source_revision,source_state_version,now_value FROM ledger "
            "WHERE source_message_uid='m1' ORDER BY source_revision"
        )
        assert [(r["source_revision"], r["source_state_version"], r["now_value"]) for r in rows] == [
            (1, 0, "chr_a"), (2, 1, "chr_b")
        ]
    finally:
        cleanup(adapter, path)


def test_revision_identity_collision_is_rejected_atomically():
    adapter, path = new_adapter()
    try:
        first = "[SCENE]\nCastle / Hall / Day 1, 10:00 / clear\npresent: chr_a\ngoal: wait\n[/SCENE]"
        second = "[SCENE]\nCastle / Hall / Day 1, 10:00 / clear\npresent: chr_a\ngoal: flee\n[/SCENE]"
        first_result = adapter.orchestrate("b1", "m1", "swipe-a", 0, first)
        assert first_result["commit"] == "committed", first_result
        before = adapter.db.query("SELECT payload,source_revision FROM scene_state WHERE branch_uid='b1'")[0]
        raised = False
        try:
            adapter.orchestrate("b1", "m1", "swipe-a", 1, second, source_revision=1)
        except Exception:
            raised = True
        after = adapter.db.query("SELECT payload,source_revision FROM scene_state WHERE branch_uid='b1'")[0]
        assert raised
        assert tuple(before) == tuple(after)
        assert adapter.db.query("SELECT COUNT(*) c FROM message_revisions")[0]["c"] == 1
    finally:
        cleanup(adapter, path)



def test_swipe_edit_delete_lifecycle_across_all_layers():
    adapter, path = new_adapter()
    try:
        full = (
            "[EVENT|E1|Day 1, 10:00|chr_a|opens door|door opens|guard hears|P1]\n"
            "[TRACKER_UPDATE]\ntype: item\nid: key_1\nfield: owner\nscope: mutable\n"
            "ref: E1\nwas: none\nnow: chr_a\ncause: found\nwhen: Day 1, 10:00\n"
            "certainty: confirmed\nstatus: active\n[/TRACKER_UPDATE]\n"
            "[INIT:CHARACTER]\nid: chr_a\nidentity: A\n[/INIT:CHARACTER]\n"
            "[SUMMARY:CHAPTER|1|E1-E1|1|door|key|guard|secret]\n"
            "[SCENE]\nCastle / Hall / Day 1, 10:00 / clear\npresent: chr_a\ngoal: wait\n[/SCENE]"
        )
        assert adapter.orchestrate("b1", "m1", "swipe-a", 0, full)["commit"] == "committed"
        adapter.on_swipe("m1", "swipe-b")
        for table, col in (("events","source_message_uid"),("ledger","source_message_uid"),
                           ("init_cards","source_message_uid"),("summaries","source_message_uid"),
                           ("scene_state","message_uid")):
            states = adapter.db.query("SELECT lifecycle_state FROM " + table + " WHERE " + col + "='m1'")
            assert states and all(r["lifecycle_state"] == "inactive" for r in states), table
        assert adapter.db.query("SELECT lifecycle_state FROM message_revisions")[0]["lifecycle_state"] == "inactive"
        adapter.on_swipe("m1", "swipe-a")
        assert adapter.db.query("SELECT lifecycle_state FROM ledger WHERE source_message_uid='m1'")[0]["lifecycle_state"] == "active"

        adapter.on_edit("m1", 2)
        ledger = adapter.db.query("SELECT source_revision,lifecycle_state FROM ledger WHERE source_message_uid='m1'")[0]
        assert ledger["source_revision"] == 1 and ledger["lifecycle_state"] == "invalidated"
        assert adapter.db.query("SELECT current_revision,current_swipe_uid FROM messages WHERE message_uid='m1'")[0]["current_revision"] == 2
        assert adapter.db.query("SELECT lifecycle_state FROM message_revisions WHERE revision=1")[0]["lifecycle_state"] == "invalidated"

        next_text = "[SCENE]\nCastle / Hall / Day 1, 10:05 / clear\npresent: chr_a\ngoal: escape\n[/SCENE]"
        assert adapter.orchestrate("b1", "m1", "swipe-a", 4, next_text, source_revision=2)["commit"] == "committed"
        adapter.on_delete("m1")
        scene = adapter.db.query("SELECT source_revision,lifecycle_state FROM scene_state WHERE message_uid='m1'")[0]
        assert scene["source_revision"] == 2 and scene["lifecycle_state"] == "tombstoned"
        assert adapter.db.query("SELECT lifecycle_state FROM message_revisions WHERE revision=2")[0]["lifecycle_state"] == "tombstoned"
    finally:
        cleanup(adapter, path)



def test_swipe_delete_tombstones_only_removed_swipe():
    adapter, path = new_adapter()
    try:
        swipe_a = (
            "[EVENT|E1|Day 1, 10:00|chr_a|opens door|door opens|guard hears|P1]\n"
            "[TRACKER_UPDATE]\ntype: item\nid: key_1\nfield: owner\nscope: mutable\n"
            "ref: E1\nwas: none\nnow: chr_a\ncause: found\nwhen: Day 1, 10:00\n"
            "certainty: confirmed\nstatus: active\n[/TRACKER_UPDATE]"
        )
        swipe_b = (
            "[EVENT|E2|Day 1, 10:05|chr_a|closes door|door closes|guard leaves|P1]\n"
            "[TRACKER_UPDATE]\ntype: item\nid: key_1\nfield: owner\nscope: mutable\n"
            "ref: E2\nwas: none\nnow: chr_b\ncause: alternate outcome\nwhen: Day 1, 10:05\n"
            "certainty: confirmed\nstatus: active\n[/TRACKER_UPDATE]"
        )
        assert adapter.orchestrate("b1", "m1", "swipe-a", 0, swipe_a)["commit"] == "committed"
        assert adapter.orchestrate("b1", "m1", "swipe-b", 1, swipe_b)["commit"] == "committed"
        adapter.on_swipe_delete("m1", "swipe-a", "swipe-b")
        a = adapter.db.query(
            "SELECT lifecycle_state FROM events WHERE source_message_uid='m1' AND source_swipe_uid='swipe-a'")
        b = adapter.db.query(
            "SELECT lifecycle_state FROM events WHERE source_message_uid='m1' AND source_swipe_uid='swipe-b'")
        assert a and all(row["lifecycle_state"] == "tombstoned" for row in a)
        assert b and all(row["lifecycle_state"] == "active" for row in b)
        revisions = adapter.db.query(
            "SELECT swipe_uid,lifecycle_state FROM message_revisions WHERE message_uid='m1' ORDER BY swipe_uid")
        assert {row["swipe_uid"]: row["lifecycle_state"] for row in revisions} == {
            "swipe-a":"tombstoned", "swipe-b":"active"}
        assert adapter.db.query(
            "SELECT current_swipe_uid FROM messages WHERE message_uid='m1'")[0]["current_swipe_uid"] == "swipe-b"
    finally:
        cleanup(adapter, path)


def test_context_builder_restores_l1_to_l5_with_pov_filters():
    adapter, path = new_adapter()
    try:
        text = (
            "[EVENT|E1|Day 1, 10:00|chr_a|opens gate|gate opens|party enters|P1]\n"
            "[EVENT|E2|Day 1, 10:05|chr_x|moves unseen|unknown|unknown|P2|offscreen|channel:letter]\n"
            "[TRACKER_UPDATE]\n"
            "type: item\nid: key_1\nfield: owner\nscope: mutable\n"
            "ref: E1\nwas: none\nnow: chr_a\ncause: found\nwhen: Day 1, 10:00\n"
            "certainty: confirmed\nstatus: active\n---\n"
            "type: secret\nid: secret_visible\nfield: known_by\nscope: mutable\n"
            "ref: E1\nwas: nobody\nnow: chr_a\ncause: confession\nwhen: Day 1, 10:00\n"
            "certainty: confirmed\nstatus: active\nsource: private confession\n"
            "reveal_condition: confessed to POV\nknown_by: chr_a\n---\n"
            "type: secret\nid: secret_hidden\nfield: known_by\nscope: mutable\n"
            "ref: E1\nwas: nobody\nnow: chr_b\ncause: secret pact\nwhen: Day 1, 10:00\n"
            "certainty: confirmed\nstatus: active\nsource: secret pact\n"
            "reveal_condition: reveal later\nknown_by: chr_b\n"
            "[/TRACKER_UPDATE]\n"
            "[INIT:CHARACTER]\nid: chr_a\nidentity: A\nknowledge: knows the gate code\n[/INIT:CHARACTER]\n"
            "[INIT:CHARACTER]\nid: chr_b\nidentity: B\nknowledge: knows the hidden pact\n[/INIT:CHARACTER]\n"
            "[SUMMARY:CHAPTER|1|E1-E2|2|gate opens|key acquired|guard missing|pact unresolved]\n"
            "[SCENE]\nCastle / Gate / Day 1, 10:05 / clear\n"
            "present: chr_a, chr_b\ngoal: enter the castle\n[/SCENE]"
        )
        result = adapter.orchestrate("b1", "m1", "swipe-a", 0, text)
        assert result["commit"] == "committed", result

        limited = adapter.build_context("b1", "chr_a", ["chr_a", "chr_b"], budget=10000)
        layers = {b.get("_layer") for b in limited["blocks"]}
        assert {"L1", "L2", "L3", "L4"} <= layers
        assert "L5" not in layers  # no per-fact ACL exists on summaries; suppress when hidden knowledge exists
        secret_blocks = [b for b in limited["blocks"] if b.get("rec_type") == "secret"]
        assert len(secret_blocks) == 1 and parse_known(secret_blocks[0]["known_by"]) == ["chr_a"]
        hidden = [d for d in limited["dropped"] if d[1] == "pov_filtered"]
        assert hidden
        init_b = [b for b in limited["blocks"] if b.get("field_path") == "character:chr_b"]
        assert init_b and "knowledge" not in json.loads(init_b[0]["now_value"])
        assert not any(b.get("rec_type") == "event" and b.get("field_path") == "E2"
                       for b in limited["blocks"])

        adapter.acl.pov_mode = "omniscient"
        omniscient = adapter.build_context("b1", "chr_a", ["chr_a", "chr_b"], budget=10000)
        omni_layers = {b.get("_layer") for b in omniscient["blocks"]}
        assert {"L1", "L2", "L3", "L4", "L5"} <= omni_layers
        assert any(b.get("rec_type") == "event" and b.get("field_path") == "E2"
                   for b in omniscient["blocks"])
        assert any(b.get("rec_type") == "summary" for b in omniscient["blocks"])

        tiny = adapter.build_context("b1", "chr_a", ["chr_a"], budget=0)
        assert any(b.get("_layer") == "L1" for b in tiny["blocks"])
        assert tiny["est_tokens"] > 0
    finally:
        cleanup(adapter, path)


def test_soft_entity_name_resolution_in_stage():
    """Human-readable character/location names in TRACKER_UPDATE ids are softly
    resolved to technical uids; ambiguous or unknown names are left untouched
    (no silent substitution)."""
    adapter, path = new_adapter()
    try:
        # Character ledger entry with technical id chr_artem.
        adapter.db.exec(
            "INSERT INTO ledger(branch_uid,lifecycle_state,record_uid,idempotency_key,rec_type,field_path,scope,"
            "ref_event_uid,was_value,now_value,cause,when_day,when_clock,certainty,assertion_status,"
            "known_by,links,source,reveal_condition,record_version,source_message_uid,source_swipe_uid,"
            "source_revision,source_state_version,content_hash) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("b1","active","r1","b1|character:chr_artem|known_by|E1|","character","known_by","mutable",
             None,"","artem","intro",None,None,"confirmed","active","[]","[]","","",0,None,None,1,1,"h"))
        # Location init card with canonical entity_id.
        adapter.db.exec(
            "INSERT INTO init_cards(card_uid,branch_uid,card_type,entity_id,content_hash,payload,lifecycle_state) "
            "VALUES(?,?,?,?,?,?,?)",
            ("card-1","b1","location","Главные ворота","h","{}","active"))
        adapter.db.commit()

        # 1. Character name resolves to technical uid.
        rid, ok = adapter._resolve_entity_id("b1", "character", "artem")
        assert rid == "chr_artem" and ok

        # 2. Already a technical uid stays as-is.
        rid, ok = adapter._resolve_entity_id("b1", "character", "chr_artem")
        assert rid == "chr_artem" and ok

        # 3. Unknown character name → ambiguous, left untouched, not resolved.
        rid, ok = adapter._resolve_entity_id("b1", "character", "Неизвестный")
        assert rid == "Неизвестный" and not ok

        # 4. Location name resolves to canonical entity_id (case-insensitive).
        rid, ok = adapter._resolve_entity_id("b1", "location", "главные ворота")
        assert rid == "Главные ворота" and ok

        # 5. Empty id → untouched, not resolved.
        rid, ok = adapter._resolve_entity_id("b1", "character", "")
        assert rid == "" and not ok
    finally:
        cleanup(adapter, path)


if __name__ == "__main__":
    test_all_layers_have_source_identity()
    test_revision_two_does_not_overwrite_revision_one_ledger()
    test_revision_identity_collision_is_rejected_atomically()
    test_swipe_edit_delete_lifecycle_across_all_layers()
    test_context_builder_restores_l1_to_l5_with_pov_filters()
    test_soft_entity_name_resolution_in_stage()
    print("All P0-B/C/D tests passed.")

load_tests = __import__("helpers").make_load_tests()