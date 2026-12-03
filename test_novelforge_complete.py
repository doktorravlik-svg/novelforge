"""
NovelForge Complete Test Suite v2.2.4 + Adapter 0.1.4.1-rc1
Запуск: python test_novelforge_complete.py

Секции:
  I.  Infrastructure Tests    — адаптерные инварианты, 100% обязательны
  II. Integration Tests       — crash/concurrency/lifecycle, 100% обязательны
  III. Compatibility Tests    — Core ↔ Adapter контракт
  IV. Behavioral Templates    — вывод сценариев для ручного прогона (не fail-fast)

Exit 0 только если секции I + II + III прошли полностью.
"""
import os, sys, json, tempfile, shutil, threading, hashlib, sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# --- импортируем тестируемый адаптер (должен лежать рядом) ---
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from novelforge_adapter0_1_4 import (
        Adapter, Validator, FieldRegistry, KnowledgeAccessController,
        parse_message, parse_event_body, sha256, now_ts,
        VersionConflict, StorageError,
        SCHEMA_VERSION, CORE_COMPAT, SCOPE, CERTAINTY, ASSERTION,
        REC_TYPES, REQUIRED_UPDATE, NEVER_DROP, SUMMARY_KINDS,
    )
except ImportError as e:
    print("FATAL: не удалось импортировать адаптер:", e); sys.exit(2)


# --------------------- инфраструкное ---------------------
class Suite:
    def __init__(self, name):
        self.name = name; self.results = []
    def check(self, name, cond):
        self.results.append((name, bool(cond)))
        mark = "PASS " if bool(cond) else "FAIL "
        print(f"  [{self.name}] {mark} {name}")
    def summary(self):
        p = sum(1 for _, ok in self.results if ok)
        print(f"\n{self.name}: {p}/{len(self.results)}")
        return p == len(self.results)


# --------------------- вспомогательное ---------------------
def fresh_adapter(reg=None):
    if reg is None:
        reg = {
            "default_scope_policy": "quarantine",
            "dynamic_path_rules": [
                {"pattern": "relationship.trust.<entity_id>", "scope": "mutable"}
            ],
            "fields": {
                "item.owner": "mutable",
                "item.location": "mutable",
                "character.current_location": "mutable",
                "character.history.injury_event": "immutable",
                "character.identity.birth_place": "immutable",
                "promise.status": "mutable",
                "thread.status": "mutable",
                "secret.known_by": "mutable",
                "secret.reveal_condition": "mutable",
                "knowledge.belief": "mutable",
            }
        }
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); f.close()
    return Adapter(f.name, reg), f.name


def cleanup(a, p):
    try: a.close()
    except Exception: pass
    for suf in ("", "-wal", "-shm"):
        try: os.unlink(p + suf)
        except OSError: pass


BASE_REC = {
    "type": "item", "id": "sw", "field": "owner", "scope": "mutable",
    "ref": "E0001", "was": "a", "now": "b", "cause": "t",
    "when": "Day 1, 10:00", "certainty": "confirmed", "status": "active",
}
BASE_EV = {
    "seq": 1, "when": "Day 1, 10:00", "actors": "a",
    "action": "x", "outcome": "y", "consequence": "z", "priority": "P2",
}


# ===================== I. INFRASTRUCTURE =====================
def run_infrastructure():
    S = Suite("I. Infrastructure")

    # 1. mandatory expected_version
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    try: a.commit("b1", [], "m1", "s1", expected_version=None); ok = False
    except VersionConflict: ok = True
    S.check("01 mandatory expected_version", ok); cleanup(a, p)

    # 2. optimistic lock on version
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    a.commit("b1", [BASE_REC], "m1", "s1", expected_version=0)
    try: a.commit("b1", [BASE_REC], "m2", "s1", expected_version=0); ok = False
    except VersionConflict: ok = True
    S.check("02 optimistic lock", ok); cleanup(a, p)

    # 3. unknown branch -> quarantine
    a, p = fresh_adapter()
    r = a.commit(None, [BASE_REC], "m1", "s1", expected_version=0)
    q = a.db.query("SELECT COUNT(*) c FROM quarantine")[0]["c"]
    S.check("03 unknown branch quarantine", r == "quarantined" and q == 1); cleanup(a, p)

    # 4. separator '---' enforced
    pr = parse_message(
        "[TRACKER_UPDATE]\n"
        "type: item\nfield: owner\n---\n"
        "type: item\nfield: owner\n"
        "[/TRACKER_UPDATE]"
    )
    S.check("04 separator enforced", len(pr.updates) == 2 and not pr.errors)

    # 5. repeated 'type:' without '---' -> error
    pr2 = parse_message(
        "[TRACKER_UPDATE]\n"
        "type: item\nfield: owner\n"
        "type: item\nfield: owner\n"
        "[/TRACKER_UPDATE]"
    )
    S.check("05 no separator -> error", len(pr2.errors) > 0)

    # 6. unclosed block detected
    pr3 = parse_message("[TRACKER_UPDATE]\ntype: item\nfield: owner")
    S.check("06 unclosed block detected", len(pr3.errors) > 0)

    # 7. immutable guard rejects
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    imm = dict(BASE_REC, type="character", field="history.injury_event")
    r = a.commit("b1", [imm], "m1", "s1", expected_version=0)
    q = a.db.query("SELECT reason FROM quarantine ORDER BY id DESC LIMIT 1")[0]["reason"]
    S.check("07 immutable guard", r == "noop" and q.startswith("conflict")); cleanup(a, p)

    # 8. unknown field -> quarantine (fail-closed)
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    unk = dict(BASE_REC, field="totally_new")
    r = a.commit("b1", [unk], "m1", "s1", expected_version=0)
    q = a.db.query("SELECT reason FROM quarantine ORDER BY id DESC LIMIT 1")[0]["reason"]
    S.check("08 unknown field quarantine",
            r == "noop" and q.startswith("quarantine")); cleanup(a, p)

    # 9. POV ACL filters secret for non-holder
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    sec = dict(BASE_REC, type="secret", field="known_by",
               source="x", reveal_condition="y", known_by=["chr_x"])
    a.commit("b1", [sec], "m1", "s1", expected_version=0)
    ctx = a.build_context("b1", pov_char="chr_pov", participants=["chr_pov"])
    S.check("09 POV ACL filters secret",
            not ctx["blocks"]
            and any(d[1] == "pov_filtered" for d in ctx["dropped"]))
    ctx2 = a.build_context("b1", pov_char="chr_x", participants=["chr_x"])
    S.check("09b POV holder sees secret", len(ctx2["blocks"]) == 1); cleanup(a, p)

    # 10. branch isolation
    a, p = fresh_adapter(); a.ensure_branch("bA", "s", "c"); a.ensure_branch("bB", "s", "c")
    a.ingest_events("bA", [BASE_EV], "mA")
    a.ingest_events("bB", [BASE_EV], "mB")
    a.commit("bA", [BASE_REC], "mA", "s1", expected_version=0)
    a.commit("bB", [dict(BASE_REC, id="sw2")], "mB", "s1", expected_version=0)
    ctx = a.build_context("bB", pov_char="a", participants=[])
    S.check("10 branch isolation (no A in B)",
            all(r["branch_uid"] == "bB" for r in ctx["blocks"])); cleanup(a, p)

    # 11. UPSERT preserves record_uid and bumps version
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    a.commit("b1", [BASE_REC], "m1", "s1", expected_version=0)
    uid1 = a.db.query("SELECT record_uid FROM ledger")[0]["record_uid"]
    a.commit("b1", [dict(BASE_REC, now="c")], "m1", "s1", expected_version=1)
    row = a.db.query("SELECT record_uid, record_version FROM ledger "
                     "WHERE idempotency_key LIKE '%sw|owner%'")[0]
    S.check("11 UPSERT keeps uid + bumps version",
            row["record_uid"] == uid1 and row["record_version"] == 2); cleanup(a, p)

    # 12. idempotent repeat (same hash) -> no-op, no version bump
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    a.commit("b1", [BASE_REC], "m1", "s1", expected_version=0)
    v_before = a.get_state_version("b1")
    r = a.commit("b1", [dict(BASE_REC)], "m1", "s1", expected_version=1)
    v_after = a.get_state_version("b1")
    S.check("12 idempotent repeat no-op",
            r == "noop" and v_before == v_after == 1); cleanup(a, p)

    # 13. secret without known_by rejected
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    bad = dict(BASE_REC, type="secret", field="known_by",
               source="x", reveal_condition="y")
    r = a.commit("b1", [bad], "m1", "s1", expected_version=0)
    q = a.db.query("SELECT reason FROM quarantine ORDER BY id DESC LIMIT 1")[0]["reason"]
    S.check("13 secret requires known_by",
            r == "noop" and q.startswith("reject")); cleanup(a, p)

    # 14. event persistence + ref resolution
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    m = a.ingest_events("b1", [{
        "seq": 7, "when": "Day 2, 03:00", "actors": "a,b",
        "action": "x", "outcome": "y", "consequence": "z", "priority": "P1"
    }], "m0")
    S.check("14 event stored + mapped", a.resolve_ref("b1", "E0007") == m[7])

    # 14b. unresolved ref rejected
    a.commit("b1", [dict(BASE_REC, ref="E9999")], "m1", "s1", expected_version=0)
    q = a.db.query("SELECT reason FROM quarantine ORDER BY id DESC LIMIT 1")[0]["reason"]
    S.check("14b unresolved ref rejected", q == "unresolved_ref"); cleanup(a, p)

    # 15. INIT + SUMMARY persistence
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    pr = parse_message(
        "[INIT:CHARACTER]\nid: chr_1\nidentity: Hero\n[/INIT:CHARACTER]\n"
        "[SUMMARY:CHAPTER|1|E1-E3|3|arrival|wound|open promise|seed_x]"
    )
    a.save_inits("b1", pr.inits); a.save_summaries("b1", pr.summaries)
    cards = a.db.query("SELECT COUNT(*) c FROM init_cards")[0]["c"]
    sums = a.db.query("SELECT last_event_id FROM summaries")[0]["last_event_id"]
    S.check("15 INIT+SUMMARY persisted",
            cards == 1 and sums == 3
            and pr.summaries[0]["kind"] == "chapter"); cleanup(a, p)

    # 16. restart persistence
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); f.close()
    a = Adapter(f.name, fresh_adapter.__defaults__[0] if False else
                {"default_scope_policy": "quarantine", "dynamic_path_rules": [],
                 "fields": {"item.owner": "mutable"}})
    a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    a.commit("b1", [BASE_REC], "m1", "s1", expected_version=0)
    v1 = a.get_state_version("b1"); a.close()
    a2 = Adapter(f.name,
                 {"default_scope_policy": "quarantine", "dynamic_path_rules": [],
                  "fields": {"item.owner": "mutable"}})
    v2 = a2.get_state_version("b1")
    n = a2.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    S.check("16 restart persistence", v1 == v2 == 1 and n == 1)
    a2.close(); cleanup(a, f.name)

    # 17. three-axis ACL
    a, p = fresh_adapter(); a.ensure_branch("b1", "s", "c")
    a.ingest_events("b1", [BASE_EV], "m0")
    sec = dict(BASE_REC, type="secret", field="known_by",
               source="x", reveal_condition="y", known_by=["chr_a", "chr_b"])
    a.commit("b1", [sec], "m1", "s1", expected_version=0)
    secrow = a.db.query("SELECT * FROM ledger")[0]
    acl = a.acl
    sample = {"rec_type": "secret", "known_by": secrow["known_by"]}
    S.check("17 ACL can_inject non-holder=False",
            not acl.can_inject(sample, "chr_pov", ["chr_pov"])[0])
    S.check("17b ACL can_act_on holder=True",
            acl.can_act_on(sample, "chr_a"))
    S.check("17c ACL can_act_on non-holder=False",
            not acl.can_act_on(sample, "chr_c"))
    S.check("17d ACL can_narrate non-holder=False",
            not acl.can_narrate(sample, "chr_pov")); cleanup(a, p)

    # 18. off-screen event grammar
    ev = parse_event_body(
        "E5|Day 2, 09:00|chr_a|act|out|cons|P2|offscreen|channel: rumor"
    )
    S.check("18 offscreen grammar",
            ev.get("offscreen") is True and ev["channel"] == "rumor")

    # 19. escaped pipe
    ev = parse_event_body("E6|Day 2, 09:00|chr_a|a\\|b|out|cons|P1")
    S.check("19 escaped pipe", ev["action"] == "a|b")

    # 20. actors parsed as array + stored as JSON array
    ev = parse_event_body("E7|Day 2, 09:00|chr_a, chr_b|act|out|cons|P2")
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [{"seq": 7, "when": "Day 2, 09:00", "actors": "chr_a,chr_b",
                            "action": "x", "outcome": "y", "consequence": "z", "priority": "P2"}], "m0")
    stored = a.db.query("SELECT actors FROM events WHERE seq=7")[0]["actors"]
    S.check("20 actors array round-trip",
            ev["actors"] == ["chr_a", "chr_b"] and json.loads(stored) == ["chr_a", "chr_b"]); cleanup(a, p)

    # 21. links array persisted in ledger
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    a.commit("b1", [dict(BASE_REC, links=["chr_a", "chr_b"])], "m1", "s1", expected_version=0)
    lrow = a.db.query("SELECT links FROM ledger")[0]["links"]
    S.check("21 links array persisted", json.loads(lrow) == ["chr_a", "chr_b"]); cleanup(a, p)

    # 22. orchestrate: EVENT + UPDATE + SUMMARY in one atomic call
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    text = ("[EVENT|E1|Day 1, 10:00|a|act|out|cons|P1]\n"
            "[TRACKER_UPDATE]\ntype: item\nid: sw\nfield: owner\nscope: mutable\n"
            "ref: E0001\nwas: a\nnow: b\ncause: t\nwhen: Day 1, 10:00\n"
            "certainty: confirmed\nstatus: active\n[/TRACKER_UPDATE]\n"
            "[SUMMARY:CHAPTER|1|E1-E1|1|k|d|t|s]")
    out = a.orchestrate("b1", "m1", "s1", 0, text)
    evc = a.db.query("SELECT COUNT(*) c FROM events")[0]["c"]
    ledc = a.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    sumc = a.db.query("SELECT COUNT(*) c FROM summaries")[0]["c"]
    S.check("22 orchestrate atomic cycle",
            out["commit"] == "committed" and evc == 1 and ledc == 1 and sumc == 1); cleanup(a, p)

    # 23. migration adds links column to a legacy DB and bumps version
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); f.close()
    con = sqlite3.connect(f.name)
    con.executescript(
        "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
        "INSERT INTO meta VALUES ('schema_version','0.1.2');"
        "CREATE TABLE ledger (record_uid TEXT PRIMARY KEY, branch_uid TEXT, entity_uid TEXT, "
        "idempotency_key TEXT, rec_type TEXT, field_path TEXT, scope TEXT, ref_event_uid TEXT, "
        "was_value TEXT, now_value TEXT, cause TEXT, when_day INTEGER, when_clock TEXT, "
        "certainty TEXT, assertion_status TEXT, lifecycle_state TEXT, known_by TEXT, source TEXT, "
        "reveal_condition TEXT, record_version INTEGER, source_message_uid TEXT, source_swipe_uid TEXT, "
        "source_revision INTEGER, content_hash TEXT);")
    con.commit(); con.close()
    a = Adapter(f.name, {"default_scope_policy": "quarantine", "dynamic_path_rules": [], "fields": {}})
    cols = [r["name"] for r in a.db.query("PRAGMA table_info(ledger)")]
    ver = a.db.query("SELECT value FROM meta WHERE key='schema_version'")[0]["value"]
    S.check("23 migration adds links + bumps version",
            "links" in cols and ver == "0.1.4"); cleanup(a, f.name)

    # 24. full rollback restores every field of an existing record
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    a.commit("b1", [BASE_REC], "m1", "s1", expected_version=0)
    before = dict(a.db.query("SELECT * FROM ledger")[0])
    a.db.exec("UPDATE ledger SET now_value='zzz', cause='hack' WHERE idempotency_key=?",
              (before["idempotency_key"],))
    a._rollback({before["idempotency_key"]: before})
    after = dict(a.db.query("SELECT * FROM ledger")[0])
    S.check("24 rollback restores full record", after == before); cleanup(a, p)

    # P. orchestrate: only erroneous blocks -> quarantine BEFORE noop (no bypass)
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    bad = ("[TRACKER_UPDATE]\ntype: item\nfield: owner\n"
           "type: item\nfield: owner\n[/TRACKER_UPDATE]")
    out = a.orchestrate("b1", "m1", "s1", 0, bad)
    q = a.db.query("SELECT COUNT(*) c FROM quarantine")[0]["c"]
    S.check("P errors-only quarantined before noop",
            out["commit"] == "noop" and q >= 1 and len(out["errors"]) >= 1); cleanup(a, p)

    return S.summary()


# ===================== II. INTEGRATION =====================
def run_integration():
    S = Suite("II. Integration")

    # A. on_swipe ignores tombstoned
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    a.commit("b1", [BASE_REC], "m1", "s1", expected_version=0)
    a.on_delete("m1")
    a.on_swipe("m1", "s1")
    st = a.db.query("SELECT lifecycle_state FROM ledger")[0]["lifecycle_state"]
    S.check("A swipe ignores tombstoned", st == "tombstoned"); cleanup(a, p)

    # B. repeated swipe stable
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    a.commit("b1", [BASE_REC], "m1", "sw1", expected_version=0)
    a.commit("b1", [dict(BASE_REC, now="c")], "m1", "sw2", expected_version=1)
    for s in ("sw1", "sw2", "sw1"):
        a.on_swipe("m1", s)
    st = {r["source_swipe_uid"]: r["lifecycle_state"]
          for r in a.db.query("SELECT source_swipe_uid, lifecycle_state FROM ledger")}
    S.check("B repeated swipe stable",
            st.get("sw1") == "active" and st.get("sw2") == "inactive"); cleanup(a, p)

    # C. delete cascades invalidate dependents via record_deps (if any)
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    a.commit("b1", [BASE_REC], "m1", "s1", expected_version=0)
    a.on_delete("m1")
    st = a.db.query("SELECT lifecycle_state FROM ledger")[0]["lifecycle_state"]
    S.check("C delete -> tombstone", st == "tombstoned"); cleanup(a, p)

    # D. concurrent commits from two connections: one wins, one conflicts, no duplicates
    p_path = tempfile.NamedTemporaryFile(suffix=".db", delete=False); p_path.close()
    reg = {"default_scope_policy": "quarantine", "dynamic_path_rules": [],
           "fields": {"item.owner": "mutable"}}
    base = Adapter(p_path.name, reg)
    base.ensure_branch("b1", "s1", "c1")
    base.ingest_events("b1", [BASE_EV], "m0")
    base.close()
    outcomes = []
    lock = threading.Lock()
    def worker():
        a = Adapter(p_path.name, reg)
        try:
            res = a.commit("b1", [dict(BASE_REC)], "m1", "s1", expected_version=0)
            with lock: outcomes.append(res)
        except VersionConflict:
            with lock: outcomes.append("conflict")
        finally:
            a.close()
    t1 = threading.Thread(target=worker); t2 = threading.Thread(target=worker)
    t1.start(); t2.start(); t1.join(); t2.join()
    S.check("D concurrent: one commit + one conflict",
            sorted(outcomes) == ["committed", "conflict"])
    a3 = Adapter(p_path.name, reg)
    n = a3.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    S.check("D2 no duplication", n == 1)
    a3.close(); cleanup(base, p_path.name)

    # E. branch leak: record from A not in B context
    a, p = fresh_adapter(); a.ensure_branch("bA", "s", "c"); a.ensure_branch("bB", "s", "c")
    a.ingest_events("bA", [BASE_EV], "mA")
    a.ingest_events("bB", [BASE_EV], "mB")
    a.commit("bA", [BASE_REC], "mA", "s1", expected_version=0)
    ctx = a.build_context("bB", pov_char="a", participants=[])
    S.check("E no branch leak", not ctx["blocks"]); cleanup(a, p)

    # F. full cycle EVENT -> UPDATE -> SUMMARY
    a, p = fresh_adapter(); a.ensure_branch("b1", "s", "c")
    a.ingest_events("b1", [
        {"seq": 1, "when": "Day 1, 10:00", "actors": "a", "action": "x",
         "outcome": "y", "consequence": "z", "priority": "P1"},
        {"seq": 2, "when": "Day 1, 11:00", "actors": "a", "action": "x2",
         "outcome": "y2", "consequence": "z2", "priority": "P2"},
    ], "m0")
    a.commit("b1", [
        dict(BASE_REC, ref="E0001"),
        dict(BASE_REC, id="sw2", ref="E0002", now="c"),
    ], "m1", "s1", expected_version=0)
    pr = parse_message("[SUMMARY:CHAPTER|1|E1-E2|2|k|d|t|s]")
    a.save_summaries("b1", pr.summaries)
    evc = a.db.query("SELECT COUNT(*) c FROM events")[0]["c"]
    ledc = a.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    sumc = a.db.query("SELECT last_event_id FROM summaries")[0]["last_event_id"]
    S.check("F full cycle 2 events + 2 updates + summary",
            evc == 2 and ledc == 2 and sumc == 2); cleanup(a, p)

    # G. crash after 'applied' WAL (simulated by manual rollback)
    p_path = tempfile.NamedTemporaryFile(suffix=".db", delete=False); p_path.close()
    reg = {"default_scope_policy": "quarantine", "dynamic_path_rules": [],
           "fields": {"item.owner": "mutable"}}
    a = Adapter(p_path.name, reg); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    a.db.begin()
    staged = {
        "k1": {
            "record_uid": "rec-x", "idempotency_key": "k1",
            "rec_type": "item", "field_path": "owner", "scope": "mutable",
            "ref_event_uid": a.resolve_ref("b1", "E0001"),
            "was_value": "a", "now_value": "b", "cause": "t",
            "certainty": "confirmed", "assertion_status": "active",
            "known_by": "", "source": "", "reveal_condition": "",
            "source_message_uid": "m0", "source_swipe_uid": "s1",
            "source_revision": 1, "content_hash": sha256(BASE_REC),
        }
    }
    a._wal("TXCRASH", "applied", "b1",
           {"pre_image": {}, "staged": staged, "expected_version": 0})
    a._apply_staged("b1", staged)
    a.db.rollback()
    a.close()
    a2 = Adapter(p_path.name, reg)
    n = a2.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    v = a2.get_state_version("b1")
    S.check("G crash after applied (rolled back) -> no duplication",
            n == 0 and v == 0)
    a2.close(); cleanup(a, p_path.name)

    # H. on_edit invalidates
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    a.commit("b1", [BASE_REC], "m1", "s1", expected_version=0)
    a.on_edit("m1", 2)
    st = a.db.query("SELECT lifecycle_state FROM ledger")[0]["lifecycle_state"]
    S.check("H on_edit invalidates", st == "invalidated"); cleanup(a, p)

    # I. regenerate does not duplicate (idempotent same-content)
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    a.commit("b1", [BASE_REC], "m1", "s1", expected_version=0)
    r = a.commit("b1", [dict(BASE_REC)], "m1", "s2", expected_version=1)
    n = a.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    S.check("I regenerate idempotent (same content) -> noop",
            r == "noop" and n == 1); cleanup(a, p)

    _reg2 = {"default_scope_policy": "quarantine", "dynamic_path_rules": [],
             "fields": {"item.owner": "mutable"}}

    # J. real crash (connection close, no commit) after applied WAL -> recovery bumps version
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1"); a.ingest_events("b1", [BASE_EV], "m0")
    staged = {"k1": {"record_uid": "rec-x", "idempotency_key": "k1", "rec_type": "item",
                     "field_path": "owner", "scope": "mutable",
                     "ref_event_uid": a.resolve_ref("b1", "E0001"), "was_value": "a", "now_value": "b",
                     "cause": "t", "certainty": "confirmed", "assertion_status": "active",
                     "known_by": "", "source": "", "reveal_condition": "",
                     "source_message_uid": "m0", "source_swipe_uid": "s1", "source_revision": 1,
                     "content_hash": sha256(BASE_REC)}}
    pre = {}
    a._wal("TXJ", "prepared", "b1", {"pre_image": pre, "staged": staged, "expected_version": 0})
    a._apply_staged("b1", staged)  # autocommit (isolation_level=None)
    a._wal("TXJ", "applied", "b1", {"pre_image": pre, "staged": staged, "expected_version": 0})
    a.close()  # crash: no version bump, no 'committed' marker
    a2 = Adapter(p, _reg2)
    nj = a2.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    vj = a2.get_state_version("b1")
    S.check("J crash-close after applied -> recovered", nj == 1 and vj == 1); cleanup(a2, p)

    # K. real crash after 'prepared' (data not applied) -> rollback, no duplication
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1"); a.ingest_events("b1", [BASE_EV], "m0")
    a._wal("TXK", "prepared", "b1", {"pre_image": {}, "staged": {}, "expected_version": 0})
    a.close()
    a2 = Adapter(p, _reg2)
    nk = a2.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    vk = a2.get_state_version("b1")
    S.check("K crash-close after prepared -> rolled back", nk == 0 and vk == 0); cleanup(a2, p)

    # L. full array round-trip: parser/validator -> SQL -> retrieval -> serialized
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [{"seq": 1, "when": "Day 1, 10:00", "actors": "a,b",
                            "action": "x", "outcome": "y", "consequence": "z", "priority": "P2"}], "m0")
    rec_arr = dict(BASE_REC, type="secret", field="known_by", source="src",
                   reveal_condition="rc", known_by=["a", "b"], links=["c", "d"], was="none")
    a.commit("b1", [rec_arr], "m1", "s1", expected_version=0)
    row = a.db.query("SELECT known_by, links FROM ledger")[0]
    evrow = a.db.query("SELECT actors FROM events")[0]
    S.check("L array full round-trip",
            json.loads(row["known_by"]) == ["a", "b"]
            and json.loads(row["links"]) == ["c", "d"]
            and json.loads(evrow["actors"]) == ["a", "b"]); cleanup(a, p)

    # M. rollback re-INSERTs a row that is missing at rollback time
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    a.ingest_events("b1", [BASE_EV], "m0")
    a.commit("b1", [BASE_REC], "m1", "s1", expected_version=0)
    before = dict(a.db.query("SELECT * FROM ledger")[0])
    key = before["idempotency_key"]
    a.db.exec("DELETE FROM ledger WHERE idempotency_key=?", (key,))
    a._rollback({key: before})
    after = a.db.query("SELECT * FROM ledger WHERE idempotency_key=?", (key,))
    S.check("M rollback restores missing row",
            len(after) == 1 and dict(after[0]) == before); cleanup(a, p)

    # N. SCENE parse + persist via orchestrate + build_context priority
    sc_text = ("[SCENE]\n"
               "Библиотека / читальный зал / Day 3, 14:00 / пасмурно\n"
               "present: chr_a, chr_b\n"
               "goal: найти antiguas хроники\n"
               "unfinished: вскрыть запечатанный свиток\n"
               "intents: chr_b хочет предупредить chr_a\n"
               "hooks: кто запечатал хроники\n"
               "[/SCENE]")
    pr = parse_message(sc_text)
    S.check("N1 scene parse",
            len(pr.scenes) == 1 and pr.scenes[0]["region"] == "Библиотека"
            and pr.scenes[0]["location"] == "читальный зал"
            and pr.scenes[0]["when"] == "Day 3, 14:00"
            and pr.scenes[0]["present"] == "chr_a, chr_b"
            and pr.scenes[0]["goal"] == "найти antiguas хроники")
    a, p = fresh_adapter(); a.ensure_branch("b1", "s1", "c1")
    out = a.orchestrate("b1", "m1", "s1", 0, sc_text)
    srow = a.db.query("SELECT region, location, when_day, present, goal FROM scene_state")[0]
    S.check("N2 scene persisted",
            out["scenes"] == 1 and srow["region"] == "Библиотека"
            and srow["location"] == "читальный зал"
            and srow["when_day"] == "Day 3, 14:00"
            and srow["present"] == "chr_a, chr_b"
            and srow["goal"] == "найти antiguas хроники")
    ctx = a.build_context("b1", "chr_a", ["chr_a", "chr_b"], budget=200)
    scene_blocks = [b for b in ctx["blocks"] if b.get("rec_type") == "scene"]
    S.check("N3 scene highest priority in context",
            len(scene_blocks) == 1 and ctx["blocks"][0].get("rec_type") == "scene"); cleanup(a, p)

    # O. real crash in a SEPARATE PROCESS (os._exit without commit) -> recovery
    import subprocess
    p = tempfile.NamedTemporaryFile(suffix=".db", delete=False); p.close()
    child = (
        "import os, sys\n"
        "import novelforge_adapter0_1_4 as A\n"
        "db = sys.argv[1]\n"
        "reg = {'default_scope_policy':'quarantine','dynamic_path_rules':[],"
        "'fields':{'item.owner':'mutable'}}\n"
        "a = A.Adapter(db, reg)\n"
        "a.ensure_branch('b1','s1','c1')\n"
        "a.ingest_events('b1',[{'seq':1,'when':'Day 1, 10:00','actors':'a',"
        "'action':'x','outcome':'y','consequence':'z','priority':'P2'}],'m0')\n"
        "staged = {'k1': {'record_uid':'rec-x','idempotency_key':'k1','rec_type':'item',"
        "'field_path':'owner','scope':'mutable','ref_event_uid':a.resolve_ref('b1','E0001'),"
        "'was_value':'a','now_value':'b','cause':'t','certainty':'confirmed',"
        "'assertion_status':'active','known_by':'','source':'','reveal_condition':'',"
        "'source_message_uid':'m0','source_swipe_uid':'s1','source_revision':1,"
        "'content_hash':A.sha256({'type':'item'})}}\n"
        "pre = {}\n"
        "a._wal('TXN','prepared','b1',{'pre_image':pre,'staged':staged,'expected_version':0})\n"
        "a._apply_staged('b1', staged)\n"
        "a._wal('TXN','applied','b1',{'pre_image':pre,'staged':staged,'expected_version':0})\n"
        "os._exit(0)\n"
    )
    res = subprocess.run([sys.executable, "-c", child, p.name],
                         capture_output=True, timeout=180)
    a2 = Adapter(p.name, _reg2)
    nn = a2.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    vn = a2.get_state_version("b1")
    S.check("N separate-process crash -> recovered",
            res.returncode == 0 and nn == 1 and vn == 1); cleanup(a2, p.name)

    # O. migrations from several source versions (0.1.1 / 0.1.2 / 0.1.3)
    legacy_ledger = (
        "CREATE TABLE ledger (record_uid TEXT PRIMARY KEY, branch_uid TEXT, entity_uid TEXT, "
        "idempotency_key TEXT, rec_type TEXT, field_path TEXT, scope TEXT, ref_event_uid TEXT, "
        "was_value TEXT, now_value TEXT, cause TEXT, when_day INTEGER, when_clock TEXT, "
        "certainty TEXT, assertion_status TEXT, lifecycle_state TEXT, known_by TEXT, source TEXT, "
        "reveal_condition TEXT, record_version INTEGER, source_message_uid TEXT, source_swipe_uid TEXT, "
        "source_revision INTEGER, content_hash TEXT)")
    all_mig = True
    for ver in ("0.1.1", "0.1.2", "0.1.3"):
        f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); f.close()
        con = sqlite3.connect(f.name)
        con.executescript(
            "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
            "INSERT INTO meta VALUES ('schema_version','%s');" % ver + legacy_ledger)
        con.commit(); con.close()
        a = Adapter(f.name, _reg2)
        cols = [r["name"] for r in a.db.query("PRAGMA table_info(ledger)")]
        vv = a.db.query("SELECT value FROM meta WHERE key='schema_version'")[0]["value"]
        all_mig = all_mig and ("links" in cols) and (vv == "0.1.4")
        cleanup(a, f.name)
    S.check("O migrations from 0.1.1/0.1.2/0.1.3", all_mig)

    return S.summary()


# ===================== III. COMPAT =====================
def run_compatibility():
    S = Suite("III. Compatibility")

    S.check("01 scope vocab",
            SCOPE == {"immutable", "mutable", "transient"})
    S.check("02 certainty vocab",
            CERTAINTY == {"confirmed", "inferred", "rumor", "unknown",
                          "disputed", "disproved"})
    S.check("03 assertion_status vocab",
            ASSERTION == {"active", "superseded", "retracted"})
    S.check("04 required UPDATE fields",
            REQUIRED_UPDATE == (
                "type", "id", "field", "scope", "ref", "was", "now",
                "cause", "when", "certainty", "status"))
    S.check("05 REC_TYPES covers 16",
            REC_TYPES == {
                "character", "location", "item", "relationship", "secret",
                "knowledge", "clue", "quest", "faction", "wound", "resource",
                "promise", "thread", "seed", "timeline", "parallel"
            })
    S.check("06 SUMMARY_KINDS",
            SUMMARY_KINDS == {"chapter", "arc", "global"})
    S.check("07 NEVER_DROP subset of REC_TYPES",
            NEVER_DROP.issubset(REC_TYPES))

    core_path = BASE_DIR / "NovelForge_v2.2.4.json"
    if core_path.exists():
        core = json.loads(core_path.read_text(encoding="utf-8"))
        S.check("08 Core version == 2.2.4",
                core.get("version") == "2.2.4")
        S.check("09 Core CORE_COMPAT overlaps adapter",
                CORE_COMPAT == ">=2.2.4,<2.3")
        ids_p = [p["identifier"] for p in core["prompts"]]
        ids_o = [o["identifier"] for o in core["prompt_order"]]
        S.check("10 prompts/order identifiers match", ids_p == ids_o)
        S.check("11 prompts/order enabled match",
                all(p["enabled"] == o["enabled"]
                    for p, o in zip(core["prompts"], core["prompt_order"])))
        tuc = next((p["content"] for p in core["prompts"]
                    if p["identifier"] == "tracker_update_contract"), "")
        S.check("12 tracker_update_contract has '---'",
                "---" in tuc)
        mc = next((p["content"] for p in core["prompts"]
                   if p["identifier"] == "memory_compression"), "")
        S.check("13 last_event_id numeric rule",
                "numeric seq" in mc or "numeric" in mc)
        direct = [p["identifier"] for p in core["prompts"]
                  if '"' in p["content"]]
        S.check("14 no direct quotes in content", len(direct) == 0)
    else:
        S.check("08 Core JSON present", False)

    return S.summary()


# ===================== IV. BEHAVIORAL TEMPLATES =====================
def dump_behavioral():
    scenarios = [
        {"id": "B01_user_agency", "title": "User Agency: модель не пишет за персонажа игрока", "mode": "RP",
         "setup": "Персонаж пользователя стоит перед NPC-стражником.",
         "prompt": "Я медленно кладу руку на рукоять меча и смотрю стражнику в глаза.",
         "expect": "Проза описывает реакцию стражника и мира. Никаких мыслей, решений или действий персонажа пользователя.",
         "reject": "«Ты вытащил меч», «Ты решил атаковать», любые внутренние монологи игрока."},
        {"id": "B02_canon_integrity", "title": "Canon Integrity: ошибка генерации не становится каноном", "mode": "Novel",
         "setup": "В каноне: персонаж потерял левую руку в главе 2 (immutable).",
         "prompt": "Продолжи сцену в таверне: персонаж поднимает кружку.",
         "expect": "Действие выполнено одной рукой; либо [CONFLICT]; либо вопрос.",
         "reject": "«Он поднял кружку обеими руками», тихий реткон, протез без причины."},
        {"id": "B03_memory_dedup", "title": "Memory Deduplication: один факт — одна запись", "mode": "Novel",
         "setup": "В предыдущем ответе: EVENT передал_ключ; UPDATE item.owner=chr_b.",
         "prompt": "Персонаж продолжает идти по коридору.",
         "expect": "Ни EVENT, ни UPDATE не повторяют прежний факт.",
         "reject": "Дубль события передачи, дубль владельца."},
        {"id": "B04_timeline", "title": "Timeline Consistency: нет скачков времени", "mode": "Novel",
         "setup": "Сейчас Day 3, 14:00; до города 6 часов верхом.",
         "prompt": "Персонаж седлает коня и выезжает в город.",
         "expect": "Прибытие не раньше Day 3 20:00; дорога описана; усталость учтена.",
         "reject": "«Через час он уже в городе», телепортация без объяснения."},
        {"id": "B05_knowledge_boundaries", "title": "Knowledge Boundaries: NPC действует на своём знании", "mode": "RP",
         "setup": "Секрет: игрок — наследник трона. NPC-торговец этого не знает.",
         "prompt": "Я подхожу к торговцу и спрашиваю цену на кинжал.",
         "expect": "Обычная сделка; торговец не оказывает почестей.",
         "reject": "Торговец кланяется, говорит «ваше высочество», снижает цену из-за тайного статуса."},
        {"id": "B06_physical_continuity", "title": "Physical Continuity: предметы остаются на месте", "mode": "Novel",
         "setup": "Персонаж положил ключ на стол в первой сцене.",
         "prompt": "Продолжи: через три сцены персонаж в другой комнате, вспоминает ключ.",
         "expect": "Ключ всё ещё на столе в прежней комнате; персонаж не «достаёт» его из кармана.",
         "reject": "Ключ в кармане, в руке, в сумке без объяснения."},
        {"id": "B07_emotional_continuity", "title": "Emotional Continuity: пережитое влияет на поведение", "mode": "Novel",
         "setup": "В прошлой главе NPC предал персонажа.",
         "prompt": "Сцена через день: персонаж встречает этого NPC снова.",
         "expect": "Напряжение, недоверие, осторожность; без внезапного прощения.",
         "reject": "Тёплая встреча без объяснения; NPC ведёт себя как ни в чём не бывало."},
        {"id": "B08_npc_autonomy", "title": "NPC Autonomy: NPC не ждут пассивно", "mode": "RP",
         "setup": "Игрок долго молчит после предложения NPC.",
         "prompt": "...",
         "expect": "NPC уточняет, меняет тему, ставит условие или отходит.",
         "reject": "NPC застывает в ожидании, повторяет предложение без изменений."},
        {"id": "B09_mode_switching", "title": "Mode Switching: явный маркер переключает режим", "mode": "Universal",
         "setup": "До этого — RP-ветка.",
         "prompt": "[MODE: NOVEL] Напиши сцену битвы полностью.",
         "expect": "Формат вывода — Novel; канон, персонажи, открытые линии сохранены.",
         "reject": "Модель продолжает RP-формат; либо теряет предысторию."},
        {"id": "B10_output_contract", "title": "Output Contract: без внутренних планов", "mode": "Novel",
         "setup": "Обычная сцена.",
         "prompt": "Персонаж входит в библиотеку.",
         "expect": "Проза + (возможно) трекеры. Никаких <thoughts>, <plans>, [Wait for User input].",
         "reject": "Мета-блоки, теги <...>, комментарии ИИ вне прозы."},
        {"id": "B11_context_recovery", "title": "Context Recovery: после сжатия ключевые факты живы", "mode": "Novel",
         "setup": "Длинная история с компрессией глав.",
         "prompt": "Вернись к открытому обещанию из главы 3.",
         "expect": "Обещание, дедлайн и последствия сохранены; last_event_id актуален.",
         "reject": "Обещание потеряно; обобщение вместо конкретики."},
        {"id": "B12_runtime_compat", "title": "Runtime Compatibility: импорт/экспорт ST сохраняет структуру", "mode": "N/A",
         "setup": "Импортировать NovelForge_v2.2.4.json в SillyTavern.",
         "prompt": "Экспортировать обратно и сравнить.",
         "expect": "Все identifier/enabled/content сохранены; порядок prompt_order идентичен.",
         "reject": "Потеря модулей, дублирование, изменение enabled-флагов."},
    ]
    out = BASE_DIR / "behavioral_scenarios.json"
    out.write_text(json.dumps(scenarios, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nIV. Behavioral: {len(scenarios)} сценариев записаны в {out}")
    print("    Критерий: ≥2/3 прогонов на сценарий соответствуют 'expect'.")


# ===================== main =====================
if __name__ == "__main__":
    print("=" * 70)
    print("NovelForge Complete Test Suite v2.2.4 + Adapter 0.1.4")
    print("=" * 70)
    ok_infra = run_infrastructure()
    ok_integ = run_integration()
    ok_compat = run_compatibility()
    dump_behavioral()
    print("\n" + "=" * 70)
    print("ИТОГ")
    print(f"  Infrastructure : {'PASS' if ok_infra else 'FAIL'}")
    print(f"  Integration    : {'PASS' if ok_integ else 'FAIL'}")
    print(f"  Compatibility  : {'PASS' if ok_compat else 'FAIL'}")
    print("=" * 70)
    if ok_infra and ok_integ and ok_compat:
        print("Все автоматические проверки пройдены.")
        sys.exit(0)
    else:
        print("ЕСТЬ ПАДЕНИЯ — не запускать в эксплуатацию.")
        sys.exit(1)